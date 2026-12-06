"""Shifts (Version 7.4): when is someone at work – including night shifts that end the next morning.

Learning note: comparing clock times breaks for a night shift (22:30–07:00: "02:00 >= 22:30" is false, yet the
porter is at work). So everything is measured as MINUTES SINCE THE SHIFT STARTED: the shift that contains a moment
started today or – for a night shift after midnight – yesterday.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass(frozen=True)
class Shift:
    start: time
    end: time
    brk: time | None = None

    @property
    def length(self) -> int:
        """Minutes, also across midnight."""
        return (_m(self.end) - _m(self.start)) % 1440 or 1440

    @property
    def break_after(self) -> int | None:
        return None if self.brk is None else (_m(self.brk) - _m(self.start)) % 1440

    @property
    def label(self) -> str:
        return f"{self.start:%H:%M}–{self.end:%H:%M}"

    def started(self, now: datetime) -> datetime:
        """Start of the shift that contains `now` (or the most recent one)."""
        begin = datetime.combine(now.date(), self.start)
        return begin if begin <= now else begin - timedelta(days=1)

    def minutes_in(self, now: datetime) -> float | None:
        """Minutes since this shift started – None if `now` is outside the shift."""
        elapsed = (now - self.started(now)).total_seconds() / 60
        return elapsed if elapsed < self.length else None

    def day(self, now: datetime) -> date:
        """The date the current shift started (a night shift after midnight belongs to the evening before)."""
        return self.started(now).date()

    def covers(self, at: time) -> bool:
        return self.minutes_in(datetime.combine(date(2000, 1, 2), at)) is not None


def _m(t: time) -> int:
    return t.hour * 60 + t.minute


def of(start: str | None, end: str | None, brk: str | None = None) -> Shift | None:
    if not start or not end:
        return None
    return Shift(time.fromisoformat(start), time.fromisoformat(end), time.fromisoformat(brk) if brk else None)
