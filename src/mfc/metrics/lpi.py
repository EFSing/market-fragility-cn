from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from statistics import mean, median

from mfc.freshness import splice_series
from mfc.models import SeriesPoint, SourceStatus, TimeSeries
from mfc.sources.treasury import Auction, merge_auctions
from mfc.sources.yahoo import PriceBar

from ._inputs import SeriesMap, bars_by_day, before, dated, finite, indicator, priority, through, week_last, weekly_end
from .conditions import net_liquidity_weeks
from .stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, Indicator, causal_percentile


class LpiBand(StrEnum):
    LOW = "low"
    NEUTRAL = "neutral"
    ELEVATED = "elevated"
    EXTREME = "extreme"

    @property
    def label_zh(self):
        return dict(zip(LpiBand, ("低", "中性", "升高", "极端")))[self]


def lpi_band(value: float) -> LpiBand:
    return LpiBand.EXTREME if value >= 80 else LpiBand.ELEVATED if value >= 60 else (
        LpiBand.NEUTRAL if value >= 40 else LpiBand.LOW
    )


@dataclass(frozen=True, slots=True)
class LpiResult:
    headline: Indicator
    band: LpiBand | None
    common_as_of_week: date | None
    factor_percentiles: dict[str, dict[date, float]]
    history: tuple[SeriesPoint, ...]

    @property
    def stale(self):
        return self.headline.stale


def duration_supply_weeks(
    auctions: tuple[Auction, ...], *, as_of: date, coverage_start: date | None = None,
    coverage_end: date | None = None,
) -> dict[date, SeriesPoint]:
    """按结算周计发行额，只在拍卖资料确认覆盖的连续周内计零。"""
    actual = merge_auctions(tuple(row for row in auctions
                                 if row.auction_date <= as_of and row.observation_date <= as_of))
    if not actual:
        return {}
    first = coverage_start or min(row.auction_date for row in actual)
    last = min(as_of, coverage_end or max(row.auction_date for row in actual))
    first_week = weekly_end(first + timedelta(days=6))
    weekly = {}
    for row in actual:
        if row.is_duration_coupon and row.issue_date <= last:
            weekly.setdefault(weekly_end(row.issue_date), []).append(row)
    points = {}
    week = first_week + timedelta(weeks=12)
    ordered = sorted(actual, key=lambda row: row.auction_date)
    # 周边界须完成，且每个已知发行的金额和观测均须可验证。
    while week <= last:
        releases = [row for i in range(13) for row in weekly.get(week - timedelta(weeks=i), ())
                    if row.auction_date <= week]
        values = [row.offering_usd if row.offering_usd is not None else row.accepted_usd for row in releases]
        available = [row for row in ordered if row.auction_date <= week and row.observation_date <= week]
        if available and all(row.observation_date <= week for row in releases) and all(value is not None for value in values):
            points[week] = SeriesPoint(week, sum(values) / 1e9,
                                       max(row.fetched_at for row in releases or available[-1:]))
        week += timedelta(weeks=1)
    return points


def compute_lpi(
    series: SeriesMap, auctions: tuple[Auction, ...], vix: tuple[PriceBar, ...], *, as_of: date,
    h41: SeriesMap | None = None, nyfed_sofr: TimeSeries | None = None,
    nyfed_on_rrp: TimeSeries | None = None, auction_coverage_start: date | None = None,
    auction_coverage_end: date | None = None, min_obs: int = 52,
) -> LpiResult:
    sofr = through(priority(series.get("SOFR"), before(series.get("DFF"), date(2018, 4, 3))), as_of)
    if nyfed_sofr:
        sofr = splice_series(sofr, nyfed_sofr) if sofr else nyfed_sofr
    liquidity = net_liquidity_weeks(series, as_of=as_of, h41=h41, nyfed_on_rrp=nyfed_on_rrp)
    factors = {
        "short_rate": week_last(dated(sofr, as_of), as_of),
        "duration_supply": duration_supply_weeks(auctions, as_of=as_of,
                                                 coverage_start=auction_coverage_start,
                                                 coverage_end=auction_coverage_end),
        "inverse_liquidity": {row.observation_date: SeriesPoint(row.observation_date, row.value, row.fetched_at)
                              for row in liquidity},
        "vix": week_last(bars_by_day(vix, as_of), as_of),
    }
    ranks = {}
    for id, points in factors.items():
        scores = causal_percentile([point.value for point in points.values()], min_obs=min_obs)
        ranks[id] = {week: (100 - float(rank) if id == "inverse_liquidity" else float(rank))
                     for week, rank in zip(points, scores) if finite(rank) is not None}
    available = [id for id in ranks if ranks[id]]
    common = min(max(ranks[id]) for id in available) if available else None
    history = []
    if common:
        for week in sorted({day for values in ranks.values() for day in values if day <= common}):
            used = [id for id in ranks if week in ranks[id]]
            if len(used) >= 2:
                history.append(SeriesPoint(week, mean(ranks[id][week] for id in used),
                                           max(factors[id][week].fetched_at for id in used)))
    last = history[-1] if history else None
    band = lpi_band(last.value) if last and last.observation_date == common else None
    state = {LpiBand.LOW: NORMAL, LpiBand.NEUTRAL: NORMAL, LpiBand.ELEVATED: ELEVATED,
             LpiBand.EXTREME: STRESS}.get(band, UNAVAILABLE)
    headline = indicator("LPI", as_of, last, state=state, names=("流动性压力指数", "Liquidity Pressure Index"),
                         age=12, unit="分",
                         reason=f"{band.label_zh}，共同观测周因子的扩展分位均值" if band else "共同观测周因子不足",
                         details={"eligible_factors": tuple(available),
                                  "common_as_of_week": common,
                                  "factor_observation_dates": {id: {week: point.observation_date
                                                                      for week, point in points.items()}
                                                               for id, points in factors.items()}})
    if common is not None and (as_of - common).days > 12:
        headline = replace(headline, state=UNAVAILABLE, source_status=SourceStatus.STALE,
                           reason="共同观测周已超过 12 天")
    return LpiResult(headline, band if headline.available else None, common, ranks, tuple(history))


@dataclass(frozen=True, slots=True)
class TailReturnCell:
    band: LpiBand
    horizon_weeks: int
    sample_count: int
    median_return_percent: float | None
    drawdown_over_5_percent_frequency: float | None
    drawdown_over_10_percent_frequency: float | None


def conditional_tail_returns(
    sp500: tuple[PriceBar, ...], lpi: tuple[SeriesPoint, ...], *, as_of: date,
    horizons: tuple[int, ...] = (4, 8, 13, 26),
) -> tuple[TailReturnCell, ...]:
    """信号后的首个周收盘为起点，仅纳入完整的未来周收益窗口。"""
    weekly = week_last(bars_by_day(sp500, as_of), as_of, weekday=4)
    samples = {(band, horizon): [] for band in LpiBand for horizon in horizons}
    for score in lpi:
        start = weekly_end(score.observation_date, 4)
        anchor = weekly.get(start)
        if anchor is None or anchor.observation_date < score.observation_date:
            continue
        band = lpi_band(score.value)
        for horizon in horizons:
            path = [weekly.get(start + timedelta(weeks=i)) for i in range(horizon + 1)]
            if not all(path):
                continue
            peak, max_loss = anchor.value, 0.0
            for observed in path:
                peak = max(peak, observed.value)
                max_loss = max(max_loss, 1 - observed.value / peak)
            samples[band, horizon].append((100 * (path[-1].value / anchor.value - 1), max_loss))
    return tuple(
        TailReturnCell(band, horizon, len(rows), median(return_ for return_, _ in rows) if rows else None,
                       sum(loss > .05 + 1e-12 for _, loss in rows) / len(rows) if rows else None,
                       sum(loss > .10 + 1e-12 for _, loss in rows) / len(rows) if rows else None)
        for (band, horizon), rows in samples.items()
    )
