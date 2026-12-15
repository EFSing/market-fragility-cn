from dataclasses import dataclass, field
from datetime import date

from mfc.freshness import market_close_benchmark, merge_priority_series
from mfc.models import TimeSeries
from mfc.sources.cboe import VixTermPoint
from mfc.sources.crypto import FundingObservation
from mfc.sources.fed_official import FomcCalendar
from mfc.sources.squeezemetrics import DixObservation
from mfc.sources.ssga import SpyConcentrationHistory
from mfc.sources.treasury import Auction, merge_auctions
from mfc.sources.yahoo import OptionChain, PriceBar, weekly_bars

from .amplifiers import DealerGex, GexSnapshot, MarketTape, RecoverySignals, dealer_gex, market_tape, recovery_signals
from .calendar import LiquidityCalendar, liquidity_calendar
from .conditions import FundingLocus, SectionResult, backstop_tools, balance_sheet, credit_conditions, funding_locus, rates_conditions
from .crowding import AiBreadth, SpyConcentrationResult, ai_breadth, basis_trade_proxy, cftc_positions, spy_concentration
from .dark_pool import DarkPoolMetrics, compute_dark_pool
from .fragility_chain import ChainResult, compute_fragility_chain
from .fsi import FsiResult, compute_fsi
from .funding_pressure import FundingPressure, compute_funding_pressure
from .lpi import LpiResult, TailReturnCell, compute_lpi, conditional_tail_returns
from .parallel_stress import StressTrack, parallel_stress
from .stats import Indicator
from .what_changed import DashSnapshot, RecentChanges, snapshot_from_chain, what_changed
from .yield_curve import compute_yield_curve_alert


@dataclass(frozen=True, slots=True)
class MetricsInputs:
    fred: dict[str, TimeSeries] = field(default_factory=dict)
    h41: dict[str, TimeSeries] = field(default_factory=dict)
    nyfed: dict[str, TimeSeries] = field(default_factory=dict)
    cftc: dict[str, TimeSeries] = field(default_factory=dict)
    market: dict[str, tuple[PriceBar, ...]] = field(default_factory=dict)
    funding_rates: dict[str, tuple[FundingObservation, ...]] = field(default_factory=dict)
    auctions: tuple[Auction, ...] = ()
    upcoming_auctions: tuple[Auction, ...] = ()
    auction_coverage_start: date | None = None
    auction_coverage_end: date | None = None
    dts: TimeSeries | None = None
    fomc: FomcCalendar | None = None
    vix_curve: tuple[VixTermPoint, ...] = ()
    spy_holdings: SpyConcentrationHistory | None = None
    option_chains: tuple[OptionChain, ...] = ()
    gex_history: tuple[GexSnapshot, ...] = ()
    dash_history: tuple[DashSnapshot, ...] = ()
    fed_iorb: TimeSeries | None = None
    dix_history: tuple[DixObservation, ...] = ()
    dix_cached: bool = False


@dataclass(frozen=True, slots=True)
class DashboardMetrics:
    as_of: date
    fsi: FsiResult
    lpi: LpiResult
    tail_returns: tuple[TailReturnCell, ...]
    funding: FundingPressure
    locus: FundingLocus
    backstops: SectionResult
    balance: SectionResult
    credit: SectionResult
    rates: SectionResult
    positions: dict[str, Indicator]
    basis: Indicator
    spy_concentration: SpyConcentrationResult
    ai_breadth: AiBreadth
    tape: MarketTape
    dealer_gex: dict[str, DealerGex]
    recovery: RecoverySignals
    chain: ChainResult
    calendar: LiquidityCalendar
    recent_changes: RecentChanges
    dark_pool: DarkPoolMetrics
    corporate_private_credit: StressTrack
    ai_capex_sensitivity: StressTrack
    market_close_date: date | None = None
    market_close_symbol: str | None = None
    yield_curve_alert: dict = field(default_factory=dict)


def merge_market_series(inputs: MetricsInputs) -> dict[str, TimeSeries]:
    series = dict(inputs.fred)
    ids = ("SOFR", "SOFR1", "SOFR25", "SOFR75", "SOFR99", "SOFRVOL",
           "BGCR", "BGCRVOL", "NYFED_REPO", "NYFED_ON_RRP", "IORB")
    direct = {**inputs.nyfed, "IORB": inputs.fed_iorb}
    for id in ids:
        preferred, fallback = direct.get(id), series.get(id)
        if preferred is not None:
            series[id] = merge_priority_series(preferred, fallback) if fallback is not None else preferred
    return series


def evaluate_dashboard(inputs: MetricsInputs, *, as_of: date, risk_free_rate: float = .04,
                       dividend_yield: dict[str, float] | None = None) -> DashboardMetrics:
    """计算看板各模块。快照加载及保存由调用方显式执行。"""
    series = merge_market_series(inputs)
    fsi = compute_fsi(series, as_of=as_of)
    close, symbol = market_close_benchmark(inputs.market, as_of)
    weekly_vix = weekly_bars(tuple(bar for bar in inputs.market.get("^VIX", ()) if bar.observation_date <= as_of))
    lpi = compute_lpi(series, inputs.auctions, weekly_vix, as_of=as_of,
                      h41=inputs.h41,
                      nyfed_on_rrp=inputs.nyfed.get("NYFED_ON_RRP"),
                      auction_coverage_start=inputs.auction_coverage_start, auction_coverage_end=inputs.auction_coverage_end)
    tail = conditional_tail_returns(inputs.market.get("^GSPC", ()), lpi.history, as_of=as_of)
    settlements = merge_auctions(inputs.auctions, inputs.upcoming_auctions)
    funding = compute_funding_pressure(series, as_of=as_of, h41=inputs.h41, dts=inputs.dts,
                                       auctions=settlements, nyfed_repo=inputs.nyfed.get("NYFED_REPO"))
    locus = funding_locus(series, as_of=as_of)
    backstops, credit, rates = (compute(series, as_of=as_of)
                                for compute in (backstop_tools, credit_conditions, rates_conditions))
    balance = balance_sheet(series, as_of=as_of, h41=inputs.h41,
                            nyfed_on_rrp=inputs.nyfed.get("NYFED_ON_RRP"))
    positions = cftc_positions(inputs.cftc, as_of=as_of)
    basis = basis_trade_proxy(inputs.cftc, as_of=as_of)
    concentration = spy_concentration(inputs.spy_holdings, as_of=as_of)
    breadth = ai_breadth(inputs.market, as_of=as_of)
    corporate, capex = parallel_stress(inputs.market, breadth, as_of=as_of)
    tape = market_tape(inputs.market, as_of=as_of)
    gex = {
        ticker: dealer_gex(ticker, inputs.option_chains, as_of=as_of, risk_free_rate=risk_free_rate,
                           dividend_yield=(dividend_yield or {}).get(ticker, 0), history=inputs.gex_history)
        for ticker in ("SPY", "QQQ")
    }
    fresh_gex = [reading for reading in gex.values() if reading.metric.available]
    amplifier = min(fresh_gex, key=lambda reading: reading.metric.value, default=None)
    recovery = recovery_signals(inputs.vix_curve, inputs.funding_rates, inputs.cftc.get("NDX.leveraged_funds.net"),
                                inputs.market, as_of=as_of, gex=amplifier, market_close_date=close)
    chain = compute_fragility_chain(as_of=as_of, lpi=lpi, fsi=fsi, funding=funding, funding_locus=locus,
                                    backstops=backstops, credit=credit, rates=rates,
                                    recovery=recovery, tape=tape, basis=basis, market_close_date=close)
    calendar = liquidity_calendar(settlements, inputs.fomc, as_of=as_of)
    recent = what_changed(series, as_of=as_of, current_chain=snapshot_from_chain(chain),
                          snapshots=inputs.dash_history)
    dark_pool = compute_dark_pool(inputs.dix_history, as_of=as_of, cached=inputs.dix_cached)
    return DashboardMetrics(as_of, fsi, lpi, tail, funding, locus, backstops, balance, credit, rates, positions,
                            basis, concentration, breadth, tape, gex, recovery, chain, calendar, recent, dark_pool,
                            corporate, capex, close, symbol, yield_curve_alert=compute_yield_curve_alert(series, as_of=as_of))
