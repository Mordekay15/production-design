"""Planner app: streamlit run app.py"""
from datetime import datetime, time

import pandas as pd
import plotly.express as px
import streamlit as st

from stremet_scheduler import read_priority_plan, read_work_centers, schedule, Settings
from stremet_scheduler.reports import daily_load, kpis, order_summary, work_center_summary

st.set_page_config(page_title="Stremet production scheduler", layout="wide")
st.title("Stremet production scheduler")
st.caption("Upload today's exports from Monitor. Firm orders are scheduled late-first on real shifts; "
           "'#' orders (not designed yet) are shown as forecast load.")

with st.sidebar:
    st.header("Monitor exports")
    plan_file = st.file_uploader("Priority plan list (.xlsx/.csv)", type=["xlsx", "csv"])
    wc_file = st.file_uploader("Work center list (.xlsx/.csv)", type=["xlsx", "csv"])
    st.header("Settings")
    d = st.date_input("Schedule from", datetime.now().date())
    t = st.time_input("Time", time(6, 0))
    include_fc = st.checkbox("Also schedule '#' orders", value=False)
    n_days = st.slider("Days in load view", 5, 40, 20)

if not (plan_file and wc_file):
    st.info("Upload both exports in the sidebar to build a schedule.")
    st.stop()


@st.cache_data(show_spinner="Scheduling…")
def run(plan_bytes, plan_name, wc_bytes, wc_name, start, include_fc, n_days):
    import io
    pf, wf = io.BytesIO(plan_bytes), io.BytesIO(wc_bytes)
    pf.name, wf.name = plan_name, wc_name
    plan, wc = read_priority_plan(pf), read_work_centers(wf)
    res = schedule(plan, wc, Settings(start=start, include_forecast=include_fc))
    return (res.operations, daily_load(res, n_days), work_center_summary(res, plan),
            order_summary(res), kpis(res))


ops, load, wcs, orders, k = run(plan_file.getvalue(), plan_file.name, wc_file.getvalue(), wc_file.name,
                                datetime.combine(d, t), include_fc, n_days)

c = st.columns(4)
c[0].metric("Orders finishing late", k["orders_late"], f"{k['orders_late'] - k['orders_late_in_monitor']:+d} vs Monitor plan",
            delta_color="inverse")
c[1].metric("Already past due", k["orders_past_due_now"])
c[2].metric("Median days late", f"{k['median_days_late']:.1f}")
c[3].metric("All work done by", pd.Timestamp(k["all_work_done"]).strftime("%d.%m.%Y"))

tab_load, tab_gantt, tab_wc, tab_late, tab_ops = st.tabs(
    ["Machine load", "Machine timeline", "Work centers", "Late orders", "All operations"])

with tab_load:
    st.subheader("Daily load by work center")
    order = load.groupby("work_center").load_pct.sum().sort_values(ascending=False).index
    grid = load.pivot(index="work_center", columns="day", values="load_pct").reindex(order)
    grid.columns = [c.strftime("%a %d.%m") for c in grid.columns]
    fig = px.imshow(grid, color_continuous_scale="Blues", zmin=0, zmax=100, aspect="auto",
                    labels=dict(color="Load %", x="", y=""))
    fig.update_layout(height=max(400, 22 * len(grid)), margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Dark = fully booked, white = idle. Idle cells next to dark rows show where work could move.")

with tab_gantt:
    st.subheader("Machine timeline")
    centers = sorted(ops.loc[~ops.unit.isin(["subcontract", "no capacity", "-"]), "work_center"].unique())
    default = [w for w in wcs.index[:3] if w in centers]
    pick = st.multiselect("Work centers", centers, default=default)
    g = ops[ops.work_center.isin(pick) & ~ops.unit.isin(["subcontract", "no capacity", "-"])].copy()
    if len(g):
        g["late"] = g.late_days.gt(0).map({True: "late", False: "on time"})
        fig = px.timeline(g, x_start="start", x_end="finish", y="unit", color="late", hover_name="order",
                          hover_data=["part_name", "op", "hours", "planned_finish"],
                          color_discrete_map={"late": "#d62728", "on time": "#1f77b4"})
        fig.update_yaxes(autorange="reversed", title="")
        fig.update_layout(height=max(300, 40 * g.unit.nunique()), margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, use_container_width=True)

with tab_wc:
    st.subheader("Backlog and when each work center is free")
    st.dataframe(wcs, use_container_width=True)

with tab_late:
    st.subheader("Orders finishing after their planned finish")
    st.dataframe(orders[orders.late_days > 0], use_container_width=True)

with tab_ops:
    st.dataframe(ops.sort_values(["work_center", "unit", "start"]), use_container_width=True)
    st.download_button("Download schedule (CSV)", ops.to_csv(index=False).encode(), "schedule.csv", "text/csv")
