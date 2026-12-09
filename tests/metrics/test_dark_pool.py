from datetime import timedelta
from statistics import fmean, pstdev

import pytest

from mfc.metrics.dark_pool import compute_dark_pool
from mfc.metrics.stats import CONTEXT, ELEVATED, NORMAL, UNAVAILABLE, WATCH
from mfc.models import SourceStatus
from mfc.sources.squeezemetrics import DixObservation


@pytest.mark.parametrize("value,state,regime", [
    (45.0, NORMAL, "暗池强承接"), (44.999, NORMAL, "中性承接"), (40.0, NORMAL, "中性承接"),
    (39.999, WATCH, "承接偏弱"), (38.0, WATCH, "承接偏弱"), (37.999, ELEVATED, "承接疲弱"),
])
def test_dix_regime_boundaries(stamp, value, state, regime):
    latest = DixObservation(stamp.date(), stamp, value, 2.67, 5000)
    metrics = compute_dark_pool((latest,), as_of=stamp.date())
    assert metrics.dix.state == state and metrics.dix.details["regime_zh"] == regime
    assert metrics.dix.percentile is None and metrics.dix.zscore is None
    assert metrics.sm_gex.state == CONTEXT and not metrics.sm_gex.details["negative_regime"]


def test_statistics_use_trailing_756_observations_and_five_day_change(stamp):
    as_of = stamp.date()
    values = [500] * 15 + [36 + i / 100 for i in range(756)]
    rows = tuple(DixObservation(as_of - timedelta(days=len(values) - 1 - i), stamp, value, -value / 10, 5100)
                 for i, value in enumerate(values))
    next_day = DixObservation(as_of + timedelta(days=1), stamp, 800, 99, 5101)
    metrics = compute_dark_pool(rows + (next_day,), as_of=as_of, cached=True)
    dix, gex = metrics.dix, metrics.sm_gex
    expected_z = (values[-1] - fmean(values[-756:])) / pstdev(values[-756:])
    assert dix.percentile == pytest.approx(100 * 755.5 / 756) and dix.zscore == pytest.approx(expected_z)
    assert gex.percentile == pytest.approx(100 * .5 / 756) and gex.zscore == pytest.approx(-expected_z)
    assert dix.details["ma_5"] == pytest.approx(fmean(values[-5:]))
    assert dix.details["ma_20"] == pytest.approx(fmean(values[-20:]))
    assert dix.details["change_5d_pp"] == pytest.approx(.05) and dix.details["spx_close"] == 5100
    assert gex.details["ma_5_bn"] == pytest.approx(-fmean(values[-5:]) / 10)
    assert gex.state == CONTEXT and gex.details["negative_regime"] is True
    assert dix.source_status == gex.source_status == SourceStatus.CACHED


def test_minimum_history_and_missing_observations(stamp):
    as_of = stamp.date()
    rows = tuple(DixObservation(as_of - timedelta(days=i), stamp, 42, 0, 5000) for i in reversed(range(60)))
    assert compute_dark_pool(rows[1:], as_of=as_of).dix.percentile is None
    sample = compute_dark_pool(rows, as_of=as_of)
    assert sample.dix.percentile == sample.sm_gex.percentile == 50
    assert sample.dix.zscore == sample.sm_gex.zscore == 0
    assert not sample.sm_gex.details["negative_regime"]
    missing = compute_dark_pool((), as_of=as_of)
    assert missing.dix.state == missing.sm_gex.state == UNAVAILABLE
