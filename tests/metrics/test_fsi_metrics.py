from datetime import date, timedelta

import pytest

from mfc.metrics.fsi import compute_fsi, fsi_state, iorb_anchor
from mfc.metrics.stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH


@pytest.mark.parametrize("value,expected", [(59.999, NORMAL), (60, WATCH), (80, ELEVATED), (95, STRESS)])
def test_fsi_state_boundaries(value, expected):
    assert fsi_state(value) == expected


def test_fsi_joins_observation_dates_and_uses_legacy_before_cutover(series_factory):
    days = [date(2021, 7, 27) + timedelta(days=i) for i in range(10)]
    f = lambda id, values: series_factory(id, dict(zip(days, values, strict=True)))
    series = {
        "SOFR": f("SOFR", [.2 + i / 1000 for i in range(10)]),
        "EFFR": f("EFFR", [.2 + i / 100 for i in range(10)]),
        "SOFR99": f("SOFR99", [.23 + i / 1000 for i in range(10)]),
        "IOER": f("IOER", [.15, .15, 9, 9, 9, 9, 9, 9, 9, 9]),
        "IORB": series_factory("IORB", {day: .15 for day in days[2:]}),
    }
    anchor = iorb_anchor(series)
    assert [row.value for row in anchor.points] == [.15] * 10
    result = compute_fsi(series, as_of=days[-2], min_obs=2, window=6)
    assert result.headline.available
    assert result.history[-1].observation_date == days[-2]
    assert result.components["tail"].details["smoothed_bp"] == 3
    assert result.components["tail"].percentile == 50
    assert compute_fsi({"EFFR": series["EFFR"], "IORB": anchor}, as_of=days[-1],
                       min_obs=2).headline.state == UNAVAILABLE
    assert compute_fsi(series, as_of=days[-1] + timedelta(days=8), min_obs=2).headline.stale
