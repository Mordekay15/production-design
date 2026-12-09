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
   - an operation waits for the same part's earlier operations (routing order); different parts of
     one order run in parallel, and the assembly part (routing starting at op 10 outside cutting)
     starts only when the order's other parts are done;
   - each work center has as many units as Monitor says (`No. of machines/pers.`), working
     `Basic time` hours from 06:00 on weekdays (16 h = 06–14 + 14–22; 20 h = also unmanned until 02:00);
   - weekends and holidays are closed (default list: 24–26.12, 1.1, 6.1 and the 2027 Finnish
     public holidays, editable in the app or with `--holidays`);
   - per-day **capacity exceptions**, like Monitor's *Poikkeava kapasiteetti*, can change a work
     center's hours or machine count on a given day, close it, or open a weekend day
     (see `samples/capacity_exceptions.csv`: `work_center` (`*` = all), `date`, `hours`, `machines`);
   - durations are divided by the availability factor (80% → ×1.25);
   - subcontract steps (`AH-…`) take Monitor's planned lead time;
   - `#` orders (not yet designed) reserve no capacity unless you tick *Also schedule '#' orders*.
3. You get KPIs, a **machine timeline**, a daily load heatmap per work center, the backlog per
   work center and the list of late orders.

### Machine timeline

One row per machine unit, ordered along the flow of work (cutting → bending → finishing →
joining → assembly). Working time is shaded green, each job shows `order/op (hours)`, late
jobs have a red outline and a red line marks the schedule start.

- **Search by order number** (or click a job): the order's operations turn orange, the rest
  fade, and a line shows the path through the machines step by step.
- Navigate with « ‹ date › », **Now**, drag to scroll (with momentum), **−/+**, Ctrl+wheel or trackpad pinch for smooth zoom from weeks down to minutes, and
  filter to one workstation.
- The same view is saved as a standalone `out/timeline.html` by the command line, and can be
  downloaded from the app, so it can be opened in any browser without Python.

Not yet modelled: moving work between alternative machines, operator limits per shift,
separate setup times, material/thickness constraints.

## Run it

Inside the `production-design` folder, create and activate a virtual environment once:

```bash
# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# Mac / Linux
python3 -m venv .venv
source .venv/bin/activate
```

Then install and run (next time: just activate and run):

```bash
pip install -r requirements.txt   # or: pip install -e ".[dev]"
streamlit run app.py              # planner app: upload the two exports in the sidebar
stremet-schedule --plan data/plan.xlsx --work-centers data/wc.xlsx --out out/ \
    [--exceptions data/exceptions.csv] [--holidays "24.12.2026, 25.12.2026"]   # command line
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
| `stremet_scheduler/timeline.py`, `assets/timeline.html` | Interactive machine timeline |
| `app.py` | Streamlit planner app |
| `tests/` | Unit tests on small synthetic cases |

## Roadmap

1. MVP on Monitor exports (this version)
2. Alternative machines: move work from overloaded to idle work centers where the part fits
3. Operators per shift as a limit (press brakes, welding)
4. Read orders and routings straight from Monitor's API instead of Excel exports
5. Optimisation (e.g. OR-Tools CP-SAT) once the data is reliable
