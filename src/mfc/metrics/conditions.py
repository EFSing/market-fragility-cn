from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from mfc.models import SeriesPoint, TimeSeries
from mfc.sources.fred_catalog import CATALOG

from ._inputs import (
    SeriesMap, dated, dollars, finite, indicator, most_recent, priority, spread, weekly_delta, weekly_end,
)
from .stats import (
    CONTEXT, ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, Indicator, IndicatorState, causal_percentile, realized_vol_bp,
    rolling_median, section_badge_state, trailing_change_zscore,
)

OAS_IDS = ("BAMLH0A0HYM2", "BAMLC0A0CM", "BAMLC0A4CBBB", "BAMLH0A1HYBB",
           "BAMLH0A2HYB", "BAMLH0A3HYC", "BAMLEMCBPIOAS")
EFFECTIVE_YIELDS = {"BAMLC0A0CMEY": "投资级（IG）", "BAMLH0A0HYM2EY": "高收益（HY）",
                    "BAMLH0A3HYCEY": "CCC 及以下"}
RATE_IDS = ("DGS2", "DGS5", "DGS10", "DGS30", "T10Y2Y", "T10Y3M", "DFII10", "T10YIE",
            "THREEFYTP10", "TASACBW027SBOG", "DTWEXBGS")
FUNDING_RATES = ("SOFR", "BGCR", "TGCRRATE", "OBFR", "EFFR")
FUNDING_VOLUMES = ("SOFRVOL", "BGCRVOL", "TGCRVOLUME", "OBFRVOL", "EFFRVOL")


@dataclass(frozen=True, slots=True)
class SectionResult:
    id: str
    name_zh: str
    name_en: str
    state: IndicatorState
    indicators: dict[str, Indicator]

    @property
    def observation_date(self) -> date | None:
        return max((row.observation_date for row in self.indicators.values() if row.available), default=None)


def _section(id, zh, en, items):
    return SectionResult(id, zh, en, section_badge_state(row.state for row in items.values()), items)


@dataclass(frozen=True, slots=True)
class FundingLocus:
    headline: Indicator
    locus: str | None
    spreads: dict[str, Indicator]
    volumes: dict[str, Indicator]
    secured_median: Indicator


def funding_locus(series: SeriesMap, *, as_of: date) -> FundingLocus:
    anchor = series.get("IORB")
    spreads = {}
    for id in FUNDING_RATES:
        points = spread(series.get(id), anchor, as_of)
        latest = most_recent(points)
        values = [point.value for point in points.values()]
        median5 = finite(rolling_median(values, 5)[-1]) if len(values) >= 5 else None
        change = round(values[-1] - values[-21], 10) if len(values) >= 21 else None
        state = CONTEXT
        reason = "相对 IORB 的同日利差"
        if id == "EFFR" and latest:
            state = (ELEVATED if latest.value >= 0 else WATCH
                     if latest.value >= -1 or change is not None and change >= 2 else NORMAL)
            reason = "EFFR 与 IORB 的距离及 20 观测变化"
        spec = series.get(id)
        meta = CATALOG[id]
        spreads[id] = indicator(id, as_of, latest, unit="bp", state=state, reason=reason,
                                names=(f"{meta.name_zh}减 IORB", f"{meta.name_en} minus IORB"),
                                age=spec.max_age_days if spec else None,
                                details={"median_5_bp": median5, "change_20_bp": change})
    secured = [spreads[id] for id in FUNDING_RATES[:3]
               if spreads[id].available and spreads[id].details["median_5_bp"] is not None]
    secured_value = median(row.details["median_5_bp"] for row in secured) if len(secured) >= 2 else None
    secured_point = (SeriesPoint(min(row.observation_date for row in secured), secured_value,
                                 max(row.fetched_at for row in secured)) if secured_value is not None else None)
    secured_metric = indicator(
        "secured_median", as_of, secured_point, names=("有担保融资利差中位数", "Secured funding median"),
        unit="bp", state=WATCH if secured_value is not None and secured_value >= 3 else NORMAL,
        reason="至少两项有担保融资利差的五观测中位数",
    )
    effr = spreads["EFFR"]
    locus, label, point, state = None, "担保或无担保侧观测不足", None, UNAVAILABLE
    if secured_metric.available and effr.available:
        change = effr.details["change_20_bp"]
        unsecured_on = effr.value >= 0 or (change is not None and change >= 2)
        locus, label = {
            (True, True): ("broad", "全局紧张"), (True, False): ("secured", "抵押挤压"),
            (False, True): ("unsecured", "无抵押异常"), (False, False): ("calm", "平静"),
        }[(secured_metric.state == WATCH, unsecured_on)]
        state = ELEVATED if locus == "broad" else NORMAL if locus == "calm" else WATCH
        point = SeriesPoint(min(secured_metric.observation_date, effr.observation_date),
                            float(locus != "calm"), max(secured_metric.fetched_at, effr.fetched_at))
    headline = indicator("funding_locus", as_of, point, names=("融资压力源头", "Funding locus"),
                         state=state, reason=label, details={"locus": locus})
    volumes = {id: indicator(id, as_of, most_recent(dated(series.get(id), as_of))) for id in FUNDING_VOLUMES}
    return FundingLocus(headline, locus, spreads, volumes, secured_metric)


def backstop_tools(series: SeriesMap, *, as_of: date) -> SectionResult:
    items = {}
    rules = {
        "RPONTSYD": (1, 756, 250),
        "SWPT": (5, 156, 52),
        "H41RESPPALGTRFNWW": (1, 156, 52),
        "WLCFLPCL": (None, 156, 52),
    }
    for id, (threshold, window, minimum) in rules.items():
        source = dollars(series.get(id))
        if id == "RPONTSYD":
            source = priority(dollars(series.get("NYFED_REPO")), source)
        points = dated(source, as_of)
        latest = most_recent(points)
        rank = finite(causal_percentile([point.value for point in points.values()],
                                        window=window, min_obs=minimum)[-1]) if points else None
        active = rank is not None and rank >= 95 and (threshold is None or latest.value >= threshold)
        target = threshold if threshold is not None else 0
        metrics = {}
        if latest:
            metrics["four_week_change_bn"] = weekly_delta(points, latest.observation_date, 4)
            if id == "RPONTSYD":
                metrics["seven_day_bn"] = sum(point.value for day, point in points.items()
                                              if 0 <= (as_of - day).days <= 6)
        state = WATCH if active else NORMAL if rank is not None or (
            threshold is not None and latest and latest.value < target
        ) else UNAVAILABLE
        items[id] = indicator(id, as_of, latest, state=state, percentile=rank,
                              reason="金额门槛及自身三年分位" if threshold else "贴现窗口自身三年分位",
                              details=metrics)
    items["WLRRAFOIAL"] = indicator("WLRRAFOIAL", as_of, most_recent(dated(series.get("WLRRAFOIAL"), as_of)))
    count = sum(items[id].state == WATCH for id in ("RPONTSYD", "SWPT", "H41RESPPALGTRFNWW"))
    active_inputs = [items[id] for id in ("RPONTSYD", "SWPT", "H41RESPPALGTRFNWW") if items[id].available]
    latest = (SeriesPoint(min(row.observation_date for row in active_inputs), count,
                          max(row.fetched_at for row in active_inputs)) if active_inputs else None)
    items["active_backstops"] = indicator("active_backstops", as_of, latest, age=12, unit="项",
                                          names=("兜底工具激活数", "Active backstops"),
                                          reason="SRF、央行互换与 FIMA 中的可用激活数",
                                          details={"evaluable": len(active_inputs)})
    return _section("backstops", "兜底工具", "Backstop tools", items)


@dataclass(frozen=True, slots=True)
class NetLiquidityWeek:
    observation_date: date
    fetched_at: datetime
    assets_bn: float
    tga_bn: float
    on_rrp_bn: float
    input_dates: tuple[date, date, date]

    @property
    def value(self) -> float:
        return self.assets_bn - self.tga_bn - self.on_rrp_bn


def net_liquidity_weeks(
    series: SeriesMap, *, as_of: date, h41: SeriesMap | None = None,
    nyfed_on_rrp: TimeSeries | None = None,
) -> tuple[NetLiquidityWeek, ...]:
    h41 = h41 or {}
    assets = dated(priority(dollars(h41.get("WALCL")), dollars(series.get("WALCL"))), as_of)
    tga = dated(priority(dollars(h41.get("WTREGEN")), dollars(series.get("WTREGEN"))), as_of)
    rrp = dated(priority(dollars(nyfed_on_rrp or series.get("NYFED_ON_RRP")),
                         dollars(series.get("RRPONTSYD"))), as_of)
    if not assets or not tga or not rrp:
        return ()
    last = min(max(assets), max(tga), max(rrp))
    rrp_dates = sorted(rrp)
    asset_weeks = {weekly_end(day): point for day, point in sorted(assets.items())
                   if (weekly_end(day) - day).days <= 1}
    tga_weeks = {weekly_end(day): point for day, point in sorted(tga.items())
                 if (weekly_end(day) - day).days <= 1}
    rows = []
    for day in sorted(asset_weeks.keys() & tga_weeks.keys()):
        if day > last:
            break
        index = bisect_right(rrp_dates, day) - 1
        if index < 0 or (day - rrp_dates[index]).days > 3:
            continue
        reads = asset_weeks[day], tga_weeks[day], rrp[rrp_dates[index]]
        rows.append(NetLiquidityWeek(day, max(point.fetched_at for point in reads),
                                     *(point.value for point in reads),
                                     tuple(point.observation_date for point in reads)))
    return tuple(rows)


def balance_sheet(series: SeriesMap, *, as_of: date, h41: SeriesMap | None = None,
                  nyfed_on_rrp: TimeSeries | None = None) -> SectionResult:
    rows = net_liquidity_weeks(series, as_of=as_of, h41=h41, nyfed_on_rrp=nyfed_on_rrp)
    by_day = {row.observation_date: row for row in rows}
    points = {day: SeriesPoint(day, row.value, row.fetched_at) for day, row in by_day.items()}
    latest = most_recent(points)
    details = {"history": rows}
    if latest:
        day = latest.observation_date
        current, previous = by_day[day], by_day.get(day - timedelta(days=7))
        details.update({"change_1w_bn": weekly_delta(points, day, 1, tolerance=0),
                        "change_4w_bn": weekly_delta(points, day, 4, tolerance=0)})
        if previous:
            details["contributions_bn"] = {
                "assets": current.assets_bn - previous.assets_bn,
                "tga": previous.tga_bn - current.tga_bn,
                "on_rrp": previous.on_rrp_bn - current.on_rrp_bn,
            }
    net = indicator("net_liquidity", as_of, latest, names=("净流动性", "Net liquidity"), unit="十亿美元",
                    age=12, reason="周度总资产减 TGA 与隔夜逆回购", details=details)
    rmp_points = dated(dollars(series.get("WSHOBL")), as_of)
    rmp_latest = most_recent(rmp_points)
    base = [point for day, point in rmp_points.items() if day >= date(2025, 12, 10)]
    rmp_details = {}
    if rmp_latest:
        change = weekly_delta(rmp_points, rmp_latest.observation_date, 1)
        elapsed = (base[-1].observation_date - base[0].observation_date).days / 7 if base else 0
        pace = (base[-1].value - base[0].value) / elapsed if elapsed else None
        rmp_details = {"change_1w_bn": change, "weekly_pace_bn": pace,
                       "pace_difference_bn": change - pace if change is not None and pace is not None else None}
    rmp = indicator("RMP", as_of, rmp_latest, names=("SOMA 国库券持有节奏", "Reserve management purchases"),
                    age=12, unit="十亿美元", reason="周变化与 2025-12-10 以来周均节奏", details=rmp_details)
    h41 = h41 or {}
    ids = ("WALCL", "WTREGEN", "WRESBAL", "RRPONTSYD", "WSHOBL", "WSHOSHO", "WSHONBNL", "WSHOMCB", "WSEFINTL1")
    items = {id: indicator(id, as_of, most_recent(dated(priority(dollars(h41.get(id)),
                                                                dollars(series.get(id))), as_of)))
             for id in ids}
    return _section("balance_sheet", "联储资产负债表", "Federal Reserve balance sheet",
                    {**items, "net_liquidity": net, "RMP": rmp})


def _graded(id, points, as_of, *, mode, names=None, unit="", context=False, min_obs=250, window=756, age=None):
    values = [point.value for point in points.values()]
    rank = finite(causal_percentile(values, window=window, min_obs=min_obs)[-1]) if values else None
    z = (finite(trailing_change_zscore(values, change_step=20, z_window=252, min_obs=100)[-1])
         if len(values) >= min_obs else None)
    latest = most_recent(points)
    state, reason = (CONTEXT, "参考读数及因果分位") if context else (UNAVAILABLE, "历史样本不足")
    if rank is not None and not context:
        if mode == "credit":
            state = (STRESS if z is not None and rank >= 95 and z >= 2
                     else ELEVATED if z is not None and rank >= 90 and z >= 1
                     else WATCH if rank >= 80 or z is not None and z >= 2 else NORMAL)
        else:
            state = ELEVATED if rank >= 80 and z is not None and z >= 1 else WATCH if rank >= 80 else NORMAL
        if state != UNAVAILABLE:
            reason = f"三年历史分位 {rank:.1f} 与二十观测变动 z-score"
    return indicator(id, as_of, latest, names=names, unit=unit, state=state, reason=reason,
                     percentile=rank, zscore=z, age=age)


def credit_conditions(series: SeriesMap, *, as_of: date, min_obs: int = 250) -> SectionResult:
    items = {id: _graded(id, dated(series.get(id), as_of), as_of, mode="credit", min_obs=min_obs)
             for id in (*OAS_IDS, *EFFECTIVE_YIELDS)}
    pairs = {
        "HY_IG": (OAS_IDS[0], OAS_IDS[1], 1, ("高收益债减投资级债利差", "HY minus IG OAS")),
        "CCC_BB": (OAS_IDS[5], OAS_IDS[3], 1, ("CCC 减 BB 利差", "CCC minus BB OAS")),
        "CP_TBILL": ("DCPF3M", "DTB3", 100, ("金融商业票据减国库券利差", "Financial CP minus T-bill")),
        "TBILL_SOFR": ("DTB3", "SOFR", 100, ("三月国库券减 SOFR 利差", "Three-month T-bill minus SOFR")),
    }
    for id, (left, right, factor, names) in pairs.items():
        points = spread(series.get(left), series.get(right), as_of, factor=factor)
        age = min((series[key].max_age_days for key in (left, right) if key in series), default=5)
        items[id] = _graded(id, points, as_of, mode="credit", names=names, unit="bp", min_obs=min_obs, age=age)
    for id in ("NFCI", "ANFCI", "STLFSI4"):
        point = most_recent(dated(series.get(id), as_of))
        value = point.value if point else None
        state = UNAVAILABLE if value is None else ELEVATED if value >= 1 else WATCH if value >= 0 else NORMAL
        items[id] = indicator(id, as_of, point, state=state, reason="指数以零和一为状态分界")
    return _section("credit", "信用与金融条件", "Credit and financial conditions", items)


def rates_conditions(series: SeriesMap, *, as_of: date, min_obs: int = 250) -> SectionResult:
    state_ids = {"DGS30", "DFII10", "THREEFYTP10"}
    items = {}
    for id in RATE_IDS:
        points = dated(series.get(id), as_of)
        items[id] = _graded(id, points, as_of, mode="rates", context=id not in state_ids, min_obs=min_obs)
        if id not in {"DGS2", "DGS10"}:
            continue
        vol = realized_vol_bp([point.value for point in points.values()])
        rank = finite(causal_percentile(vol, window=1260, min_obs=min_obs)[-1]) if len(vol) else None
        last = most_recent(points)
        current = finite(vol[-1]) if len(vol) else None
        point = SeriesPoint(last.observation_date, current, last.fetched_at) if last and current is not None else None
        tenor = "10" if id == "DGS10" else "2"
        items[f"{id}_VOL"] = indicator(
            f"{id}_VOL", as_of, point, names=(f"{tenor} 年期收益率实现波动率", f"{tenor}Y realized yield volatility"),
            unit="bp", percentile=rank, state=CONTEXT if current is not None else UNAVAILABLE,
            reason="20 观测收益率日变动年化波动率及五年分位",
        )
    return _section("rates", "利率与期限溢价", "Rates and term premium", items)
