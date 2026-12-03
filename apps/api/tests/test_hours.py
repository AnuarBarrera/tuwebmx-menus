from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.hours import Interval, is_open


def test_manual_close_rejects_open_interval():
    intervals = [Interval(0, time(9, 0), time(17, 0))]
    now = datetime(2026, 12, 7, 16, 0, tzinfo=ZoneInfo("America/Mexico_City"))
    assert is_open(intervals, manually_closed=True, timezone="America/Mexico_City", now=now) is False


def test_inside_same_day_interval():
    intervals = [Interval(0, time(9, 0), time(17, 0))]
    now = datetime(2026, 12, 7, 12, 0, tzinfo=ZoneInfo("America/Mexico_City"))
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=now) is True


def test_closing_time_is_exclusive():
    intervals = [Interval(0, time(9, 0), time(17, 0))]
    now = datetime(2026, 12, 7, 17, 0, tzinfo=ZoneInfo("America/Mexico_City"))
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=now) is False


def test_overnight_interval_stays_open_after_midnight():
    intervals = [Interval(0, time(22, 0), time(2, 0))]
    late = datetime(2026, 12, 7, 23, 30, tzinfo=ZoneInfo("America/Mexico_City"))
    early = datetime(2026, 12, 8, 1, 15, tzinfo=ZoneInfo("America/Mexico_City"))
    after = datetime(2026, 12, 8, 2, 0, tzinfo=ZoneInfo("America/Mexico_City"))
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=late) is True
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=early) is True
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=after) is False


def test_uses_business_timezone():
    intervals = [Interval(0, time(9, 0), time(12, 0))]
    now = datetime(2026, 12, 7, 16, 30, tzinfo=ZoneInfo("UTC"))
    assert is_open(intervals, manually_closed=False, timezone="America/Mexico_City", now=now) is True
