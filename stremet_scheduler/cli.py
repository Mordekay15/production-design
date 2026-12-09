"""Command line: stremet-schedule --plan plan.xlsx --work-centers wc.xlsx --out out/"""
import argparse
from datetime import datetime
from pathlib import Path

from . import read_priority_plan, read_work_centers, read_capacity_exceptions, parse_holidays, schedule, Settings
from .reports import daily_load, kpis, order_summary, work_center_summary
from .timeline import timeline_html


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", required=True, help="Monitor Priority plan list export (.xlsx/.csv)")
    p.add_argument("--work-centers", required=True, help="Monitor Work center list export (.xlsx/.csv)")
    p.add_argument("--out", default="out", help="output folder")
    p.add_argument("--start", help="schedule start, e.g. 2026-12-09T10:30 (default: now)")
    p.add_argument("--exceptions", help="per-day capacity exceptions (.csv/.xlsx): work_center, date, hours, machines")
    p.add_argument("--holidays", help="replace the holiday list, e.g. '24.12.2026, 25.12.2026'")
    p.add_argument("--include-forecast", action="store_true", help="also schedule '#' orders")
    a = p.parse_args(argv)

    s = Settings(include_forecast=a.include_forecast)
    if a.start:
        s.start = datetime.fromisoformat(a.start)
    if a.exceptions:
        s.exceptions = read_capacity_exceptions(a.exceptions)
    if a.holidays is not None:
        s.holidays = parse_holidays(a.holidays)
    plan, wc = read_priority_plan(a.plan), read_work_centers(a.work_centers)
    res = schedule(plan, wc, s)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    res.operations.sort_values(["work_center", "unit", "start"]).to_csv(out / "schedule.csv", index=False)
    daily_load(res).to_csv(out / "daily_load.csv", index=False)
    work_center_summary(res, plan).to_csv(out / "work_centers.csv")
    order_summary(res).to_csv(out / "orders.csv")
    (out / "timeline.html").write_text(timeline_html(res, "Stremet machine timeline"), encoding="utf-8")
    for k, v in kpis(res).items():
        print(f"{k:24} {v}")
    print(f"Wrote schedule.csv, daily_load.csv, work_centers.csv, orders.csv, timeline.html to {out}/")


if __name__ == "__main__":
    main()
