"""Finite-capacity, late-first forward scheduler.

Rules (agreed 9.12.2026):
1. Orders already started go first, then orders by earliest planned finish (late first).
2. An operation starts only after the order's earlier operations are finished.
3. Each operation goes to the unit of its work centre where it finishes first.
4. Work centres with more than 16 h per day keep running unmanned after the evening shift.
5. '#' orders (not designed yet) reserve no capacity unless Settings.include_forecast is set.
"""
import math
from dataclasses import dataclass
from datetime import timedelta

import pandas as pd

from .calendar import Unit, unit_intervals
from .settings import Settings


@dataclass
class ScheduleResult:
    operations: pd.DataFrame          # one row per scheduled operation
    units: dict[str, list[Unit]]      # work centre -> its units, with bookings
    work_centers: pd.DataFrame
    settings: Settings


def build_units(work_centers: pd.DataFrame, s: Settings) -> dict[str, list[Unit]]:
    units = {}
    for code, wc in work_centers.iterrows():
        if not wc.active or wc.units <= 0:
            continue
        whole = math.floor(wc.units)
        n = math.ceil(wc.units)
        units[code] = [
            Unit(f"{code}-{j + 1}", unit_intervals(wc.hours_per_day, 1.0 if j < whole else wc.units - whole, s))
            for j in range(n)
        ]
    return units


def schedule(plan: pd.DataFrame, work_centers: pd.DataFrame, s: Settings | None = None) -> ScheduleResult:
    s = s or Settings()
    units = build_units(work_centers, s)
    ops = plan if s.include_forecast else plan[~plan.forecast]
    ops = ops.copy()
    ops["order_due"] = ops.groupby("order")["planned_finish"].transform("max")
    ops["order_started"] = ops.groupby("order")["op_status"].transform(lambda x: x.eq("Started").any())
    ops = ops.sort_values(["order_started", "order_due", "order", "op"], ascending=[False, True, True, True])

    finished: dict[str, dict[int, object]] = {}
    rows = []
    for r in ops.itertuples(index=False):
        prev = finished.setdefault(r.order, {})
        ready = max([s.start] + [t for op, t in prev.items() if op < r.op])
        code = r.work_center
        if r.type == "Subcontract" or code not in units:
            if pd.notna(r.planned_start) and pd.notna(r.planned_finish):
                lead = max(1, (r.planned_finish - r.planned_start).days + 1)
            else:
                lead = s.default_subcontract_days
            start, end, unit = ready, ready + timedelta(days=lead), "subcontract" if r.type == "Subcontract" else "no capacity"
        elif r.remaining_hours <= 0:
            start, end, unit = ready, ready, "-"
        else:
            avail = work_centers.at[code, "avail_pct"] / 100 or 1.0
            dur = r.remaining_hours / avail
            best = None
            for u in units[code]:
                w = u.earliest_slot(u.to_work(ready), dur)
                fin = u.to_time(w + dur, is_end=True)
                if best is None or fin < best[0]:
                    best = (fin, w, u)
            end, w, u = best
            u.book(w, dur)
            start, unit = u.to_time(w), u.name
        prev[r.op] = max(prev.get(r.op, s.start), end)
        rows.append(dict(order=r.order, part=getattr(r, "part", None), part_name=getattr(r, "part_name", None),
                         op=r.op, work_center=code, unit=unit, type=r.type, forecast=r.forecast,
                         hours=round(float(r.remaining_hours), 3), qty=getattr(r, "remaining_qty", None), status=r.op_status,
                         start=start, finish=end,
                         planned_finish=r.planned_finish, order_due=r.order_due,
                         monitor_diff=getattr(r, "monitor_diff", None)))
    out = pd.DataFrame(rows)
    if len(out):
        out["late_days"] = ((out.finish - out.planned_finish).dt.total_seconds() / 86400).clip(lower=0).round(2)
    return ScheduleResult(out, units, work_centers, s)
