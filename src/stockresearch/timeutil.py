"""Market calendars, DST-aware US/Eastern and US/Central clocks."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
CT = ZoneInfo("America/Chicago")
UTC = timezone.utc

# NYSE full-day closures (source: NYSE holiday calendars for 2026-2028).
NYSE_HOLIDAYS = {
    date(2026, 1, 1),
    date(2026, 1, 19),
    date(2026, 2, 16),
    date(2026, 4, 3),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 3),
    date(2026, 9, 7),
    date(2026, 11, 26),
    date(2026, 12, 25),
    date(2027, 1, 1),
    date(2027, 1, 18),
    date(2027, 2, 15),
    date(2027, 3, 26),
    date(2027, 5, 31),
    date(2027, 6, 18),
    date(2027, 7, 5),
    date(2027, 9, 6),
    date(2027, 11, 25),
    date(2027, 12, 24),
    date(2028, 1, 17),
    date(2028, 2, 21),
    date(2028, 4, 14),
    date(2028, 5, 29),
    date(2028, 6, 19),
    date(2028, 7, 4),
    date(2028, 9, 4),
    date(2028, 11, 23),
    date(2028, 12, 25),
}

# Early closes at 1:00 p.m. ET.
NYSE_EARLY_CLOSES = {
    date(2026, 11, 27),
    date(2026, 12, 24),
    date(2027, 11, 26),
    date(2028, 7, 3),
    date(2028, 11, 24),
}

HOT_SLOTS_ET = ((9, 30), (11, 30), (13, 30), (15, 30))


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_et() -> datetime:
    return datetime.now(ET)


def now_ct() -> datetime:
    return datetime.now(CT)


def to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def format_ct(dt: datetime | str | None) -> str:
    if dt is None:
        return "unknown"
    if isinstance(dt, str):
        parsed = parse_iso(dt)
        if parsed is None:
            return dt
        dt = parsed
    local = dt.astimezone(CT)
    return local.strftime("%b %-d, %Y %-I:%M %p CT")


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def is_nyse_holiday(d: date) -> bool:
    return d in NYSE_HOLIDAYS


def is_trading_day(d: date) -> bool:
    return not is_weekend(d) and not is_nyse_holiday(d)


def session_close_et(d: date) -> tuple[int, int]:
    if d in NYSE_EARLY_CLOSES:
        return (13, 0)
    return (16, 0)


def is_market_hours(dt: datetime | None = None) -> bool:
    current = (dt or now_et()).astimezone(ET)
    d = current.date()
    if not is_trading_day(d):
        return False
    open_minutes = 9 * 60 + 30
    close_h, close_m = session_close_et(d)
    close_minutes = close_h * 60 + close_m
    minutes = current.hour * 60 + current.minute
    return open_minutes <= minutes < close_minutes


def nearest_hot_slot(dt: datetime | None = None, window_minutes: int = 25) -> tuple[int, int] | None:
    """Return the scheduled hot-stock slot if `dt` is close to one."""
    current = (dt or now_et()).astimezone(ET)
    minutes = current.hour * 60 + current.minute
    for hour, minute in HOT_SLOTS_ET:
        slot = hour * 60 + minute
        if abs(minutes - slot) <= window_minutes:
            return (hour, minute)
    return None


def add_trading_days(start: date, n: int) -> date:
    if n < 0:
        raise ValueError("n must be >= 0")
    d = start
    left = n
    while left > 0:
        d += timedelta(days=1)
        if is_trading_day(d):
            left -= 1
    return d


def trading_days_between(start: date, end: date) -> int:
    """Number of trading days after `start` up to and including `end`."""
    if end <= start:
        return 0
    d = start
    count = 0
    while d < end:
        d += timedelta(days=1)
        if is_trading_day(d):
            count += 1
    return count


def previous_trading_day(d: date) -> date:
    cur = d
    while True:
        cur -= timedelta(days=1)
        if is_trading_day(cur):
            return cur


def last_completed_trading_day(dt: datetime | None = None) -> date:
    current = (dt or now_et()).astimezone(ET)
    d = current.date()
    close_h, close_m = session_close_et(d)
    after_close = (current.hour, current.minute) >= (close_h, close_m)
    if is_trading_day(d) and after_close:
        return d
    if is_trading_day(d) and (current.hour, current.minute) >= (9, 30):
        return d
    return previous_trading_day(d) if is_trading_day(d) else previous_trading_day(d + timedelta(days=1))
