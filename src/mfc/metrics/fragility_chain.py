from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum

from mfc.freshness import assess_market_lag
from mfc.models import SeriesPoint, SourceStatus
from mfc.state_store import StateStore

from ._inputs import indicator
from .amplifiers import DealerGex, MarketTape, RecoverySignals
from .conditions import FundingLocus, SectionResult
from .fsi import FsiResult
from .funding_pressure import FundingPressure, LegStatus
from .lpi import LpiResult
from .stats import ACTIVE_STATES, ELEVATED, NORMAL, STRESS, WATCH, Indicator


class SignalState(StrEnum):
    ON = "on"
    OFF = "off"
    UNAVAILABLE = "unavailable"

    @property
    def label_zh(self):
        return {self.ON: "触发", self.OFF: "未触发", self.UNAVAILABLE: "不可用"}[self]


class StageStatus(StrEnum):
    CONFIRMED = "confirmed"
    PARTIAL = "partial"
    QUIET = "quiet"

    @property
    def label_zh(self):
        return {self.CONFIRMED: "确认", self.PARTIAL: "部分触发", self.QUIET: "平静"}[self]


@dataclass(frozen=True, slots=True)
class ChainSignal:
    id: str
    name_zh: str
    name_en: str
    state: SignalState
    value: float | None
    observation_date: date | None
    reason: str
    lagging_market_close: bool = False
    lag_calendar_days: int | None = None
    lag_business_days: int | None = None
    freshness_tier: str = "normal"
    freshness_cadence: str | None = None
    lag_calendar_noise_skipped: bool = False


@dataclass(frozen=True, slots=True)
class ChainStage:
    index: int
    name_zh: str
    name_en: str
    status: StageStatus
    signals: tuple[ChainSignal, ...]
    hard_triggers: tuple[ChainSignal, ...]
    on_count: int
    evaluable_count: int
    known: bool
    observation_date: date | None
    reason: str


@dataclass(frozen=True, slots=True)
class ChainResult:
    as_of: date
    headline: Indicator
    stages: tuple[ChainStage, ...]
    state_known: bool


STAGE_NAMES = (("背景", "Backdrop"), ("回购承压", "Repo strain"), ("准备金稀缺", "Reserve scarcity"),
               ("跨资产传导", "Transmission"), ("放大器触发", "Amplification"))


def _signal(id, zh, en, result, metrics, reason):
    state = SignalState.UNAVAILABLE if result is None else SignalState.ON if result else SignalState.OFF
    available = [row for row in metrics if row is not None and row.source_status in {SourceStatus.LIVE, SourceStatus.CACHED}
                 and row.observation_date is not None]
    date_ = min((row.observation_date for row in available), default=None)
    if date_ is None and state == SignalState.UNAVAILABLE:
        date_ = min((row.observation_date for row in metrics if row and row.observation_date), default=None)
    value = available[0].value if len(available) == 1 else None
    return ChainSignal(id, zh, en, state, value, date_,
                       f"{reason}，缺少有效读数" if state == SignalState.UNAVAILABLE else reason)


def _number(metric: Indicator | None, field: str = "value", detail: bool = False):
    if metric is None or metric.source_status not in {SourceStatus.LIVE, SourceStatus.CACHED}:
        return None
    return metric.details.get(field) if detail else getattr(metric, field)


def _threshold(metric, cutoff, field="value", *, detail=False, greater=False):
    value = _number(metric, field, detail)
    return None if value is None else value > cutoff if greater else value >= cutoff


def _either(*values):
    return True if True in values else None if None in values else False


def _both(*values):
    return False if False in values else None if None in values else True


def _stage(index, signals, hard=()):
    on = sum(item.state == SignalState.ON for item in signals)
    known = sum(item.state != SignalState.UNAVAILABLE for item in signals)
    hard_on = any(item.state == SignalState.ON for item in hard)
    status = StageStatus.CONFIRMED if on >= 2 or hard_on else StageStatus.PARTIAL if on else StageStatus.QUIET
    possible = on + len(signals) - known >= 2 or any(item.state == SignalState.UNAVAILABLE for item in hard)
    can_change = (status == StageStatus.PARTIAL and possible
                  or status == StageStatus.QUIET and (possible or known != len(signals)))
    observed = [item.observation_date for item in (*signals, *hard)
                if item.state != SignalState.UNAVAILABLE and item.observation_date is not None]
    reason = f"{on}/{known} 个可评估子项触发" + ("，包含硬触发" if hard_on else "")
    return ChainStage(index, *STAGE_NAMES[index], status, tuple(signals), tuple(hard),
                      on, known, not can_change, min(observed, default=None), reason)


def _chain_level(confirmed):
    major = sum(confirmed[i] for i in (2, 3, 4))
    state = STRESS if major >= 2 else ELEVATED if major == 1 else WATCH if confirmed[1] else NORMAL
    if confirmed[0] and state in {NORMAL, WATCH}:
        state = ACTIVE_STATES[ACTIVE_STATES.index(state) + 1]
    return state


def compute_fragility_chain(
    *, as_of: date, lpi: LpiResult, fsi: FsiResult, funding: FundingPressure,
    funding_locus: FundingLocus, backstops: SectionResult, credit: SectionResult, rates: SectionResult,
    recovery: RecoverySignals, tape: MarketTape, basis: Indicator, gex: DealerGex | None = None,
    market_close_date: date | None = None,
) -> ChainResult:
    lpi_m, reserves, ratio = lpi.headline, funding.reserves, funding.reserves_gdp
    zero = (
        _signal("lpi", "流动性压力指数", "Liquidity pressure",
                _threshold(lpi_m, 60) if lpi_m.available else None, (lpi_m,), "LPI ≥60"),
        _signal("basis", "美债基差交易", "Treasury basis trade",
                _threshold(basis, 80), (basis,), "美债基差代理 ≥80"),
        _signal("reserves", "准备金压力腿", "Reserve pressure leg",
                reserves.active if reserves.status not in {LegStatus.UNAVAILABLE, LegStatus.INCOMPLETE} else None,
                (reserves.metric,), "准备金腿激活或升高"),
        _signal("reserves_gdp", "准备金占 GDP", "Reserves to GDP",
                ratio.state in {WATCH, ELEVATED} if ratio.available else None, (ratio,), "准备金占 GDP 连续两周低于门槛"),
    )
    price = funding.price.metric
    bgcr, tgcr = (funding_locus.spreads.get(id) for id in ("BGCR", "TGCRRATE"))
    tail, bill = fsi.components.get("tail"), credit.indicators.get("TBILL_SOFR")
    one = (
        _signal("sofr", "回购融资利差", "SOFR spread", _threshold(price, 3, "median_5_bp", detail=True), (price,),
                "剔除日历日的五次中位数 ≥+3 bp"),
        _signal("secured", "两类抵押融资共振", "Secured funding confirmation",
                _both(_threshold(bgcr, 3, "median_5_bp", detail=True), _threshold(tgcr, 3, "median_5_bp", detail=True)),
                (bgcr, tgcr), "TGCR 与 BGCR 相对 IORB 的五次中位数均 ≥+3 bp"),
        _signal("repo_tail", "回购分布尾部", "Repo distribution tail", _threshold(tail, 60, "percentile"),
                (tail,), "SOFR99 减 SOFR 达观察分位"),
        _signal("bill_spread", "国库券减 SOFR", "T-bill minus SOFR", _threshold(bill, 90, "percentile"),
                (bill,), "国库券减 SOFR ≥90 分位"),
    )
    effr = funding_locus.spreads.get("EFFR")
    srf, discount = (backstops.indicators.get(id) for id in ("RPONTSYD", "WLCFLPCL"))
    two = (
        _signal("effr", "银行间利率锚定", "EFFR anchor",
                _either(_threshold(effr, -1), _threshold(effr, 2, "change_20_bp", detail=True)),
                (effr,), "EFFR 减 IORB ≥−1 bp 或 20 次上涨 ≥2 bp"),
        _signal("srf", "常备回购接纳量", "Standing repo acceptance",
                _threshold(srf, 1, "seven_day_bn", detail=True), (srf,), "七日累计 ≥10 亿美元"),
        _signal("discount", "贴现窗口升温", "Discount window pickup",
                _both(_threshold(discount, 95, "percentile"),
                      _threshold(discount, 0, "four_week_change_bn", detail=True, greater=True)),
                (discount,), "三年分位 ≥95 且四周变化 >0"),
    )
    hard = (
        _signal("effr_hard", "EFFR 触及 IORB", "EFFR reaches IORB", _threshold(effr, 0), (effr,),
                "EFFR ≥ IORB 即确认"),
        _signal("srf_hard", "常备回购硬触发", "Standing repo hard trigger",
                _both(_threshold(srf, 1, greater=True), _threshold(srf, 95, "percentile")),
                (srf,), "单日 SRF >10 亿美元且 ≥95 分位"),
    )
    high_yield = tuple(credit.indicators.get(id) for id in ("BAMLH0A0HYM2", "HY_IG", "CCC_BB"))
    vol, usd, cp = rates.indicators.get("DGS10_VOL"), rates.indicators.get("DTWEXBGS"), credit.indicators.get("CP_TBILL")
    three = (
        _signal("credit_z", "跨信用评级利差变动", "Credit spread change", _either(
            *(_threshold(metric, 1.5, "zscore") for metric in high_yield)), high_yield, "三项信用利差任一变动 z ≥1.5"),
        _signal("rates_vol", "10 年收益率实现波动率", "10Y yield realized volatility",
                _threshold(vol, 80, "percentile"), (vol,), "五年分位 ≥80"),
        _signal("dollar_z", "广义美元变动", "Broad dollar change", _threshold(usd, 1.5, "zscore"),
                (usd,), "20 日变动 z ≥1.5"),
        _signal("cp", "金融商业票据利差", "Financial CP spread", _threshold(cp, 90, "percentile"),
                (cp,), "金融 CP 减国库券 ≥90 分位"),
    )
    gex = gex or recovery.dealer_gex
    option = gex.metric if gex else None
    gex_val = _number(option)
    vix, sectors, spy = recovery.votes["vix"], recovery.votes["sectors"], tape.spy_volume
    four = (
        _signal("gex", "做市商负 Gamma", "Negative dealer gamma",
                gex_val < 0 if gex_val is not None else None, (option,), "净 GEX <0"),
        _signal("vix", "VIX 期限倒挂", "VIX term inversion", vix.confirmed, (vix.metric,), "VIX 高于 VIX3M"),
        _signal("sectors", "跨板块相关性", "Cross-sector correlation", sectors.confirmed, (sectors.metric,),
                "两周相关性 ≥0.6 且高于一个月"),
        _signal("spy_volume", "SPY 下跌放量", "SPY down on high volume",
                spy.details.get("down_on_high_volume") if spy.available else None, (spy,), "SPY 下跌且量比 ≥1.5"),
    )
    non_daily_signals = {"discount", "dollar_z"}

    def daily(signals, *, cadence):
        rows = []
        for item in signals:
            item_cadence = None if item.id in non_daily_signals else cadence
            assessment = assess_market_lag(
                item.observation_date, market_close_date,
                cadence=item_cadence,
                exclude_calendar_noise=(item.id == "sofr"),
                calendar_noise=funding.calendar_noise.keys() if item.id == "sofr" else (),
            )
            rows.append(replace(
                item,
                lag_calendar_days=assessment.lag_calendar_days,
                lag_business_days=assessment.lag_business_days,
                lagging_market_close=assessment.lagging_market_close,
                freshness_tier=assessment.freshness_tier,
                freshness_cadence=assessment.freshness_cadence,
                lag_calendar_noise_skipped=assessment.lag_calendar_noise_skipped,
            ))
        return rows

    stages = (
        _stage(0, zero),
        _stage(1, daily(one, cadence="t_plus_1")),
        _stage(2, daily(two, cadence="t_plus_1"), daily(hard, cadence="t_plus_1")),
        _stage(3, daily(three, cadence="t_plus_1")),
        _stage(4, daily(four, cadence="same_day")),
    )
    confirmed = tuple(stage.status == StageStatus.CONFIRMED for stage in stages)
    state = _chain_level(confirmed)
    possible = tuple(yes or stage.on_count + len(stage.signals) - stage.evaluable_count >= 2
                     or any(item.state == SignalState.UNAVAILABLE for item in stage.hard_triggers)
                     for yes, stage in zip(confirmed, stages))
    known = state == _chain_level(possible) and any(stage.evaluable_count for stage in stages)
    usable = [item for stage in stages for item in (*stage.signals, *stage.hard_triggers)
              if item.state != SignalState.UNAVAILABLE and item.observation_date is not None]
    stamps = [row.fetched_at for row in (lpi_m, fsi.headline, funding.headline, basis, recovery.headline, spy,
                                        effr, srf, discount, vol, usd, cp, option)
              if row is not None and row.fetched_at is not None]
    point = SeriesPoint(min(item.observation_date for item in usable), ACTIVE_STATES.index(state),
                        max(stamps)) if usable and stamps else None
    headline = indicator("fragility_chain", as_of, point, names=("五阶段市场脆弱性链条", "Five-stage fragility chain"),
                         age=21, state=state, reason=f"{sum(confirmed)} 个阶段确认",
                         details={"state_known": known, "confirmed_stages": tuple(i for i, yes in enumerate(confirmed) if yes)})
    return ChainResult(as_of, headline, stages, known and headline.available)


def update_chain_state(store: StateStore, chain_result: ChainResult, fsi_result: FsiResult) -> dict:
    candidates = {f"stage_{stage.index}": stage.status.value for stage in chain_result.stages if stage.known}
    if chain_result.state_known and chain_result.headline.available:
        candidates["level"] = chain_result.headline.state.value
    if fsi_result.headline.available:
        candidates["fsi"] = fsi_result.headline.state.value
    if not candidates:
        return store.read("chain-state")
    day = chain_result.as_of.isoformat()

    def update(payload):
        last = payload.get("as_of")
        if isinstance(last, str) and last > day:
            return payload
        before = payload.get("known", {})
        before = before if isinstance(before, dict) else {}
        events = payload.get("events", [])
        events = list(events) if isinstance(events, list) else []
        changes = {key: {"from": before[key], "to": value}
                   for key, value in candidates.items() if key in before and before[key] != value}
        if changes:
            events.append({"date": day, "changes": changes})
        return {"as_of": day, "known": {**before, **candidates}, "events": events}
    return store.update("chain-state", update, {})
