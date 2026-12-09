"""Machine units with shift calendars, booked in 'working-hour' coordinates.

Each unit has a list of working intervals (real time). Working-hour coordinates count only
the hours inside those intervals, so an operation of 10 h that starts 2 h before the end of
a shift simply continues in the next shift.
"""
import bisect
from datetime import datetime, timedelta, date

from .settings import Settings


def unit_intervals(hours_per_day: float, fraction: float, s: Settings,
                   code: str = "", unit_index: int = 0) -> list[tuple[datetime, datetime]]:
    """Working intervals of one unit. `fraction` < 1 is a part-time unit (e.g. the .5 of 4.5)."""
    out = []
    for i in range(s.horizon_days):
        d: date = s.start.date() + timedelta(days=i)
        hours, frac = hours_per_day, fraction
        exc = s.exceptions.get((code, d)) or s.exceptions.get(("*", d))
        if exc:
            ex_hours, ex_machines = exc
            if ex_hours is not None:
                hours = ex_hours
            if ex_machines is not None:   # fewer (or more) machines that day
                frac = max(0.0, min(1.0, ex_machines - unit_index))
        elif d.weekday() not in s.workdays or d in s.holidays:
            continue
        if hours <= 0 or frac <= 0:
            continue
        a = datetime.combine(d, datetime.min.time()) + timedelta(hours=s.day_start_hour)
        b = a + timedelta(hours=hours * frac)
        a = max(a, s.start)
        if b > a:
            out.append((a, b))
    return out


class Unit:
    """One machine (or one operator position) of a work centre."""

    def __init__(self, name: str, intervals: list[tuple[datetime, datetime]]):
        self.name = name
        self.ivs = intervals
        self.cum = [0.0]
        for a, b in intervals:
            self.cum.append(self.cum[-1] + (b - a).total_seconds() / 3600)
        self.busy: list[tuple[float, float]] = []

    @property
    def capacity_hours(self) -> float:
        return self.cum[-1]

    def to_work(self, t: datetime) -> float:
        for i, (a, b) in enumerate(self.ivs):
            if t < b:
                return self.cum[i] + max(0.0, (t - a).total_seconds() / 3600)
        return self.cum[-1]

    def to_time(self, w: float, is_end: bool = False) -> datetime:
        if not self.ivs:
            raise ValueError(f"{self.name} has no working time in the horizon")
        i = bisect.bisect_right(self.cum, w) - 1
        if is_end and i > 0 and abs(self.cum[i] - w) < 1e-9:
            i -= 1  # a job that ends exactly at shift end ends there, not at the next shift start
        i = max(0, min(i, len(self.ivs) - 1))
        return self.ivs[i][0] + timedelta(hours=w - self.cum[i])

    def earliest_slot(self, w0: float, duration: float) -> float:
        """First start >= w0 with a free gap of `duration` working hours (fills gaps)."""
        t = w0
        for a, b in self.busy:
            if b <= t:
                continue
            if a - t >= duration - 1e-9:
                return t
            t = max(t, b)
        return t

    def book(self, w_start: float, duration: float) -> None:
        bisect.insort(self.busy, (w_start, w_start + duration))

    def busy_between(self, w0: float, w1: float) -> float:
        return sum(max(0.0, min(b, w1) - max(a, w0)) for a, b in self.busy)
