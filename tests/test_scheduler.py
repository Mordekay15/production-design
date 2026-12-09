from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from stremet_scheduler import read_priority_plan, read_work_centers, schedule, Settings
from stremet_scheduler.reports import daily_load, kpis

SAMPLES = Path(__file__).parent.parent / "samples"
START = datetime(2026, 12, 9, 6, 0)  # a Wednesday


@pytest.fixture
def wc():
    return read_work_centers(SAMPLES / "work_centers.csv")


@pytest.fixture
def plan():
    return read_priority_plan(SAMPLES / "priority_plan.csv")


def _wc(**centers):
    return pd.DataFrame([dict(code=c, name=c, units=u, avail_pct=100, hours_per_day=h, active=True,
                              effective_hours_per_day=u * h) for c, (u, h) in centers.items()]).set_index("code")


def _plan(rows):
    df = pd.DataFrame(rows, columns=["order", "op", "work_center", "remaining_hours", "planned_finish"])
    df["planned_finish"] = pd.to_datetime(df.planned_finish)
    df["planned_start"] = df.planned_finish
    df["type"], df["op_status"], df["monitor_diff"] = "Machine", None, 0
    df["forecast"] = df.order.str.startswith("#")
    return df


def test_import_flags_forecast_and_inactive(wc, plan):
    assert not wc.loc["OLD", "active"]
    assert wc.loc["LASER", "effective_hours_per_day"] == pytest.approx(25.6)
    assert plan.forecast.sum() == 1


def test_forecast_orders_reserve_no_capacity_by_default(wc, plan):
    assert "#9001" not in set(schedule(plan, wc, Settings(start=START)).operations.order)
    assert "#9001" in set(schedule(plan, wc, Settings(start=START, include_forecast=True)).operations.order)


def test_operations_follow_routing_order(wc, plan):
    ops = schedule(plan, wc, Settings(start=START)).operations.set_index(["order", "op"])
    for o in ops.index.get_level_values(0).unique():
        steps = ops.loc[o].sort_index()
        assert (steps.start.values[1:] >= steps.finish.values[:-1]).all()


def test_single_machine_never_runs_two_jobs_at_once():
    wc = _wc(M=(1, 16))
    plan = _plan([("A", 10, "M", 5, "2026-12-10"), ("B", 10, "M", 5, "2026-12-10")])
    ops = schedule(plan, wc, Settings(start=START)).operations.sort_values("start")
    assert ops.start.iloc[1] >= ops.finish.iloc[0]


def test_parallel_machines_share_work():
    wc = _wc(M=(2, 16))
    plan = _plan([("A", 10, "M", 5, "2026-12-10"), ("B", 10, "M", 5, "2026-12-10")])
    ops = schedule(plan, wc, Settings(start=START)).operations
    assert ops.unit.nunique() == 2 and (ops.start == START).all()


def test_late_orders_go_first():
    wc = _wc(M=(1, 16))
    plan = _plan([("LATER", 10, "M", 4, "2026-12-20"), ("URGENT", 10, "M", 4, "2026-12-01")])
    ops = schedule(plan, wc, Settings(start=START)).operations.set_index("order")
    assert ops.loc["URGENT", "start"] < ops.loc["LATER", "start"]


def test_long_job_continues_next_shift_and_skips_weekend():
    wc = _wc(M=(1, 8))  # 06-14 only
    plan = _plan([("A", 10, "M", 20, "2026-12-20")])  # Wed 8 h, Thu 8 h, Fri 4 h
    op = schedule(plan, wc, Settings(start=START)).operations.iloc[0]
    assert op.finish == datetime(2026, 12, 11, 10, 0)
    plan = _plan([("A", 10, "M", 28, "2026-12-20")])  # spills over the weekend to Monday
    op = schedule(plan, wc, Settings(start=START)).operations.iloc[0]
    assert op.finish == datetime(2026, 12, 14, 10, 0)


def test_twenty_hour_centres_run_unmanned_after_22():
    wc = _wc(R=(1, 20))
    plan = _plan([("A", 10, "R", 19, "2026-12-20")])
    op = schedule(plan, wc, Settings(start=START)).operations.iloc[0]
    assert op.finish == datetime(2026, 12, 10, 1, 0)


def test_availability_factor_stretches_duration():
    wc = _wc(M=(1, 16)); wc["avail_pct"] = 80
    plan = _plan([("A", 10, "M", 8, "2026-12-20")])
    op = schedule(plan, wc, Settings(start=START)).operations.iloc[0]
    assert op.finish == datetime(2026, 12, 9, 16, 0)  # 8 h / 0.8 = 10 h


def test_reports_run_on_sample(wc, plan):
    res = schedule(plan, wc, Settings(start=START))
    k = kpis(res)
    assert k["orders"] == 3 and k["orders_past_due_now"] == 0
    load = daily_load(res, 5)
    assert load.load_pct.between(0, 100).all()


def test_timeline_rows_follow_flow_and_include_all_jobs(wc, plan):
    from stremet_scheduler.timeline import timeline_data, timeline_html
    s = Settings(start=START, row_order=("LASER", "BRAKE"))
    res = schedule(plan, wc, s)
    data = timeline_data(res)
    assert [u["wc"] for u in data["units"]][:3] == ["LASER", "LASER", "BRAKE"]
    machine_ops = res.operations[~res.operations.unit.isin(["subcontract", "no capacity", "-"])]
    assert len(data["jobs"]) == len(machine_ops)
    assert {j["o"] for j in data["subcontract"]} == {"S1002"}
    html = timeline_html(res)
    assert "__DATA__" not in html and "S1001" in html


def test_timeline_bars_stay_inside_working_time():
    from stremet_scheduler.timeline import timeline_data
    wc = _wc(M=(1, 8))
    plan = _plan([("A", 10, "M", 12, "2026-12-20")])  # 8 h today, 4 h tomorrow
    data = timeline_data(schedule(plan, wc, Settings(start=START)))
    shifts = data["shifts"]["M-1"]
    segs = data["jobs"][0]["sg"]
    assert len(segs) == 2
    assert all(any(a <= s and e <= b for a, b in shifts) for s, e in segs)


def test_order_panel_groups_sub_orders():
    from stremet_scheduler.timeline import base_order, timeline_data
    assert base_order("M22997-60") == "M22997" and base_order("10096") == "10096" and base_order("#1347806") == "#1347806"
    wc = _wc(M=(1, 16))
    plan = _plan([("M1-10", 10, "M", 1, "2026-12-20"), ("M1-20", 10, "M", 2, "2026-12-20"), ("M2-10", 10, "M", 1, "2026-12-20")])
    data = timeline_data(schedule(plan, wc, Settings(start=START)))
    assert sorted(r["o"] for r in data["orders"]["M1"]) == ["M1-10", "M1-20"]


def test_parts_of_one_order_run_in_parallel_and_assembly_waits():
    wc = _wc(CUT=(2, 16), ASM=(1, 16))
    plan = _plan([("A-1", 10, "CUT", 2, "2026-12-20"), ("A-1", 20, "CUT", 1, "2026-12-20"),
                  ("A-1", 10, "CUT", 3, "2026-12-20"), ("A-1", 10, "ASM", 4, "2026-12-20")])
    plan["part"] = ["P1", "P1", "P2", "ASSY"]
    s = Settings(start=START, first_step_work_centers=("CUT",))
    ops = schedule(plan, wc, s).operations.set_index(["part", "op"])
    # two different parts start at the same time on two cutting machines: that is fine
    assert ops.loc[("P1", 10), "start"] == ops.loc[("P2", 10), "start"] == START
    # the same part's next step waits for its previous step
    assert ops.loc[("P1", 20), "start"] >= ops.loc[("P1", 10), "finish"]
    # the assembly starts only when all parts are finished
    assert ops.loc[("ASSY", 10), "assembly"]
    assert ops.loc[("ASSY", 10), "start"] >= max(ops.loc[("P1", 20), "finish"], ops.loc[("P2", 10), "finish"])


def test_holidays_are_closed():
    from datetime import date
    wc = _wc(M=(1, 8))
    plan = _plan([("A", 10, "M", 12, "2027-01-10")])
    s = Settings(start=datetime(2026, 12, 23, 6, 0))   # Wed; 24-26.12 are holidays
    op = schedule(plan, wc, s).operations.iloc[0]
    assert op.finish == datetime(2026, 12, 28, 10, 0)   # 8 h on 23.12, 4 h on Mon 28.12


def test_capacity_exceptions_from_file():
    from datetime import date
    from stremet_scheduler import read_capacity_exceptions, parse_holidays
    exc = read_capacity_exceptions(SAMPLES / "capacity_exceptions.csv")
    assert exc[("*", date(2026, 12, 31))] == (8.0, None)
    assert exc[("LASER", date(2026, 12, 19))] == (8.0, 1.0)
    assert parse_holidays("24.12.2026, 2027-01-06") == {date(2026, 12, 24), date(2027, 1, 6)}


def test_exception_closes_a_day_and_opens_a_saturday():
    from datetime import date
    wc = _wc(M=(1, 8))
    plan = _plan([("A", 10, "M", 12, "2026-12-20")])
    s = Settings(start=START, exceptions={("M", date(2026, 12, 10)): (0.0, None),      # Thu closed
                                          ("M", date(2026, 12, 12)): (4.0, None)})     # Sat 4 h
    op = schedule(plan, wc, s).operations.iloc[0]
    # Wed 8 h + Fri 4 h -> done Fri 10:00 (Thu closed)
    assert op.finish == datetime(2026, 12, 11, 10, 0)


def test_exception_changes_machine_count():
    from datetime import date
    wc = _wc(M=(2, 8))
    plan = _plan([("A", 10, "M", 8, "2026-12-20"), ("B", 10, "M", 8, "2026-12-20")])
    s = Settings(start=START, exceptions={("M", date(2026, 12, 9)): (None, 1.0)})   # only one machine on Wed
    ops = schedule(plan, wc, s).operations.sort_values("finish")
    assert ops.finish.iloc[0] == datetime(2026, 12, 9, 14, 0)
    assert ops.finish.iloc[1] == datetime(2026, 12, 10, 14, 0)
