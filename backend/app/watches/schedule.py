from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo


class Schedule(NamedTuple):
    every_minutes: int
    active_from: time | None = None
    active_to: time | None = None
    active_days: Sequence[int] = ()  # 0 is Monday. Empty means every day


def next_check(now: datetime, schedule: Schedule, timezone: str) -> datetime:
    """When to check again: after the interval, or else when the next active period starts."""
    zone = ZoneInfo(timezone)
    due = now + timedelta(minutes=schedule.every_minutes)
    # From here on it's about what the clock on the wall says, so that 08:00 stays 08:00
    # when the clocks change.
    local = due.astimezone(zone).replace(tzinfo=None)
    today = local.date()

    # A period that started yesterday can go on past midnight.
    for day in (today - timedelta(days=1), today):
        if _is_active(day, schedule):
            start, end = _period(day, schedule)
            if start <= local <= end:
                return due

    for days in range(8):
        day = today + timedelta(days=days)
        start, _ = _period(day, schedule)
        if _is_active(day, schedule) and start > local:
            return _moment(start, zone).astimezone(now.tzinfo)
    raise AssertionError("every schedule has an active day within a week")


def _moment(local: datetime, zone: ZoneInfo) -> datetime:
    """When the clock on the wall shows this. If it never does, because the clocks go forward, right after."""
    moment = local.replace(tzinfo=zone).astimezone(UTC)
    if moment.astimezone(zone).replace(tzinfo=None) == local:
        return moment
    moment = local.replace(tzinfo=zone, fold=1).astimezone(UTC)  # before the clocks change
    before = moment.astimezone(zone).utcoffset()
    while moment.astimezone(zone).utcoffset() == before:
        moment += timedelta(minutes=1)
    return moment


def _is_active(day: date, schedule: Schedule) -> bool:
    return not schedule.active_days or day.weekday() in schedule.active_days


def _period(day: date, schedule: Schedule) -> tuple[datetime, datetime]:
    """The active period that starts on this day."""
    tomorrow = day + timedelta(days=1)
    if schedule.active_from is None or schedule.active_to is None:
        return datetime.combine(day, time.min), datetime.combine(day, time.max)
    past_midnight = schedule.active_to <= schedule.active_from
    return (
        datetime.combine(day, schedule.active_from),
        datetime.combine(tomorrow if past_midnight else day, schedule.active_to),
    )
