"""Read Monitor ERP list exports (Excel or CSV) into normalised tables."""
from pathlib import Path
import pandas as pd

WORK_CENTER_COLUMNS = {
    "Work center": "code", "Name": "name", "No. of machines/pers.": "units",
    "Avail. factor": "avail_pct", "Basic time": "hours_per_day",
}

PLAN_COLUMNS = {
    "Work center": "work_center", "Name": "work_center_name", "Type": "type",
    "Order number": "order", "Part number": "part", "Part name": "part_name", "Op.": "op",
    "Pl. start": "planned_start", "Pl. finish": "planned_finish", "New finish": "monitor_new_finish",
    "Diff.": "monitor_diff", "Remain. total time": "remaining_hours", "Remain. qty": "remaining_qty",
    "Status (op.)": "op_status",
}


def _read(src) -> pd.DataFrame:
    name = getattr(src, "name", str(src))
    if Path(name).suffix.lower() in (".csv", ".txt"):
        return pd.read_csv(src)
    return pd.read_excel(src)


def read_work_centers(src) -> pd.DataFrame:
    """Monitor 'Work center list'. Work centres with hours_per_day < 1 are marked unused."""
    df = _read(src).rename(columns=WORK_CENTER_COLUMNS)
    missing = set(WORK_CENTER_COLUMNS.values()) - set(df.columns)
    if missing:
        raise ValueError(f"Work center list is missing columns: {sorted(missing)}")
    df = df[list(WORK_CENTER_COLUMNS.values())].dropna(subset=["code"]).copy()
    df["code"] = df["code"].astype(str)
    for c in ("units", "avail_pct", "hours_per_day"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["active"] = df["hours_per_day"] >= 1
    df["effective_hours_per_day"] = (df.units * df.hours_per_day * df.avail_pct / 100).where(df.active, 0).round(1)
    return df.set_index("code")


def read_priority_plan(src) -> pd.DataFrame:
    """Monitor 'Priority plan list': one row per open operation.

    Orders whose number starts with '#' are suggestions for orders the designer has not
    designed yet; they are flagged as forecast.
    """
    df = _read(src).rename(columns=PLAN_COLUMNS)
    required = {"work_center", "order", "op", "planned_start", "planned_finish", "remaining_hours"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Priority plan is missing columns: {sorted(missing)}")
    keep = [c for c in PLAN_COLUMNS.values() if c in df.columns]
    df = df[keep].copy()
    df["order"] = df["order"].astype(str)
    df["work_center"] = df["work_center"].astype(str)
    df["op"] = pd.to_numeric(df["op"], errors="coerce").fillna(0).astype(int)
    for c in ("planned_start", "planned_finish", "monitor_new_finish"):
        if c in df.columns:
            df[c] = pd.to_datetime(df[c], errors="coerce")
    df["remaining_hours"] = pd.to_numeric(df["remaining_hours"], errors="coerce").fillna(0.0)
    if "type" not in df.columns:
        df["type"] = "Machine"
    if "op_status" not in df.columns:
        df["op_status"] = None
    df["forecast"] = df["order"].str.startswith("#")
    return df.reset_index(drop=True)
