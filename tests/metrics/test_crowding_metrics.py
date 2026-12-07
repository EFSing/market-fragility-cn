from datetime import timedelta

import pytest

from mfc.metrics.crowding import ai_breadth, basis_trade_proxy, cftc_positions, spy_concentration
from mfc.metrics.stats import CONTEXT, WATCH
from mfc.sources.ssga import SpyConcentration, SpyConcentrationHistory


def test_positions_percentile_zscore_and_staleness(series_factory, metrics_day):
    positions = {"UST10Y.leveraged_funds.net": series_factory("UST10Y.leveraged_funds.net",
                                                           [*range(156), 300], step=7, age=15)}
    row = cftc_positions(positions, as_of=metrics_day)["UST10Y.leveraged_funds.net"]
    assert row.percentile > 99 and row.zscore > 4
    assert row.unit == "张" and row.state == CONTEXT
    assert cftc_positions(positions, as_of=metrics_day + timedelta(days=16))[row.id].stale


def test_basis_proxy_pairs_report_week_and_excludes_stale_extra_tenor(series_factory, metrics_day):
    series = {}
    for tenor in ("UST2Y", "UST5Y", "UST10Y"):
        keys = (f"{tenor}.asset_managers.long", f"{tenor}.leveraged_funds.short")
        for id in keys:
            end = metrics_day - timedelta(weeks=2) if tenor == "UST10Y" else metrics_day
            series[id] = series_factory(id, [1, 2, 3, 4], end=end, step=7, age=15)
    result = basis_trade_proxy(series, as_of=metrics_day, min_obs=2)
    assert result.value == 87.5 and result.state == WATCH
    assert result.details["tenors"] == ("UST2Y", "UST5Y")


def test_spy_concentration_waits_for_60_distinct_days_and_excludes_future(stamp, metrics_day):
    rows = [SpyConcentration(metrics_day - timedelta(days=60 - i), stamp, 10 + i / 10, 20 + i / 10, 495)
            for i in range(61)]
    filled = SpyConcentrationHistory(tuple([*rows, rows[-1]]))
    thin = spy_concentration(filled, as_of=metrics_day - timedelta(days=2))
    assert thin.sample_count == 59 and thin.insufficient_60_days and thin.top5.percentile is None
    ready = spy_concentration(filled, as_of=metrics_day - timedelta(days=1))
    assert ready.sample_count == 60 and not ready.insufficient_60_days and ready.top10.state == WATCH


def test_ai_breadth_uses_alive_denominator_at_each_window(bars_factory, metrics_day):
    bars = {"NVDA": bars_factory(range(1, 201)), "MU": bars_factory(range(201, 1, -1)),
            "MSFT": bars_factory(range(1, 51)),
            "GOOGL": bars_factory(range(1, 201), end=metrics_day - timedelta(days=6)),
            "SMH": bars_factory(range(101, 302)), "SPY": bars_factory([100] * 201)}
    result = ai_breadth(bars, as_of=metrics_day)
    assert result.above_50.value == pytest.approx(200 / 3)
    assert result.above_200.value == 50
    assert result.above_200.details["evaluable"] == 2
    assert result.relative_strength["SMH"].details["return_60_pct"] == pytest.approx(100 * (301 / 241 - 1))
