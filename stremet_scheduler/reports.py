"""Summaries of a schedule for the planner: KPIs, daily load, backlog, late orders."""
from datetime import datetime, timedelta

import pandas as pd

from .scheduler import ScheduleResult


def working_days(res: ScheduleResult, n: int) -> list:
    s, days, d = res.settings, [], res.settings.start.date()
    while len(days) < n and (d - s.start.date()).days < s.horizon_days:
        if d.weekday() in s.workdays and d not in s.holidays:
            days.append(d)
        d += timedelta(days=1)
    return days


def daily_load(res: ScheduleResult, n_days: int = 20) -> pd.DataFrame:
    """Share of each work centre's working hours that is booked, per working day."""
    rows = []
    for code, units in res.units.items():
        for d in working_days(res, n_days):
            day_start = datetime.combine(d, datetime.min.time())
            day_end = day_start + timedelta(days=1, hours=res.settings.day_start_hour)  # include unmanned night
            cap = busy = 0.0
            for u in units:
                w0, w1 = u.to_work(max(day_start, res.settings.start)), u.to_work(day_end)
                cap += w1 - w0
                busy += u.busy_between(w0, w1)
            if cap > 0:
                rows.append(dict(work_center=code, day=pd.Timestamp(d), load_pct=round(100 * busy / cap),
                                 booked_hours=round(busy, 1), capacity_hours=round(cap, 1)))
    return pd.DataFrame(rows)


def order_summary(res: ScheduleResult) -> pd.DataFrame:
    o = res.operations
    g = o.groupby("order").agg(finish=("finish", "max"), due=("order_due", "max"), ops=("op", "count"),
                               monitor_late=("monitor_diff", lambda x: bool((pd.to_numeric(x, errors="coerce") > 0).any())))
    g["late_days"] = ((g.finish - g.due).dt.total_seconds() / 86400).clip(lower=0).round(1)
    last = o.sort_values("finish").groupby("order").tail(1).set_index("order")["work_center"]
    g["last_step"] = last
    return g.sort_values("late_days", ascending=False)


def kpis(res: ScheduleResult) -> dict:
    od = order_summary(res)
    late = od[od.late_days > 0.01]
    return dict(
        orders=len(od), operations=len(res.operations),
        orders_late=len(late), orders_late_in_monitor=int(od.monitor_late.sum()),
        orders_past_due_now=int((od.due < res.settings.start).sum()),
        median_days_late=float(late.late_days.median()) if len(late) else 0.0,
        all_work_done=od.finish.max(),
    )


def work_center_summary(res: ScheduleResult, plan: pd.DataFrame | None = None) -> pd.DataFrame:
    o = res.operations
    booked = o[~o.unit.isin(["subcontract", "no capacity", "-"])]
    g = booked.groupby("work_center").agg(hours=("hours", "sum"), busy_until=("finish", "max"),
                                          late_ops=("late_days", lambda x: int((x > 0).sum())))
    wc = res.work_centers
    g["name"] = wc.name.reindex(g.index)
    g["capacity_h_per_day"] = wc.effective_hours_per_day.reindex(g.index)
    g["days_of_work"] = (g.hours / g.capacity_h_per_day).round(1)
    if plan is not None:
        g["forecast_hours"] = plan[plan.forecast].groupby("work_center")["remaining_hours"].sum().reindex(g.index).fillna(0).round(1)
    g["hours"] = g.hours.round(1)
    return g.sort_values("days_of_work", ascending=False)
