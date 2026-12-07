from datetime import date, timedelta

import pytest

from mfc.metrics.lpi import LpiBand, compute_lpi, conditional_tail_returns, duration_supply_weeks, lpi_band
from mfc.metrics.stats import UNAVAILABLE
from mfc.models import SeriesPoint


@pytest.mark.parametrize("value,band", [(39.9, LpiBand.LOW), (40, LpiBand.NEUTRAL),
                                        (60, LpiBand.ELEVATED), (80, LpiBand.EXTREME)])
def test_lpi_state_boundaries(value, band):
    assert lpi_band(value) == band


def test_duration_supply_excludes_frn_short_term_and_future_and_stops_at_coverage(auction_factory, metrics_day):
    first = metrics_day - timedelta(weeks=20)
    rows = tuple(auction_factory(str(n), first + timedelta(weeks=n)) for n in range(21))
    rows += (auction_factory("FRN", metrics_day, floating=True),
             auction_factory("short", metrics_day, term="1-Year"),
             auction_factory("future", metrics_day + timedelta(days=1)),
             rows[-1])
    values = duration_supply_weeks(rows, as_of=metrics_day + timedelta(days=10))
    assert max(values) == metrics_day
    assert values[metrics_day].value == 13 * 32


def test_lpi_common_week_fails_freshness_even_with_fresh_vix(series_factory, bars_factory, metrics_day):
    old = metrics_day - timedelta(weeks=2)
    series = {"SOFR": series_factory("SOFR", [3, 4, 4.5], end=old, step=7)}
    vix = bars_factory([13, 14, 15, 16, 17], step=7)
    result = compute_lpi(series, (), vix, as_of=metrics_day, min_obs=2)
    assert result.common_as_of_week == old
    assert result.stale and result.headline.state == UNAVAILABLE
    assert result.history[-1].observation_date == old


def test_lpi_reports_stale_common_week_even_without_a_historical_overlap(series_factory, bars_factory, metrics_day):
    old = metrics_day - timedelta(weeks=25)
    sofr = series_factory("SOFR", [3, 4, 4.5], end=old, step=7)
    result = compute_lpi({"SOFR": sofr}, (), bars_factory([13, 14, 15], step=7), as_of=metrics_day, min_obs=2)
    assert result.common_as_of_week == old and not result.history
    assert result.stale and result.headline.state == UNAVAILABLE


def test_lpi_week_alignment_does_not_advance_beyond_wednesday(series_factory, bars_factory, metrics_day):
    previous = metrics_day - timedelta(days=7)
    series = {"SOFR": series_factory("SOFR", {previous: 3, metrics_day: 4, metrics_day + timedelta(days=1): 100})}
    vix = bars_factory({previous - timedelta(days=5): 20, metrics_day - timedelta(days=5): 24})
    result = compute_lpi(series, (), vix, as_of=metrics_day, min_obs=1)
    assert result.headline.value == 75
    assert result.headline.details["factor_observation_dates"]["vix"][metrics_day] == metrics_day - timedelta(days=5)


def test_forward_tail_uses_complete_paths_and_true_peak_drawdown(bars_factory, stamp):
    start = date(2026, 10, 7)
    close = start + timedelta(days=2)
    bars = bars_factory([100, 110, 99, 95, 117], end=close + timedelta(weeks=4), step=7)
    scores = (SeriesPoint(start, 80, stamp), SeriesPoint(start + timedelta(weeks=3), 70, stamp))
    results = conditional_tail_returns(bars, scores, as_of=close + timedelta(weeks=4), horizons=(4, 8))
    extreme = next(row for row in results if row.band == LpiBand.EXTREME and row.horizon_weeks == 4)
    assert extreme.sample_count == 1
    assert extreme.median_return_percent == pytest.approx(17)
    assert extreme.drawdown_over_10_percent_frequency == 1
    assert sum(row.sample_count for row in results) == 1
