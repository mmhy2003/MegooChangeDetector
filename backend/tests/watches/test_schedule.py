from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.watches.schedule import Schedule, next_check

PARIS = ZoneInfo("Europe/Paris")
WEEKDAYS = [0, 1, 2, 3, 4]


def paris(text):
    return datetime.fromisoformat(text).replace(tzinfo=PARIS)


@pytest.mark.parametrize(
    ("now", "every", "hours", "days", "expected"),
    [
        ("2026-06-01 10:00", 60, None, [], "2026-06-01 11:00"),
        ("2026-06-01 17:00", 60, ("08:00", "18:00"), [], "2026-06-01 18:00"),
        ("2026-06-01 17:30", 60, ("08:00", "18:00"), [], "2026-06-02 08:00"),
        ("2026-06-01 05:00", 60, ("08:00", "18:00"), [], "2026-06-01 08:00"),
        ("2026-06-01 23:30", 60, ("22:00", "06:00"), [], "2026-06-02 00:30"),  # past midnight
        ("2026-06-05 23:30", 60, ("22:00", "06:00"), [4], "2026-06-06 00:30"),  # Friday's period goes on
        ("2026-06-06 05:30", 60, ("22:00", "06:00"), [4], "2026-06-12 22:00"),  # and then waits a week
        ("2026-06-05 17:30", 60, ("08:00", "18:00"), WEEKDAYS, "2026-06-08 08:00"),
        ("2026-06-05 23:30", 60, None, WEEKDAYS, "2026-06-08 00:00"),  # days without hours
        ("2026-06-01 10:00", 60, ("08:00", "08:00"), [], "2026-06-01 11:00"),  # a full day
        ("2026-06-01 10:00", 60 * 24 * 7, ("08:00", "18:00"), [], "2026-06-08 10:00"),
        ("2026-03-28 17:30", 60, ("08:00", "18:00"), [], "2026-03-29 08:00"),  # clocks go forward
        ("2026-10-24 17:30", 60, ("08:00", "18:00"), [], "2026-10-25 08:00"),  # clocks go back
        (
            "2026-03-28 23:00",
            60,
            ("02:30", "04:00"),
            [],
            "2026-03-29 03:30",
        ),  # there is no 02:30 then
    ],
)
def test_next_check(now, every, hours, days, expected):
    start, end = (time.fromisoformat(h) for h in hours) if hours else (None, None)
    schedule = Schedule(every, start, end, days)
    result = next_check(paris(now).astimezone(UTC), schedule, "Europe/Paris")
    assert result.astimezone(PARIS).strftime("%Y-%m-%d %H:%M") == expected
