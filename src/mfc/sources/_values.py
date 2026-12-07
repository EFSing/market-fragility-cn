from datetime import date, datetime
from math import isfinite

from mfc.models import SeriesPoint, TimeSeries


def number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value).replace(",", ""))
    except ValueError:
        return None
    return parsed if isfinite(parsed) else None


def iso_date(value: str) -> date:
    return datetime.fromisoformat(value).date()


def make_series(
    id: str, values: dict[date, float], fetched_at: datetime, *, unit: str,
    frequency: str, source: str, max_age_days: int,
) -> TimeSeries:
    points = tuple(SeriesPoint(day, value, fetched_at) for day, value in sorted(values.items()))
    return TimeSeries(id, points, unit, frequency, source, max_age_days)
