from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from statistics import median

from mfc.freshness import is_fresh, splice_series
from mfc.models import SeriesPoint, TimeSeries
from mfc.sources.treasury import Auction, coupon_settlements, merge_auctions

from ._inputs import SeriesMap, dated, dollars, finite, indicator, most_recent, priority, spread, through, weekly_delta
from .calendar import calendar_noise_dates
from .stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, Indicator, causal_percentile


class LegStatus(StrEnum):
    NORMAL = "normal"
    APPROACHING = "approaching"
    ACTIVE = "active"
    ELEVATED = "elevated"
    INCOMPLETE = "incomplete"
    UNAVAILABLE = "unavailable"

    @property
    def label_zh(self):
        return dict(zip(LegStatus, ("正常", "接近", "激活", "升高", "不完整", "不可用")))[self]


@dataclass(frozen=True, slots=True)
class FundingLeg:
    metric: Indicator
    status: LegStatus
    mixed_cadence: bool = False

    @property
    def active(self) -> bool:
        return self.status in {LegStatus.ACTIVE, LegStatus.ELEVATED} and self.metric.available


@dataclass(frozen=True, slots=True)
class FundingPressure:
    headline: Indicator
    price: FundingLeg
    reserves: FundingLeg
    tga: FundingLeg
    active_count: int
    incomplete_data: bool
    reserves_gdp: Indicator
    nyfed_repo: Indicator
    calendar_noise: dict[date, tuple[str, ...]]


def funding_price(series: SeriesMap, *, as_of: date, auctions: tuple[Auction, ...] = ()):
    points = spread(series.get("SOFR"), series.get("IORB"), as_of)
    # 衡量各历史日时仅剔除当时已经公告的结算。
    announced = tuple(row for row in merge_auctions(auctions)
                      if row.announced_date is not None and row.announced_date <= min(as_of, row.issue_date))
    settlements = coupon_settlements(announced, min(points), as_of) if points else {}
    noise = calendar_noise_dates(points, settlements)
    clean = [point for day, point in points.items() if day not in noise]
    latest = clean[-1] if clean else None
    filtered = median(point.value for point in clean[-5:]) if len(clean) >= 5 else None
    last3 = [point.value for point in clean[-3:]]
    reference = (ELEVATED if min(last3) >= 5 else WATCH if min(last3) >= 2 else NORMAL) if len(last3) == 3 else UNAVAILABLE
    status, state = LegStatus.INCOMPLETE, UNAVAILABLE
    if filtered is not None:
        level_on, run_on = filtered >= 3, min(last3) >= 3
        status = (LegStatus.ELEVATED if filtered >= 5 else LegStatus.ACTIVE if level_on and run_on
                  else LegStatus.APPROACHING if level_on or run_on else LegStatus.NORMAL)
        state = ELEVATED if status == LegStatus.ELEVATED else NORMAL if status == LegStatus.NORMAL else WATCH
    ages = [series[id].max_age_days for id in ("SOFR", "IORB") if id in series]
    point = SeriesPoint(latest.observation_date, filtered, latest.fetched_at) if filtered is not None else latest
    metric = indicator("funding_price", as_of, point, unit="bp", age=min(ages, default=5),
                       names=("融资价格腿", "Funding price leg"), state=state,
                       reason=(f"{status.label_zh}，剔除日历日的五次中位数与连续三次利差"),
                       details={"last_three_bp": tuple(last3), "raw_bp": latest.value if latest else None,
                                "median_5_bp": filtered, "reference_band": reference,
                                "raw_history": tuple(points.values())})
    if point is None or metric.stale:
        status = LegStatus.UNAVAILABLE
    return FundingLeg(metric, status), noise


def _balance_leg(source, as_of, *, is_tga, mixed=False):
    id = "tga_pressure" if is_tga else "reserves_pressure"
    names = ("TGA 腿", "Treasury General Account leg") if is_tga else ("银行准备金腿", "Bank reserves leg")
    points = dated(source, as_of)
    latest = most_recent(points)
    level, delta1, delta4 = None, None, None
    status, state = LegStatus.UNAVAILABLE, UNAVAILABLE
    if latest:
        level = latest.value / 1000
        delta1 = weekly_delta(points, latest.observation_date, 1)
        delta4 = weekly_delta(points, latest.observation_date, 4)
        status = LegStatus.INCOMPLETE
        if delta4 is not None:
            level_on, delta_on, severe = ((level >= .90, delta4 >= 50, level >= 1 or delta4 >= 100) if is_tga
                                          else (level <= 2.90, delta4 <= -50, level <= 2.85 or delta4 <= -100))
            status = (LegStatus.ELEVATED if severe else LegStatus.ACTIVE) if level_on and delta_on else (
                LegStatus.APPROACHING if level_on or delta_on else LegStatus.NORMAL
            )
            state = {LegStatus.ELEVATED: ELEVATED, LegStatus.ACTIVE: WATCH,
                     LegStatus.APPROACHING: WATCH, LegStatus.NORMAL: NORMAL}[status]
    point = SeriesPoint(latest.observation_date, level, latest.fetched_at) if latest else None
    metric = indicator(
        id, as_of, point, names=names, unit="万亿美元", age=7 if mixed else 12, state=state,
        reason="缺少约四周前可核实的观测" if status == LegStatus.INCOMPLETE else status.label_zh,
        details={"change_1w_bn": delta1, "change_4w_bn": delta4,
                 "weekly_pace_bn": delta4 / 4 if delta4 is not None else None, "mixed_cadence": mixed},
    )
    return FundingLeg(metric, LegStatus.UNAVAILABLE if metric.stale else status, mixed)


def reserves_to_gdp(reserves: TimeSeries | None, gdp: TimeSeries | None, *, as_of: date,
                    release_lag_days: int = 45) -> Indicator:
    """季度 GDP 以季度结束后固定公布滞后进入历史计算，金额统一为十亿美元。"""
    balances, output = dated(dollars(reserves), as_of), {}
    gdp_values = []
    for day, point in dated(dollars(gdp), as_of).items():
        year, month = (day.year + 1, 1) if day.month >= 10 else (day.year, day.month + 3)
        gdp_values.append((date(year, month, 1) + timedelta(days=release_lag_days - 1), point))
    index = -1
    for day, point in balances.items():
        while index + 1 < len(gdp_values) and gdp_values[index + 1][0] <= day:
            index += 1
        if index < 0:
            continue
        release, denominator = gdp_values[index]
        if denominator.value > 0 and (day - release).days <= 180:
            output[day] = SeriesPoint(day, point.value / denominator.value * 100,
                                      max(point.fetched_at, denominator.fetched_at))
    latest = most_recent(output)
    days = tuple(output)
    ranks = causal_percentile([point.value for point in output.values()], window=156, min_obs=52)
    rank = finite(ranks[-1]) if len(ranks) else None
    state = UNAVAILABLE
    prior_rank = finite(ranks[-2]) if len(ranks) >= 2 else None
    if rank is not None and prior_rank is not None and 5 <= (days[-1] - days[-2]).days <= 9:
        largest = max(prior_rank, rank)
        state = ELEVATED if largest < 10 else WATCH if largest < 20 else NORMAL
    return indicator("reserves_gdp", as_of, latest, names=("银行准备金占 GDP 比重", "Reserves to GDP"),
                     unit="%", age=12, state=state, percentile=rank,
                     reason="连续两周历史分位与第 20 和第 10 分位门槛",
                     details={"history": tuple(output.values()),
                              "rank_history": tuple((day, finite(value)) for day, value in zip(days, ranks))})


def repo_acceptance(series: TimeSeries | None, *, as_of: date) -> Indicator:
    points = dated(dollars(series), as_of)
    latest = most_recent(points)
    recent = [point.value for day, point in points.items() if 0 <= (as_of - day).days < 7]
    percentile = finite(causal_percentile([point.value for point in points.values()],
                                          window=756, min_obs=20)[-1]) if points else None
    sustained = sum(value > 0 for value in recent)
    active = sustained >= 2 or (latest is not None and latest.value > 0 and percentile is not None and percentile >= 95)
    return indicator("NYFED_REPO", as_of, latest, names=("纽约联储回购接纳量", "NY Fed repo acceptance"),
                     unit="十亿美元", state=WATCH if active else NORMAL, percentile=percentile,
                     reason="近七个日历日非零持续性或单日历史高分位",
                     details={"seven_day_bn": sum(recent) if recent else None, "nonzero_days": sustained})


def compute_funding_pressure(
    series: SeriesMap, *, as_of: date, h41: SeriesMap | None = None, auctions: tuple[Auction, ...] = (),
    dts: TimeSeries | None = None, nyfed_repo: TimeSeries | None = None,
) -> FundingPressure:
    h41 = h41 or {}
    price_leg, noise = funding_price(series, as_of=as_of, auctions=auctions)
    reserves = priority(dollars(h41.get("WRESBAL")), dollars(series.get("WRESBAL")))
    weekly_tga = through(priority(dollars(h41.get("WTREGEN")), dollars(series.get("WTREGEN"))), as_of)
    dts = dollars(dts or series.get("TGA_DTS"))
    weekly_latest = most_recent(dated(weekly_tga, as_of))
    dts_latest = most_recent(dated(dts, as_of))
    mixed = bool(dts_latest and (weekly_latest is None or not is_fresh(weekly_latest.observation_date, as_of, 12))
                 and (weekly_latest is None or dts_latest.observation_date > weekly_latest.observation_date))
    total_tga = splice_series(weekly_tga, dts) if mixed and weekly_tga else dts if mixed else weekly_tga
    b = _balance_leg(reserves, as_of, is_tga=False)
    c = _balance_leg(total_tga, as_of, is_tga=True, mixed=mixed)
    legs = (price_leg, b, c)
    count = sum(leg.active for leg in legs)
    usable = [leg.metric for leg in legs if leg.metric.available]
    headline = indicator(
        "funding_resonance", as_of,
        SeriesPoint(min(row.observation_date for row in usable), count,
                    max(row.fetched_at for row in usable)) if usable else None,
        names=("美元融资压力三腿共振", "Dollar funding pressure confluence"), unit="腿", age=12,
        state=(NORMAL, WATCH, ELEVATED, STRESS)[count],
        reason=("无共振", "观察", "预警，压力积聚", "结构性顶部脆弱确认")[count],
        details={"incomplete_data": len(usable) < 3, "evaluable_legs": len(usable)},
    )
    return FundingPressure(headline, price_leg, b, c, count, len(usable) < 3,
                           reserves_to_gdp(reserves, series.get("GDP"), as_of=as_of),
                           repo_acceptance(nyfed_repo or series.get("NYFED_REPO"), as_of=as_of), noise)
