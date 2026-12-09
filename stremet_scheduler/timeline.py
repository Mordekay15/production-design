"""Interactive machine timeline (one row per machine unit) as a self-contained HTML page.

Times are local wall-clock times; they are passed to the browser as if they were UTC and
always formatted in UTC there, so the page shows the same clock times in any time zone.
"""
import json
import re
from datetime import timedelta
from pathlib import Path

import pandas as pd

from .scheduler import ScheduleResult

_TEMPLATE = Path(__file__).with_name("assets") / "timeline.html"
_NOT_MACHINES = {"subcontract", "no capacity", "-"}


def _ms(t) -> int:
    return int(pd.Timestamp(t).value // 1_000_000)


def base_order(order: str) -> str:
    """Monitor sub-orders share a base number: M22997-10, M22997-60 -> M22997."""
    m = re.match(r"^(.+)-\d+$", order)
    return m.group(1) if m else order


def _num(v):
    return None if v is None or pd.isna(v) else float(v)


def timeline_data(res: ScheduleResult) -> dict:
    ops = res.operations
    booked = ops[~ops.unit.isin(_NOT_MACHINES)]
    horizon_end = (booked.finish.max() if len(booked) else res.settings.start) + timedelta(days=7)
    # Rows follow the flow of work: the configured order first, then by typical routing step.
    flow = booked.groupby("work_center").op.mean().to_dict()
    rank = {c: i for i, c in enumerate(res.settings.row_order)}
    names = res.work_centers.name.to_dict()
    units, shifts = [], {}
    for code in sorted(res.units, key=lambda c: (rank.get(c, len(rank)), flow.get(c, 999), c)):
        for u in res.units[code]:
            units.append(dict(id=u.name, wc=code, wc_name=str(names.get(code, code))))
            shifts[u.name] = [[_ms(a), _ms(b)] for a, b in u.ivs if a < horizon_end]
    ivs = {u.name: u.ivs for us in res.units.values() for u in us}
    jobs = []
    for r in booked.itertuples(index=False):
        # A job that runs over a break is drawn as separate pieces inside the working time.
        segs = [[_ms(max(a, r.start)), _ms(min(b, r.finish))] for a, b in ivs[r.unit] if a < r.finish and b > r.start]
        jobs.append(dict(u=r.unit, s=_ms(r.start), e=_ms(r.finish), sg=segs or [[_ms(r.start), _ms(r.finish)]],
                         o=str(r.order), pt=str(r.part or ""), a=bool(r.assembly), op=int(r.op), h=round(float(r.hours), 2), wc=r.work_center,
                         p=str(r.part_name or r.part or ""),
                         pf=_ms(r.planned_finish) if pd.notna(r.planned_finish) else None,
                         late=float(r.late_days or 0), fc=bool(r.forecast)))
    # Subcontract steps are shown in the order path only, not as machine bars.
    other = [dict(s=_ms(r.start), e=_ms(r.finish), o=str(r.order), op=int(r.op), wc=r.work_center)
             for r in ops[ops.unit.isin({"subcontract"})].itertuples(index=False)]
    # Everything inside each order (all parts and operations, also subcontract steps) for the order panel.
    orders = {}
    for r in ops.sort_values(["order", "op", "start"]).itertuples(index=False):
        orders.setdefault(base_order(str(r.order)), []).append(dict(
            o=str(r.order), part=str(r.part or ""), a=bool(r.assembly), p=str(r.part_name or ""), op=int(r.op), wc=r.work_center,
            u=r.unit, h=round(float(r.hours), 2), q=_num(r.qty), st=None if pd.isna(r.status) else str(r.status),
            s=_ms(r.start), e=_ms(r.finish), pf=_ms(r.planned_finish) if pd.notna(r.planned_finish) else None,
            late=float(r.late_days or 0), fc=bool(r.forecast)))
    return dict(now=_ms(res.settings.start), units=units, shifts=shifts, jobs=jobs, subcontract=other, orders=orders)


def timeline_html(res: ScheduleResult, title: str = "Machine timeline") -> str:
    data = json.dumps(timeline_data(res), separators=(",", ":")).replace("</", "<\\/")
    return _TEMPLATE.read_text(encoding="utf-8").replace("__TITLE__", title).replace("__DATA__", data)
