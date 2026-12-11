from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from mfc.metrics.amplifiers import (
    black_scholes_gamma, dealer_gex, load_gex_history, market_tape, ndx_short_cover,
    recovery_signals, sector_correlation, update_gex_history,
)
from mfc.metrics.stats import UNAVAILABLE
from mfc.freshness import market_close_benchmark, market_lag_days
from mfc.models import SourceStatus
from mfc.sources.cboe import VixTermPoint
from mfc.sources.crypto import FundingObservation
from mfc.sources.yahoo import OptionChain, OptionContract, SECTOR_ETFS
from mfc.state_store import StateStore


def test_market_tape_volume_excludes_current_and_no_missing_denominator_fill(bars_factory, metrics_day):
    spy = bars_factory([100] * 20 + [95])
    spy = (*spy[:-1], replace(spy[-1], volume=150))
    tapes = market_tape({"SPY": spy, "RSP": bars_factory([60] * 20 + [66]),
                         "GLD": bars_factory(range(90, 111))}, as_of=metrics_day)
    assert tapes.spy_volume.value == 1.5 and tapes.spy_volume.details["down_on_high_volume"]
    assert tapes.ratios["RSP"].details["return_20_pct"] == pytest.approx(100 * ((66 / 95) / .6 - 1))
    assert tapes.commodities["GLD"].details["returns_pct"][20] == pytest.approx(100 * (110 / 90 - 1))
    assert tapes.ratios["IWM"].state == UNAVAILABLE


def test_close_benchmark_respects_as_of_and_prefers_valid_spy(bars_factory, metrics_day):
    prior, future = metrics_day - timedelta(days=3), metrics_day + timedelta(days=1)
    market = {"SPY": bars_factory({prior: 500, metrics_day: float("nan"), future: 600}),
              "^GSPC": bars_factory({metrics_day: 5200})}
    assert market_close_benchmark(market, metrics_day) == (metrics_day, "^GSPC")
    assert market_close_benchmark({"SPY": market["SPY"]}, metrics_day) == (prior, "SPY")
    market["SPY"] = bars_factory({metrics_day: 550})
    assert market_close_benchmark(market, metrics_day) == (metrics_day, "SPY")
    assert market_close_benchmark({}, metrics_day) == (None, None)
    assert market_lag_days(prior, metrics_day) == 3 and market_lag_days(metrics_day, metrics_day) == 0
    assert market_lag_days(None, metrics_day) is None and market_lag_days(prior, None) is None


def test_market_tape_tracks_return_rank_separately_from_ratio_rank(bars_factory, metrics_day):
    ratios = [100 + i for i in range(280)] + [600]
    result = market_tape({"RSP": bars_factory(ratios), "SPY": bars_factory([100] * len(ratios))},
                         as_of=metrics_day).ratios["RSP"]
    assert result.details["return_20_percentile"] == pytest.approx((260 + .5) / 261 * 100)
    assert result.percentile == pytest.approx((280 + .5) / 281 * 100)


def _chains(day, stamp, counts=(67, 67, 66)):
    result = []
    for i, count in enumerate(counts):
        expiry = day + timedelta(days=7 * (i + 1))
        contracts = tuple(OptionContract(f"contract:{i}:{n}", expiry, "call" if n % 3 else "put", 100 + n / 100,
                                         1, 2, 1.5, 4, 10, .20, False, stamp, "USD", "REGULAR")
                          for n in range(count))
        result.append(OptionChain("SPY", expiry, contracts, stamp, day, {"regularMarketPrice": 100}))
    return tuple(result)


def test_black_scholes_gamma_reference_value():
    assert black_scholes_gamma(100, 100, 1, .2, .05) == pytest.approx(.01876201735)
    with pytest.raises(ValueError):
        black_scholes_gamma(100, 100, 0, .2)


def test_gex_gates_both_counts_and_recovers_valid_cache(stamp, metrics_day, tmp_path):
    store = StateStore(tmp_path)
    chains = _chains(metrics_day, stamp)
    live = dealer_gex("SPY", chains, as_of=metrics_day)
    assert live.snapshot and live.snapshot.contract_count == 200 and live.snapshot.expiration_count == 3
    assert live.metric.value == pytest.approx(sum(live.snapshot.by_strike_usd.values()))
    assert live.metric.value > 0
    update_gex_history(store, live)
    saved = load_gex_history(store)
    assert saved == (live.snapshot,)
    first = replace(chains[0].contracts[0], implied_volatility=0)
    rejected = (replace(chains[0], contracts=(first, *chains[0].contracts[1:])), *chains[1:])
    fallback = dealer_gex("SPY", rejected, as_of=metrics_day, history=saved)
    assert fallback.cached and fallback.rejected_contract_count == 199
    assert fallback.metric.source_status == SourceStatus.CACHED
    two = dealer_gex("SPY", _chains(metrics_day, stamp, (150, 150)), as_of=metrics_day)
    assert two.snapshot is None and two.rejected_expiration_count == 2
    stale = dealer_gex("SPY", (), as_of=metrics_day + timedelta(days=6), history=saved)
    assert stale.cached and stale.metric.stale
    assert dealer_gex("QQQ", chains, as_of=metrics_day, history=saved).snapshot is None


def test_gex_sign_convention_dealer_exposure_per_one_percent(stamp, metrics_day):
    first = _chains(metrics_day, stamp, (200, 200, 200))
    puts = tuple(replace(chain, contracts=tuple(replace(item, kind="put") for item in chain.contracts))
                 for chain in first)
    value = dealer_gex("SPY", puts, as_of=metrics_day).snapshot.net_gex_usd
    expected = -sum(black_scholes_gamma(100, row.strike, (row.expiration - metrics_day).days / 365, .2)
                    * row.open_interest * 100 * 100 ** 2 * .01 for chain in puts for row in chain.contracts)
    assert value == pytest.approx(expected)


def test_sector_correlations_use_all_eleven_and_common_dates(bars_factory, metrics_day):
    rng = np.random.default_rng(25)
    surge = rng.normal(0, .02, 10)
    bars = {sector: bars_factory(100 * np.cumprod([1, *(1 + rng.normal(0, .02, 11)), *(1 + surge)]))
            for sector in SECTOR_ETFS}
    signal = sector_correlation(bars, as_of=metrics_day)
    assert signal.confirmed is True and signal.metric.value == pytest.approx(1)
    assert signal.metric.details["one_month"] < signal.metric.value
    assert signal.metric.details["lagging_symbols"] == []
    # One ETF has yet to close on the benchmark day. Retain the last complete window.
    future = metrics_day + timedelta(days=1)
    delayed = {id: rows if id == "XLRE" else (*rows, replace(rows[-1], observation_date=future))
               for id, rows in bars.items()}
    vote = sector_correlation(delayed, as_of=future, market_close_date=future)
    assert vote.metric.details["lagging_symbols"] == ["XLRE"]
    assert vote.metric.observation_date == metrics_day and vote.confirmed == signal.confirmed
    # An interior hole would turn a two-session move into a daily return.
    delayed["XLU"] = delayed["XLU"][:10] + delayed["XLU"][11:]
    assert sector_correlation(delayed, as_of=future, market_close_date=future).confirmed is None
    del bars[SECTOR_ETFS[0]]
    assert sector_correlation(bars, as_of=metrics_day).confirmed is None


def test_recovery_omits_missing_stale_and_gex_from_denominator(series_factory, metrics_day, stamp):
    vix = (VixTermPoint(metrics_day, stamp, 22, 21, None, "Cboe"),)
    btc = FundingObservation("BTC", "OKX", "BTC", stamp.replace(day=metrics_day.day), stamp, -.01)
    eth = replace(btc, asset="ETH", settled_at=btc.settled_at - timedelta(days=2))
    ndx = series_factory("NDX.leveraged_funds.net", [*range(54), -15], step=7, age=15)
    assert ndx_short_cover(ndx, as_of=metrics_day).confirmed
    gex = dealer_gex("SPY", _chains(metrics_day, stamp), as_of=metrics_day)
    result = recovery_signals(vix, {"BTC": (btc,), "ETH": (eth,)}, ndx, {}, as_of=metrics_day, gex=gex)
    assert (result.confirmed, result.evaluable) == (3, 3)
    assert result.dealer_gex is gex and result.votes["eth"].confirmed is None
    assert result.votes["sectors"].confirmed is None
