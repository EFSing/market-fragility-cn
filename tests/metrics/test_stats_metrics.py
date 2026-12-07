import numpy as np
import pytest

from mfc.metrics.stats import (
    CONTEXT, ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, causal_percentile, moving_average,
    realized_vol_bp, rolling_median, section_badge_state, trailing_change_zscore,
)


def test_midrank_handles_ties_window_missing_and_future():
    values = [1, 3, 3, np.nan, 6]
    expanding = causal_percentile(values[:4], min_obs=2)
    assert expanding[1] == 75
    assert expanding[2] == pytest.approx(200 / 3)
    assert np.isnan(expanding[3])
    assert causal_percentile(values, window=3, min_obs=2)[-1] == 75
    np.testing.assert_allclose(expanding, causal_percentile(values, min_obs=2)[:4], equal_nan=True)


def test_change_zscore_baseline_excludes_current():
    data = [0, 1, 3, 6, 106, 110]
    z = trailing_change_zscore(data, change_step=1, z_window=3, min_obs=3)
    assert z[4] == pytest.approx((100 - 2) / np.std([1, 2, 3]))
    assert np.isnan(z[3])
    assert trailing_change_zscore([0, 1, 2, 3, 4], change_step=1, z_window=3, min_obs=3)[-1] == 0


def test_moving_statistics_and_volatility_units():
    assert rolling_median([1, 100, 3], 3)[-1] == 3
    assert moving_average([1, 2, 3], 2)[-1] == 2.5
    assert np.isnan(moving_average([1, 2, 3], 4)[-1])
    changes = [.01, -.02, .03]
    values = np.cumsum([4.0, *changes])
    assert realized_vol_bp(values, 3)[-1] == pytest.approx(np.std(changes, ddof=1) * np.sqrt(252) * 100)


@pytest.mark.parametrize("states,expected", [
    ((UNAVAILABLE,), UNAVAILABLE), ((CONTEXT, UNAVAILABLE), NORMAL), ((NORMAL, CONTEXT), NORMAL),
    ((STRESS, UNAVAILABLE), WATCH), ((STRESS, STRESS, NORMAL), ELEVATED),
    ((WATCH, WATCH, STRESS), STRESS), ((WATCH, WATCH, WATCH), WATCH),
])
def test_breadth_caps_and_display(states, expected):
    assert section_badge_state(states) == expected
    assert STRESS.label_zh == "压力" and STRESS.color == "red"
    assert CONTEXT.label_zh == "背景" and CONTEXT.color == "gray"
