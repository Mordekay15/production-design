"""Finite-capacity, late-first forward scheduler.

Rules (agreed 9.12.2026):
1. Orders already started go first, then orders by earliest planned finish (late first).
2. An operation starts only after the same part's earlier operations are finished. In an order
   with several parts, the assembly (a part whose routing starts at op 10 outside cutting) starts
   only after all the order's other parts are finished.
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
        # Extra units for days when an exception adds machines (they get no time on normal days).
        extra = max([m for (c, _), (_, m) in s.exceptions.items() if c in (code, "*") and m is not None] or [0])
        n = max(math.ceil(wc.units), math.ceil(extra))
        units[code] = [
            Unit(f"{code}-{j + 1}", unit_intervals(
                wc.hours_per_day, 1.0 if j < whole else max(0.0, wc.units - j), s, code, j))
            for j in range(n)
        ]
        units[code] = [u for u in units[code] if u.ivs] or units[code][:1]
    return units


def _assembly_flags(ops: pd.DataFrame, s: Settings) -> pd.Series:
    """True for the operations of a part that is the assembly of a multi-part order."""
    parts = ops.groupby("order")["part"].transform("nunique")
    first = ops.sort_values("op").groupby(["order", "part"]).agg(first_op=("op", "first"), first_wc=("work_center", "first"))
    is_asm = (first.first_op == 10) & ~first.first_wc.isin(s.first_step_work_centers)
    flag = pd.Series([is_asm.get((o, p), False) for o, p in zip(ops["order"], ops["part"])], index=ops.index)
    return flag & (parts > 1)


def schedule(plan: pd.DataFrame, work_centers: pd.DataFrame, s: Settings | None = None) -> ScheduleResult:
    s = s or Settings()
    units = build_units(work_centers, s)
    ops = plan if s.include_forecast else plan[~plan.forecast]
    ops = ops.copy()
    if "part" not in ops.columns:
        ops["part"] = ""
    ops["part"] = ops["part"].fillna("").astype(str)
    ops["order_due"] = ops.groupby("order")["planned_finish"].transform("max")
    ops["order_started"] = ops.groupby("order")["op_status"].transform(lambda x: x.eq("Started").any())
    ops["assembly"] = _assembly_flags(ops, s)
    # Within an order the parts go first, the assembly after them.
    ops = ops.sort_values(["order_started", "order_due", "order", "assembly", "part", "op"],
                          ascending=[False, True, True, True, True, True])

    finished: dict[tuple, dict[int, object]] = {}      # (order, part) -> {op: finish}
    parts_done: dict[str, object] = {}                # order -> latest finish of its non-assembly parts
    rows = []
    for r in ops.itertuples(index=False):
        key = (r.order, r.part)
        prev = finished.setdefault(key, {})
        ready = max([s.start] + [t for op, t in prev.items() if op < r.op])
        if r.assembly and not prev:
            ready = max(ready, parts_done.get(r.order, s.start))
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
        if not r.assembly:
            parts_done[r.order] = max(parts_done.get(r.order, s.start), end)
        rows.append(dict(order=r.order, part=r.part, assembly=bool(r.assembly), part_name=getattr(r, "part_name", None),
                         op=r.op, work_center=code, unit=unit, type=r.type, forecast=r.forecast,
                         hours=round(float(r.remaining_hours), 3), qty=getattr(r, "remaining_qty", None), status=r.op_status,
                         start=start, finish=end,
                         planned_finish=r.planned_finish, order_due=r.order_due,
                         monitor_diff=getattr(r, "monitor_diff", None)))
    out = pd.DataFrame(rows)
    if len(out):
        out["late_days"] = ((out.finish - out.planned_finish).dt.total_seconds() / 86400).clip(lower=0).round(2)
    return ScheduleResult(out, units, work_centers, s)
