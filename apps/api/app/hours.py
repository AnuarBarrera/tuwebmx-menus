from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Interval:
    weekday: int
    opens: time
    closes: time


def is_open(
    intervals: list[Interval],
    *,
    manually_closed: bool,
    timezone: str,
    now: datetime,
) -> bool:
    if manually_closed:
        return False
    local = now.astimezone(ZoneInfo(timezone))
    weekday = local.weekday()
    previous = (weekday - 1) % 7
    current = local.timetz().replace(tzinfo=None)
    for interval in intervals:
        if interval.opens < interval.closes:
            if interval.weekday == weekday and interval.opens <= current < interval.closes:
                return True
            continue
        if interval.weekday == weekday and current >= interval.opens:
            return True
        if interval.weekday == previous and current < interval.closes:
            return True
    return False
