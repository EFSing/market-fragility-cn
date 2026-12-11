from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime
from math import exp, isfinite, log, pi, sqrt
from statistics import mean

import numpy as np

from mfc.models import SeriesPoint, SourceStatus, TimeSeries
from mfc.sources.cboe import VixTermPoint
from mfc.sources.crypto import FundingObservation, UNIT
from mfc.sources.yahoo import OptionChain, PriceBar, SECTOR_ETFS
from mfc.state_store import StateStore

from ._inputs import bars_by_day, dated, finite, indicator, most_recent
from .crowding import price_ratio
from .stats import CONTEXT, NORMAL, UNAVAILABLE, WATCH, Indicator, causal_percentile, moving_average


@dataclass(frozen=True, slots=True)
class MarketTape:
    ratios: dict[str, Indicator]
    spy_volume: Indicator
    commodities: dict[str, Indicator]


def _returns(values, windows):
    return {window: 100 * (values[-1] / values[-window - 1] - 1) if len(values) > window else None
            for window in windows}


def market_tape(bars: dict[str, tuple[PriceBar, ...]], *, as_of: date) -> MarketTape:
    ratios = {}
    for symbol in ("RSP", "IWM", "QQQ"):
        prices = price_ratio(bars, symbol, "SPY", as_of)
        values = [row.value for row in prices.values()]
        ranks = causal_percentile(values, window=756, min_obs=250)
        returns = np.full(len(values), np.nan)
        if len(values) > 20:
            data = np.asarray(values)
            returns[20:] = 100 * (data[20:] / data[:-20] - 1)
        return_ranks = causal_percentile(returns, window=756, min_obs=250)
        ratios[symbol] = indicator(
            f"{symbol}_SPY", as_of, most_recent(prices), names=(f"{symbol} 相对 SPY", f"{symbol}/SPY market ratio"),
            unit="比值", reason="同日复权收盘比值及三年因果分位",
            percentile=finite(ranks[-1]) if len(ranks) else None,
            details={"return_20_pct": finite(returns[-1]) if len(returns) else None,
                     "return_20_percentile": finite(return_ranks[-1]) if len(return_ranks) else None,
                     "ma_50": finite(moving_average(values, 50)[-1]) if values else None},
        )
    prices = bars_by_day(bars.get("SPY", ()), as_of, adjusted=True)
    spy_bars = {row.observation_date: row for row in bars.get("SPY", ()) if row.observation_date in prices}
    days = tuple(prices)
    point, down, on = None, None, False
    if len(days) >= 21:
        latest = prices[days[-1]]
        prior = [spy_bars[day].volume for day in days[-21:-1]]
        current = spy_bars[days[-1]].volume
        down = latest.value < prices[days[-2]].value
        if current is not None and current >= 0 and all(value is not None and value > 0 for value in prior):
            ratio = current / mean(prior)
            point = SeriesPoint(latest.observation_date, ratio, latest.fetched_at)
            on = down and ratio >= 1.5
    volume = indicator("SPY_VOLUME", as_of, point, names=("SPY 量比", "SPY relative volume"),
                       unit="倍", state=WATCH if on else NORMAL, reason="当日成交量除以前 20 个交易日均量",
                       details={"down_day": down, "down_on_high_volume": on})
    commodities = {}
    for symbol, names in (("GLD", ("黄金 ETF", "Gold ETF")), ("USO", ("原油 ETF", "Oil ETF"))):
        points = bars_by_day(bars.get(symbol, ()), as_of, adjusted=True)
        moves = _returns([point.value for point in points.values()], (1, 5, 20))
        latest = most_recent(points)
        point = SeriesPoint(latest.observation_date, moves[1], latest.fetched_at) if moves[1] is not None else None
        commodities[symbol] = indicator(symbol, as_of, point, names=names, unit="%",
                                        reason="复权收盘价变动", details={"returns_pct": moves})
    return MarketTape(ratios, volume, commodities)


def black_scholes_gamma(spot: float, strike: float, time_years: float, volatility: float,
                        risk_free_rate: float = .04, dividend_yield: float = 0) -> float:
    values = (spot, strike, time_years, volatility, risk_free_rate, dividend_yield)
    if not all(map(isfinite, values)) or min(values[:4]) <= 0:
        raise ValueError("Black–Scholes 输入无效")
    sigma_t = volatility * sqrt(time_years)
    d1 = (log(spot) - log(strike) + (risk_free_rate - dividend_yield + volatility ** 2 / 2) * time_years) / sigma_t
    # Φ 的导数是标准正态密度，认购和认沽的 gamma 相同。
    return exp(-dividend_yield * time_years - d1 * d1 / 2) / (sqrt(2 * pi) * spot * sigma_t)


@dataclass(frozen=True, slots=True)
class GexSnapshot:
    symbol: str
    observation_date: date
    fetched_at: datetime
    spot: float
    net_gex_usd: float
    by_strike_usd: dict[float, float]
    contract_count: int
    expiration_count: int


@dataclass(frozen=True, slots=True)
class DealerGex:
    metric: Indicator
    snapshot: GexSnapshot | None
    cached: bool
    rejected_contract_count: int
    rejected_expiration_count: int


def _valid_gex(snapshot: GexSnapshot) -> bool:
    return (snapshot.contract_count >= 200 and snapshot.expiration_count >= 3
            and snapshot.fetched_at.utcoffset() is not None and snapshot.spot > 0
            and all(map(isfinite, (snapshot.spot, snapshot.net_gex_usd, *snapshot.by_strike_usd.values()))))


def dealer_gex(
    symbol: str, chains: tuple[OptionChain, ...], *, as_of: date, spot: float | None = None,
    risk_free_rate: float = .04, dividend_yield: float = 0, history: tuple[GexSnapshot, ...] = (),
) -> DealerGex:
    symbol = symbol.upper()
    eligible = [chain for chain in chains if chain.symbol.upper() == symbol and chain.observation_date is not None
                and chain.observation_date <= as_of and chain.expiration > as_of]
    day = max((chain.observation_date for chain in eligible), default=None)
    selected = sorted((chain for chain in eligible if chain.observation_date == day),
                      key=lambda chain: (chain.fetched_at, chain.expiration), reverse=True)
    if spot is None:
        for chain in selected:
            raw_spot = chain.underlying.get("regularMarketPrice")
            if isinstance(raw_spot, (int, float)) and isfinite(raw_spot) and raw_spot > 0:
                spot = float(raw_spot)
                break
    by_strike = defaultdict(float)
    counts, expirations, seen = 0, set(), set()
    for chain in selected if spot and isfinite(spot) and spot > 0 else ():
        for contract in chain.contracts:
            if (contract.contract_symbol in seen or contract.expiration != chain.expiration
                    or contract.kind not in {"call", "put"} or contract.contract_size not in {None, "REGULAR"}
                    or contract.open_interest is None or contract.open_interest <= 0):
                continue
            iv = finite(contract.implied_volatility)
            if iv is None or iv <= 0:
                continue
            try:
                gamma = black_scholes_gamma(spot, contract.strike, (contract.expiration - day).days / 365,
                                            iv, risk_free_rate, dividend_yield)
                gex = gamma * contract.open_interest * 100 * spot * spot * .01
            except (ValueError, OverflowError, ZeroDivisionError):
                continue
            if not isfinite(gex):
                continue
            counts += 1
            seen.add(contract.contract_symbol)
            expirations.add(contract.expiration)
            by_strike[contract.strike] += gex if contract.kind == "call" else -gex
    latest = None
    cached = False
    reason = "看涨为正、看跌为负，每 1% 价格变动对应的美元 Gamma 敞口"
    if counts >= 200 and len(expirations) >= 3 and (as_of - day).days <= 5:
        latest = GexSnapshot(symbol, day, max(chain.fetched_at for chain in selected), spot,
                             sum(by_strike.values()), dict(sorted(by_strike.items())), counts, len(expirations))
    else:
        valid = [row for row in history if row.symbol == symbol and row.observation_date <= as_of and _valid_gex(row)]
        latest = max(valid, key=lambda row: (row.observation_date, row.fetched_at), default=None)
        cached = latest is not None
        reason = "本次期权链不足或过期，" + ("回退至最后有效快照" if cached else "暂无有效快照")
    metric = indicator(
        f"{symbol}_GEX", as_of, SeriesPoint(latest.observation_date, latest.net_gex_usd, latest.fetched_at)
        if latest else None, names=(f"{symbol} 做市商 Gamma 敞口", f"{symbol} Dealer Gamma Exposure"),
        unit="美元／1% 价格变动", reason=reason,
        details={"contract_count": latest.contract_count if latest else counts,
                 "expiry_count": latest.expiration_count if latest else len(expirations),
                 "cached": cached},
    )
    if cached and metric.available:
        metric = replace(metric, source_status=SourceStatus.CACHED)
    return DealerGex(metric, latest, cached, counts, len(expirations))


def load_gex_history(store: StateStore) -> tuple[GexSnapshot, ...]:
    snapshots = []
    rows = store.read("gex-history").get("snapshots", [])
    for row in rows if isinstance(rows, list) else ():
        try:
            value = GexSnapshot(
                row["symbol"], date.fromisoformat(row["observation_date"]), datetime.fromisoformat(row["fetched_at"]),
                float(row["spot"]), float(row["net_gex_usd"]),
                {float(strike): float(value) for strike, value in row["by_strike_usd"].items()},
                int(row["contract_count"]), int(row["expiration_count"]),
            )
            if _valid_gex(value):
                snapshots.append(value)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return tuple(sorted(snapshots, key=lambda row: (row.observation_date, row.symbol, row.fetched_at)))


def update_gex_history(store: StateStore, reading: DealerGex) -> None:
    if reading.cached or not reading.metric.available or reading.snapshot is None:
        return
    snapshot = reading.snapshot

    def update(payload):
        rows = payload.get("snapshots", [])
        rows = list(rows) if isinstance(rows, list) else []
        keep = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            same = row.get("symbol") == snapshot.symbol and row.get("observation_date") == snapshot.observation_date.isoformat()
            if not same:
                keep.append(row)
                continue
            try:
                if datetime.fromisoformat(row["fetched_at"]) > snapshot.fetched_at:
                    return payload
            except (KeyError, TypeError, ValueError):
                continue
        keep.append({
            "symbol": snapshot.symbol, "observation_date": snapshot.observation_date.isoformat(),
            "fetched_at": snapshot.fetched_at.isoformat(), "spot": snapshot.spot,
            "net_gex_usd": snapshot.net_gex_usd, "by_strike_usd": snapshot.by_strike_usd,
            "contract_count": snapshot.contract_count, "expiration_count": snapshot.expiration_count,
        })
        return {"snapshots": keep}
    store.update("gex-history", update, {})


@dataclass(frozen=True, slots=True)
class RecoveryVote:
    metric: Indicator
    confirmed: bool | None


@dataclass(frozen=True, slots=True)
class RecoverySignals:
    headline: Indicator
    votes: dict[str, RecoveryVote]
    confirmed: int
    evaluable: int
    dealer_gex: DealerGex | None


def sector_correlation(bars: dict[str, tuple[PriceBar, ...]], *, as_of: date,
                       market_close_date: date | None = None) -> RecoveryVote:
    sectors = [bars_by_day(bars.get(id, ()), as_of, adjusted=True) for id in SECTOR_ETFS]
    lagging = [id for id, series in zip(SECTOR_ETFS, sectors) if market_close_date
               and (not series or max(series) < market_close_date)]
    common_end = max(set.intersection(*(set(series) for series in sectors)), default=None)
    days = sorted(day for day in set().union(*sectors) if common_end and day <= common_end)[-22:]
    short, month, point = None, None, None
    if len(days) == 22 and all(set(days) <= series.keys() for series in sectors):
        data = np.asarray([[series[day].value for day in days] for series in sectors])
        returns = data[:, 1:] / data[:, :-1] - 1
        if np.all(np.std(returns, axis=1) > 0) and np.all(np.std(returns[:, -10:], axis=1) > 0):
            upper = np.triu_indices(len(sectors), 1)
            short = float(np.corrcoef(returns[:, -10:])[upper].mean())
            month = float(np.corrcoef(returns)[upper].mean())
            point = SeriesPoint(days[-1], short, max(series[days[-1]].fetched_at for series in sectors))
    confirmed = short is not None and short >= .6 and short > month
    metric = indicator("sector_correlation", as_of, point, names=("板块 ETF 跨板块相关性", "Cross-sector ETF correlation"),
                       unit="相关系数", state=WATCH if confirmed else CONTEXT,
                       reason="11 个板块对齐的 10 日与 21 日平均两两相关性",
                       details={"two_week": short, "one_month": month, "lagging_symbols": lagging})
    return RecoveryVote(metric, confirmed if metric.available else None)


def ndx_short_cover(ndx: TimeSeries | None, *, as_of: date, min_obs: int = 52) -> RecoveryVote:
    points = dated(ndx, as_of)
    current = most_recent(points)
    values = [point.value for point in points.values()]
    ranks = causal_percentile(values, min_obs=min_obs)
    rank = finite(ranks[-1]) if len(ranks) else None
    turn = bool(rank is not None and len(ranks) >= 5 and finite(ranks[-5]) is not None
                and ranks[-5] <= 10 < rank and values[-1] > values[-5])
    active = rank is not None and (rank <= 10 or turn)
    metric = indicator("ndx_cover", as_of, current, names=("NDX 空头回补代理", "NDX short-covering proxy"),
                       age=15, unit="张", state=UNAVAILABLE if rank is None else WATCH if active else CONTEXT,
                       percentile=rank, reason="因果净持仓分位低于等于 10，或四周内自该区间回升且净仓增加",
                       details={"turning": turn})
    return RecoveryVote(metric, active if metric.available else None)


def recovery_signals(
    vix: tuple[VixTermPoint, ...], funding: dict[str, tuple[FundingObservation, ...]],
    ndx: TimeSeries | None, sector_bars: dict[str, tuple[PriceBar, ...]], *, as_of: date,
    gex: DealerGex | None = None, market_close_date: date | None = None,
) -> RecoverySignals:
    votes = {}
    term = max((row for row in vix if row.observation_date <= as_of), key=lambda row: row.observation_date, default=None)
    inversion = term is not None and term.vix > term.vix3m
    point = SeriesPoint(term.observation_date, term.vix - term.vix3m, term.fetched_at) if term else None
    metric = indicator("vix_inversion", as_of, point, names=("VIX 期限倒挂", "VIX term inversion"),
                       unit="指数点", state=WATCH if inversion else CONTEXT,
                       reason="同日 VIX 高于 VIX3M", details={"source": term.source if term else None})
    votes["vix"] = RecoveryVote(metric, inversion if metric.available else None)
    for asset in ("BTC", "ETH"):
        latest = max((row for row in funding.get(asset, ()) if row.observation_date <= as_of and row.unit == UNIT
                      and row.asset == asset and isfinite(row.rate_percent) and abs(row.rate_percent) <= .5),
                     key=lambda row: row.settled_at, default=None)
        point = SeriesPoint(latest.observation_date, latest.rate_percent, latest.fetched_at) if latest else None
        negative = latest is not None and latest.rate_percent < 0
        metric = indicator(f"{asset}_funding", as_of, point, names=(f"{asset} 永续资金费率", f"{asset} perpetual funding"),
                           unit=UNIT, age=1, state=WATCH if negative else CONTEXT, reason="已结算八小时费率低于零")
        votes[asset.lower()] = RecoveryVote(metric, negative if metric.available else None)
    votes["ndx"] = ndx_short_cover(ndx, as_of=as_of)
    votes["sectors"] = sector_correlation(sector_bars, as_of=as_of, market_close_date=market_close_date)
    confirmed = sum(vote.confirmed is True for vote in votes.values())
    usable = [vote.metric for vote in votes.values() if vote.confirmed is not None]
    value = (SeriesPoint(min(row.observation_date for row in usable), confirmed / len(usable) * 100,
                         max(row.fetched_at for row in usable)) if usable else None)
    headline = indicator("recovery", as_of, value, names=("去杠杆出清与恢复信号", "Deleveraging recovery signals"),
                         age=15, unit="%", state=WATCH if confirmed else CONTEXT,
                         reason=f"{confirmed}/{len(usable)} 个可评估信号确认",
                         details={"confirmed": confirmed, "evaluable": len(usable)})
    return RecoverySignals(headline, votes, confirmed, len(usable), gex)
