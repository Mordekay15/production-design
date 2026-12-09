# Stremet production scheduler

A finite-capacity scheduling tool for Stremet's sheet metal production, built on top of
exports from **Monitor ERP**. It answers three questions every morning:

- Which work centers are overloaded, and which sit idle, over the next weeks?
- In what order should each machine run its jobs so that late orders catch up first?
- Which orders will still be late, and where do they get stuck?

## How it works

1. Export two lists from Monitor: **Priority plan list** (every open operation) and
   **Work center list** (machines/people, hours per day and availability factor).
2. The scheduler places every operation of every firm order on a real machine unit:
   - orders already started go first, then orders by earliest planned finish (**late first**);
   - an operation waits for the order's earlier operations (routing order);
   - each work center has as many units as Monitor says (`No. of machines/pers.`), working
     `Basic time` hours from 06:00 on weekdays (16 h = 06–14 + 14–22; 20 h = also unmanned until 02:00);
   - durations are divided by the availability factor (80% → ×1.25);
   - subcontract steps (`AH-…`) take Monitor's planned lead time;
   - `#` orders (not yet designed) reserve no capacity unless you tick *Also schedule '#' orders*.
3. You get KPIs, a daily load heatmap per work center, a machine timeline (Gantt), the
   backlog per work center and the list of late orders.

Not yet modelled: moving work between alternative machines, operator limits per shift,
separate setup times, material/thickness constraints.

## Run it

```bash
pip install -e ".[dev]"
streamlit run app.py              # planner app: upload the two exports in the sidebar
stremet-schedule --plan data/plan.xlsx --work-centers data/wc.xlsx --out out/   # command line
pytest                            # tests
```

Try it without company data: `samples/priority_plan.csv` and `samples/work_centers.csv` are
small made-up examples in Monitor's column format.

## Data and privacy

This repository is public. Real Monitor exports belong in `data/` (ignored by git) and are never
committed. Results are written to `out/` (also ignored).

## Layout

| Path | What |
| --- | --- |
| `stremet_scheduler/monitor_import.py` | Reads Monitor exports into normalised tables |
| `stremet_scheduler/settings.py` | Shifts, workdays, holidays, horizon |
| `stremet_scheduler/calendar.py` | Machine units with shift calendars and bookings |
| `stremet_scheduler/scheduler.py` | The late-first finite-capacity scheduler |
| `stremet_scheduler/reports.py` | KPIs, daily load, backlog, late orders |
| `app.py` | Streamlit planner app |
| `tests/` | Unit tests on small synthetic cases |

## Roadmap

1. MVP on Monitor exports (this version)
2. Alternative machines: move work from overloaded to idle work centers where the part fits
3. Operators per shift as a limit (press brakes, welding)
4. Read orders and routings straight from Monitor's API instead of Excel exports
5. Optimisation (e.g. OR-Tools CP-SAT) once the data is reliable
