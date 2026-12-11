from dataclasses import replace
from datetime import timedelta

import pandas as pd
import pytest

from mfc.metrics.crowding import ai_breadth
from mfc.metrics.parallel_stress import HEAVY_CAPEX, equal_weight_nav, parallel_stress
from mfc.sources.yahoo import AI_TICKERS, PARALLEL_TICKERS


def test_equal_weight_nav_rebalances_at_common_closes_without_future_prices():
    prices = pd.DataFrame({"first": [100, 200, 300, 400], "second": [100, 100, None, 50]})
    nav = equal_weight_nav(prices)
    assert nav.iloc[:2].tolist() == [100, 150]
    assert pd.isna(nav.iloc[2])
    # Across the gap the two held positions return +100% and -50%.
    assert nav.iloc[3] == pytest.approx(187.5)
    for n in range(1, len(prices)):
        pd.testing.assert_series_equal(equal_weight_nav(prices.iloc[:n]), nav.iloc[:n])


def _market(bars_factory, shocks):
    common = bars_factory([100.] * 320)
    market = {}
    for symbol in (*AI_TICKERS, *PARALLEL_TICKERS, "SPY", "SMH"):
        # Only the adjusted close changes, to catch accidental raw-close use.
        market[symbol] = (*common[:-1], replace(common[-1], adjusted_close=shocks.get(symbol, 100.)))
    return market


def _evaluate(market, as_of):
    return parallel_stress(market, ai_breadth(market, as_of=as_of), as_of=as_of)


@pytest.mark.parametrize("level,state", [(0, "normal"), (1, "watch"), (2, "elevated"), (3, "stress")])
def test_independent_four_level_tracks_and_lower_ratios_mean_stress(bars_factory, metrics_day, level, state):
    groups = (("BIZD", "ORCL"), ("BKLN", "DLR"), ("KBE", "KRE", "SMH"))
    shocks = {ticker: 80 for group in groups[:level] for ticker in group}
    shocks["HYG"] = 110
    market = _market(bars_factory, shocks)
    credit, ai = _evaluate(market, metrics_day)
    for track, total in ((credit, 5), (ai, 4)):
        assert track.headline.state == state
        assert track.headline.details["active_count"] == level
        assert track.headline.details["evaluable_count"] == total
        assert track.history.active_count.iloc[-1] == level
    assert credit.signals["HYG_IEI"].details["active"] is False
    assert credit.signals["HYG_LQD"].percentile < 20
    assert ai.signals["AI_CAPEX_VS_HYPERSCALER"].value == pytest.approx(1 - (.2 / len(HEAVY_CAPEX) if level else 0))
    assert ai.signals["DC_REIT_SPY"].value == pytest.approx(.9 if level >= 2 else 1.)
    if level == 3:
        assert ai.signals["SMH_SPY_STRESS"].details["change_60_pct"] == pytest.approx(-20)
        assert credit.signals["BANK_SPILLOVER"].details["KRE_drawdown_20_pct"] == pytest.approx(-20)
        cutoff = metrics_day - timedelta(days=1)
        for past, full in zip(_evaluate(market, cutoff), (credit, ai)):
            pd.testing.assert_frame_equal(past.history, full.history.loc[:cutoff])


def test_partial_votes_are_not_carried_and_deep_declines_use_the_full_basket(bars_factory, metrics_day):
    market = _market(bars_factory, {symbol: 90 for symbol in AI_TICKERS})
    market["HYG"] = market["HYG"][:-1]
    market["KRE"] = market["KRE"][:-1]
    credit, ai = _evaluate(market, metrics_day)
    assert credit.headline.state == "unavailable"
    assert credit.headline.details["evaluable_count"] == 2
    assert credit.headline.details["missing"] == ["HYG_IEI", "HYG_LQD", "BANK_SPILLOVER"]
    assert credit.signals["HYG_IEI"].observation_date == metrics_day - timedelta(days=1)
    breadth = ai.signals["AI_BREADTH_STRESS"]
    assert breadth.value == 100 and breadth.details["active"] is True
    assert breadth.details["above_50_pct"] == breadth.details["above_200_pct"] == 0
    market["ORCL"] = market["ORCL"][:-1]
    _, partial = _evaluate(market, metrics_day)
    assert partial.headline.details["missing"] == ["AI_CAPEX_VS_HYPERSCALER", "AI_BREADTH_STRESS"]
