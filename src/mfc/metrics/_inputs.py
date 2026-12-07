from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from math import isfinite

from mfc.freshness import is_fresh, merge_priority_series
from mfc.models import SeriesPoint, SourceStatus, TimeSeries
from mfc.sources.fred_catalog import CATALOG
from mfc.sources.yahoo import PriceBar

from .stats import CONTEXT, UNAVAILABLE, Indicator, IndicatorState

SeriesMap = Mapping[str, TimeSeries]


def dated(series: TimeSeries | None, as_of: date) -> dict[date, SeriesPoint]:
    return {point.observation_date: point for point in series.points
            if point.observation_date <= as_of} if series else {}


def priority(preferred: TimeSeries | None, fallback: TimeSeries | None) -> TimeSeries | None:
    return merge_priority_series(preferred, fallback) if preferred and fallback else preferred or fallback


def before(series: TimeSeries | None, cutoff: date) -> TimeSeries | None:
    return replace(series, points=tuple(point for point in series.points
                                        if point.observation_date < cutoff)) if series else None


def through(series: TimeSeries | None, as_of: date) -> TimeSeries | None:
    return replace(series, points=tuple(dated(series, as_of).values())) if series else None


def spread(left: TimeSeries | None, right: TimeSeries | None, as_of: date, *, factor=100) -> dict[date, SeriesPoint]:
    one, two = dated(left, as_of), dated(right, as_of)
    return {
        day: SeriesPoint(day, round((one[day].value - two[day].value) * factor, 10),
                         max(one[day].fetched_at, two[day].fetched_at))
        for day in sorted(one.keys() & two.keys())
    }


def billion_usd(value: float, unit: str) -> float:
    unit = unit.strip().casefold()
    if unit in {"十亿美元", "$b", "usd bn", "usd billions", "billions of u.s. dollars",
                "billions of us dollars", "billions of dollars"}:
        return value
    if unit in {"百万美元", "$m", "usd mn", "usd millions", "millions of u.s. dollars", "millions of us dollars"}:
        return value / 1_000
    if unit in {"万亿美元", "$t", "usd tn", "trillions of dollars"}:
        return value * 1_000
    raise ValueError(f"未识别美元金额单位 {unit!r}")


def dollars(series: TimeSeries | None) -> TimeSeries | None:
    if series is None:
        return None
    try:
        factor = billion_usd(1, series.unit)
        return replace(series, unit="十亿美元", points=tuple(
            replace(point, value=point.value * factor) for point in series.points
        ))
    except ValueError:
        return None


def finite(value: float | None) -> float | None:
    return float(value) if value is not None and isfinite(value) else None


def indicator(
    id: str, as_of: date, point: SeriesPoint | None, *, state: IndicatorState = CONTEXT,
    reason: str = "参考读数", names: tuple[str, str] | None = None, unit: str = "",
    age: int | None = None, percentile: float | None = None, zscore: float | None = None, details=None,
) -> Indicator:
    spec = CATALOG.get(id)
    zh, en = names or ((spec.name_zh, spec.name_en) if spec else (id, id))
    age = age if age is not None else (spec.max_age_days if spec else 5)
    status = SourceStatus.LIVE
    if point is None:
        status, state = SourceStatus.UNAVAILABLE, UNAVAILABLE
        reason = reason if reason != "参考读数" else "缺少可用观测"
    elif not is_fresh(point.observation_date, as_of, age):
        status, state, reason = SourceStatus.STALE, UNAVAILABLE, f"最近观测超出 {age} 天鲜度门禁"
    return Indicator(id, zh, en, state, point.value if point else None,
                     point.observation_date if point else None, reason, unit or (spec.display_unit if spec else ""),
                     status, point.fetched_at if point else None, finite(percentile), finite(zscore),
                     details if details is not None else {})


def most_recent(points: Mapping[date, SeriesPoint]) -> SeriesPoint | None:
    return points[max(points)] if points else None


def bars_by_day(bars: Iterable[PriceBar], as_of: date, *, adjusted: bool = False) -> dict[date, SeriesPoint]:
    points = {}
    for bar in sorted(bars, key=lambda item: item.observation_date):
        value = bar.adjusted_close if adjusted else bar.close
        if bar.observation_date <= as_of and finite(value) is not None and value > 0:
            points[bar.observation_date] = SeriesPoint(bar.observation_date, value, bar.fetched_at)
    return points


def weekly_end(day: date, weekday: int = 2) -> date:
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def week_last(points: Mapping[date, SeriesPoint], as_of: date, weekday: int = 2) -> dict[date, SeriesPoint]:
    weekly = {}
    for day, point in sorted(points.items()):
        end = weekly_end(day, weekday)
        if end <= as_of:
            weekly[end] = point
    return weekly


def weekly_delta(points: Mapping[date, SeriesPoint], end: date, weeks: int, *, tolerance: int = 2):
    """寻找最接近目标日期的实际观测，固定选择更早的并列日期。"""
    target = end - timedelta(weeks=weeks)
    dates = [day for day in points if day < end and abs((day - target).days) <= tolerance]
    if not dates:
        return None
    reference = min(dates, key=lambda day: (abs((day - target).days), day))
    return round(points[end].value - points[reference].value, 10)
