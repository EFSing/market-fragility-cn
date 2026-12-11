from dataclasses import replace
from datetime import date
from math import isfinite
from typing import TYPE_CHECKING

from .models import TimeSeries

if TYPE_CHECKING:
    from .sources.yahoo import PriceBar


def market_close_benchmark(market: dict[str, tuple["PriceBar", ...]], as_of: date) -> tuple[date | None, str | None]:
    close, source = None, None
    for symbol in ("SPY", "^GSPC"):
        latest = max((bar.observation_date for bar in market.get(symbol, ())
                      if bar.observation_date <= as_of and isfinite(bar.close) and bar.close > 0), default=None)
        if latest is not None and (close is None or latest > close):
            close, source = latest, symbol
    return close, source


def market_lag_days(observed: date | None, close: date | None) -> int | None:
    return max(0, (close - observed).days) if close and observed else None


def observation_age(observation_date: date, as_of: date) -> int:
    return (as_of - observation_date).days


def is_fresh(observation_date: date, as_of: date, max_age_days: int) -> bool:
    return 0 <= observation_age(observation_date, as_of) <= max_age_days


def splice_series(primary: TimeSeries, fallback_tail: TimeSeries) -> TimeSeries:
    """以优先序列为准，只接续另一序列真实存在的尾部观测。"""
    if primary.unit != fallback_tail.unit:
        raise ValueError("尾部序列的展示单位必须一致")
    last = primary.observation_date
    tail = tuple(
        point for point in fallback_tail.points if last is None or point.observation_date > last
    )
    return replace(primary, points=primary.points + tail)


def merge_priority_series(preferred: TimeSeries, fallback: TimeSeries) -> TimeSeries:
    """合并真实观测日，重叠日保留优先源的数值和抓取时间。"""
    if preferred.unit != fallback.unit:
        raise ValueError("合并序列的单位必须一致")
    points = {point.observation_date: point for point in fallback.points}
    points.update((point.observation_date, point) for point in preferred.points)
    return replace(preferred, points=tuple(points[day] for day in sorted(points)))
