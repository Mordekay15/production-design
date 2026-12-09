from dataclasses import dataclass, field
from datetime import date, datetime


def _finnish_holidays_2026_2027() -> set[date]:
    return {date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26),
            date(2027, 1, 1), date(2027, 1, 6), date(2027, 4, 2), date(2027, 4, 5),
            date(2027, 5, 1), date(2027, 5, 6), date(2027, 6, 25)}


@dataclass
class Settings:
    """Planning assumptions. Everything here is a default that the planner can change."""
    start: datetime = field(default_factory=lambda: datetime.now().replace(second=0, microsecond=0))
    # The day starts with the morning shift. A work centre with N hours per day in Monitor
    # works N hours from this time (16 h = 06-22, 20 h = 06-02 with unmanned night hours).
    day_start_hour: int = 6
    workdays: tuple[int, ...] = (0, 1, 2, 3, 4)  # Mon-Fri
    holidays: set[date] = field(default_factory=_finnish_holidays_2026_2027)
    horizon_days: int = 180
    include_forecast: bool = False  # schedule "#" orders (not yet designed) too
    default_subcontract_days: int = 7
    # Per-day capacity exceptions, like Monitor's "Poikkeava kapasiteetti":
    # (work centre or "*", date) -> (hours that day or None, machines that day or None).
    # An exception beats weekends and holidays, so it can also open a Saturday.
    exceptions: dict = field(default_factory=dict)
    # Work centres where a part's routing normally begins (cutting / punching). In an order with
    # several parts, a part whose remaining routing starts at op 10 somewhere else (assembly,
    # welding, a partner) is treated as the assembly and waits until the order's other parts are done.
    first_step_work_centers: tuple[str, ...] = ("LASERIT", "COMBI", "SBE6", "EMZ3610", "E5X", "E525", "A520", "A420", "SAHA")
    # Order of machine rows in the timeline, following the flow of work through the plant.
    # Work centres not listed here are added after these, ordered by their typical routing step.
    row_order: tuple[str, ...] = (
        "LASERIT", "COMBI", "SBE6", "EMZ3610", "E5X", "E525", "A520", "A420",          # cutting & punching
        "SÄRMISOT", "SÄRMPIEN", "EG6013AR", "LVDROBO", "ISOROBO", "BENDERIT",           # bending
        "MANKELIT", "CFORMER", "PRÄSSIT",
        "PURPKONE", "HIONTA", "RUMPU", "KIERT", "SEEVAUS", "SAHA", "MERK_1",           # finishing
        "HOLKONE1", "PEMKONET", "PHITSAUS", "HITKONET",                                 # joining & welding
        "KOKP_1", "KOKP_3", "TOIMISTO",                                                 # assembly & office
    )
