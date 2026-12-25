from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from math import isfinite
from typing import Iterable, Literal, TYPE_CHECKING

import pandas as pd
from pandas.tseries.holiday import AbstractHolidayCalendar, GoodFriday, USFederalHolidayCalendar

from .models import TimeSeries

if TYPE_CHECKING:
    from .sources.yahoo import PriceBar

FreshnessTier = Literal["normal", "pending", "warn"]
FreshnessCadence = Literal["same_day", "t_plus_1"]
_ONE_DAY = timedelta(days=1)
_TAX_MONTHS = (4, 6, 9, 12)
# 仅对官方预先排期生效的政策利率源放宽合理前瞻窗口（天），防止普通序列误放行未来脏数据。
SCHEDULED_POLICY_RATE_SOURCES: dict[str, int] = {
    "fed:iorb": 7,
    "fred:IORB": 7,
}


def scheduled_future_window(source: str) -> int:
    """返回允许提前公布未来生效日的政策利率源前瞻窗口（天）。"""
    return SCHEDULED_POLICY_RATE_SOURCES.get(source, 0)


class _USMarketHolidayCalendar(AbstractHolidayCalendar):
    """美国联邦假日叠加耶稣受难日，用于交易日/官方发布日差计算。"""
    rules = [*USFederalHolidayCalendar.rules, GoodFriday]


@dataclass(frozen=True, slots=True)
class FreshnessAssessment:
    lag_calendar_days: int | None = None
    lag_business_days: int | None = None
    lagging_market_close: bool = False
    freshness_tier: FreshnessTier = "normal"
    freshness_cadence: FreshnessCadence | None = None
    lag_calendar_noise_skipped: bool = False


@lru_cache(maxsize=32)
def _us_market_holidays(start_year: int, end_year: int) -> frozenset[date]:
    cal = _USMarketHolidayCalendar()
    stamps = cal.holidays(start=pd.Timestamp(date(start_year - 1, 12, 20)),
                          end=pd.Timestamp(date(end_year + 1, 1, 10)))
    return frozenset(stamp.date() for stamp in stamps)


@lru_cache(maxsize=32)
def _us_federal_holidays(start_year: int, end_year: int) -> frozenset[date]:
    stamps = USFederalHolidayCalendar().holidays(start=pd.Timestamp(date(start_year - 1, 12, 20)),
                                                 end=pd.Timestamp(date(end_year + 1, 1, 10)))
    return frozenset(stamp.date() for stamp in stamps)


def _shift_business_day(target: date, holidays: frozenset[date], direction: int = 1) -> date:
    while target.weekday() >= 5 or target in holidays:
        target += direction * _ONE_DAY
    return target


def _scheduled_calendar_noise(days: Iterable[date]) -> frozenset[date]:
    targets = set(days)
    if not targets:
        return frozenset()
    start, end = min(targets), max(targets)
    holidays = _us_federal_holidays(start.year, end.year)
    marked = set()
    for year in range(start.year, end.year + 1):
        for month in range(1, 13):
            month_end = _shift_business_day(date(year, month, monthrange(year, month)[1]), holidays, -1)
            if month_end in targets:
                marked.add(month_end)
            if month in _TAX_MONTHS:
                tax = _shift_business_day(date(year, month, 15), holidays, 1)
                if tax in targets:
                    marked.add(tax)
    return frozenset(marked)


def us_trading_days_between(observed: date, close: date) -> tuple[date, ...]:
    """返回 (observed, close] 区间内的美国交易/官方工作日列表。"""
    if observed >= close:
        return ()
    holidays = _us_market_holidays(observed.year, close.year)
    days = []
    cursor = observed + _ONE_DAY
    while cursor <= close:
        if cursor.weekday() < 5 and cursor not in holidays:
            days.append(cursor)
        cursor += _ONE_DAY
    return tuple(days)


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


def assess_market_lag(
    observed: date | None,
    close: date | None,
    *,
    cadence: FreshnessCadence | None,
    exclude_calendar_noise: bool = False,
    calendar_noise: Iterable[date] = (),
) -> FreshnessAssessment:
    """按三级鲜度语义评估观测日相对美股基准收盘日的滞后状态。"""
    if cadence is None or observed is None or close is None:
        return FreshnessAssessment(freshness_cadence=cadence)
    cal_days = market_lag_days(observed, close)
    if not cal_days:
        return FreshnessAssessment(
            lag_calendar_days=0, lag_business_days=0, lagging_market_close=False,
            freshness_tier="normal", freshness_cadence=cadence, lag_calendar_noise_skipped=False,
        )
    gap_days = us_trading_days_between(observed, close)
    biz_days = len(gap_days)
    if cadence == "same_day":
        return FreshnessAssessment(
            lag_calendar_days=cal_days, lag_business_days=biz_days, lagging_market_close=True,
            freshness_tier="warn", freshness_cadence="same_day", lag_calendar_noise_skipped=False,
        )
    noise_skipped = False
    effective_biz_days = biz_days
    if exclude_calendar_noise:
        noise_set = set(calendar_noise) | set(_scheduled_calendar_noise(gap_days))
        skipped = [day for day in gap_days if day in noise_set]
        if skipped:
            noise_skipped = True
            effective_biz_days = biz_days - len(skipped)
    tier: FreshnessTier = "pending" if effective_biz_days <= 1 else "warn"
    return FreshnessAssessment(
        lag_calendar_days=cal_days, lag_business_days=effective_biz_days, lagging_market_close=True,
        freshness_tier=tier, freshness_cadence="t_plus_1", lag_calendar_noise_skipped=noise_skipped,
    )


def observation_age(observation_date: date, as_of: date) -> int:
    return (as_of - observation_date).days


def is_fresh(observation_date: date, as_of: date, max_age_days: int, *, max_future_days: int = 0) -> bool:
    return -max_future_days <= observation_age(observation_date, as_of) <= max_age_days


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
