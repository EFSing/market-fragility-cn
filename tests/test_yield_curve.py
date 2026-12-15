from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from mfc._fixture import build_fixture_inputs
from mfc.ai_summary import build_summary_snapshot
from mfc.metrics.engine import evaluate_dashboard
from mfc.metrics.stats import CONTEXT
from mfc.metrics.yield_curve import compute_yield_curve_alert
from mfc.models import SeriesPoint, TimeSeries
from mfc.view_model import build_view_model

DAY = date(2026, 12, 8)
STAMP = datetime(2026, 12, 8, 21, tzinfo=UTC)


def series(key, values, end=DAY):
    days = [end - timedelta(days=i) for i in range(2 * len(values) + 3)]
    days = [d for d in days if d.weekday() < 5][:len(values)]
    points = tuple(SeriesPoint(d, float(v), STAMP) for d, v in zip(reversed(days), values, strict=True))
    return TimeSeries(key, points, "bp", "Daily", "FRED", 5)


def alert(values, **others):
    return compute_yield_curve_alert({"T10Y2Y": series("T10Y2Y", values), **others}, as_of=DAY)


@pytest.mark.parametrize("value,status,tone,banner", [
    (15, "normal", "gray", False), (25, "normal", "gray", False),
    (14.99, "near_inversion", "yellow", True), (0, "near_inversion", "yellow", True),
    (-0.01, "inverted", "orange", True),
])
def test_thresholds(value, status, tone, banner):
    result = alert([value])
    assert (result["status"], result["tone"], result["show_overview_banner"]) == (status, tone, banner)
    assert result["spread_bp"] == value
    assert result["as_of"] == DAY.isoformat()


@pytest.mark.parametrize("length,tone", [(19, "orange"), (20, "red")])
def test_current_episode(length, tone):
    curve = series("T10Y2Y", [-40, 0, -1, -18] + [-2] * (length - 2))
    result = compute_yield_curve_alert({"T10Y2Y": curve}, as_of=DAY)
    assert result["status"] == "inverted" and result["tone"] == tone
    assert result["consecutive_inverted_days"] == length
    assert result["inversion_start_date"] == curve.points[2].observation_date.isoformat()
    assert result["trough_bp"] == -18
    assert result["trough_date"] == curve.points[3].observation_date.isoformat()
    assert result["show_overview_banner"]


@pytest.mark.parametrize("length", range(1, 5))
def test_short_episode_does_not_start_or_reset_watch(length):
    end = [-1] * length + [20]
    result = alert(end)
    assert result["status"] == "normal" and result["days_since_uninversion"] is None
    result = alert([-2] * 5 + [0] + end)
    assert result["status"] == "post_inversion_watch"
    assert result["days_since_uninversion"] == length + 2


@pytest.mark.parametrize("days,value,status", [
    (1, 0, "post_inversion_watch"), (2, 10, "post_inversion_watch"),
    (60, 22, "post_inversion_watch"), (61, 15, "normal"), (61, 14, "near_inversion"),
])
def test_watch_window(days, value, status):
    curve = series("T10Y2Y", [-3] * 7 + [5] + [-2] * 5 + [value] * days)
    result = compute_yield_curve_alert({"T10Y2Y": curve}, as_of=DAY)
    assert result["status"] == status
    assert result["days_since_uninversion"] == days
    assert result["last_inversion_duration_days"] == 5
    assert result["last_inversion_start_date"] == curve.points[8].observation_date.isoformat()
    assert result["last_inversion_end_date"] == curve.points[12].observation_date.isoformat()
    assert result["consecutive_inverted_days"] == 0 and result["trough_bp"] is None
    if days <= 60:
        assert result["tone"] == "orange" and result["show_overview_banner"]
        assert "牛陡" in result["detail_zh"]


def test_reinversion_wins_over_watch():
    result = alert([-2] * 5 + [0, -1])
    assert result["status"] == "inverted" and result["consecutive_inverted_days"] == 1
    assert result["trough_bp"] == -1


@pytest.mark.parametrize("spread,short,label", [
    (-1, -2, "同步倒挂互证"), (-1, 2, "仍为正斜率"), (15, 2, "同步保持正斜率"),
    (15, 0, "利差为零"), (15, -2, "倒挂"), (15, None, "暂缺"),
])
def test_confirmation(spread, short, label):
    result = alert([spread], T10Y3M=series("T10Y3M", [] if short is None else [short]))
    assert result["t10y3m_bp"] == short
    assert result["t10y3m_inverted"] is (None if short is None else short < 0)
    assert result["t10y3m_confirm_label_zh"] == f"10Y-3M {label}"


def test_missing_stale_and_future():
    old = series("T10Y2Y", [-3], DAY - timedelta(days=7))
    future = series("T10Y2Y", [-10], DAY + timedelta(days=1))
    for inputs in ({}, {"T10Y2Y": future}, {"T10Y2Y": old}):
        result = compute_yield_curve_alert(inputs, as_of=DAY)
        assert result["status"] == "unavailable" and not result["show_overview_banner"]
        assert result["is_stale"] is (inputs.get("T10Y2Y") is old)
        assert result["spread_bp"] == (-3 if result["is_stale"] else None)
    result = alert([20], T10Y3M=replace(old, id="T10Y3M"), DGS2=replace(future, id="DGS2"))
    assert result["status"] == "normal"
    assert result["t10y3m_inverted"] is None and result["dgs2_pct"] is None


def test_read_only_dashboard_and_snapshot():
    inputs = build_fixture_inputs(DAY)
    base = evaluate_dashboard(inputs, as_of=DAY)
    inputs = replace(inputs, fred={**inputs.fred, "T10Y2Y": series("T10Y2Y", [-20] * 20)})
    metrics = evaluate_dashboard(inputs, as_of=DAY)
    for field in ("fsi", "lpi", "chain", "funding", "recovery"):
        assert getattr(metrics, field) == getattr(base, field), field
    for field in ("corporate_private_credit", "ai_capex_sensitivity"):
        before, after = getattr(base, field), getattr(metrics, field)
        assert before.headline == after.headline and before.signals == after.signals
        assert before.history.equals(after.history)
    assert metrics.recent_changes.transitions == base.recent_changes.transitions
    assert metrics.rates.state == base.rates.state
    assert metrics.rates.indicators["T10Y2Y"].state == CONTEXT
    model = build_view_model(metrics, inputs, {}, built_at=STAMP, fixture=True)
    curve = model["yield_curve_alert"]
    assert curve["status"] == "inverted" and curve["anchor_href"] == "#rates"
    assert curve["dgs2_pct"] == inputs.fred["DGS2"].latest.value
    assert curve["dgs10_pct"] == inputs.fred["DGS10"].latest.value
    fields = ("status", "status_label_zh", "spread_bp", "as_of", "consecutive_inverted_days",
              "days_since_uninversion", "last_inversion_duration_days", "t10y3m_bp", "t10y3m_inverted")
    assert build_summary_snapshot(model)["yield_curve_2y10y"] == {
        **{key: curve[key] for key in fields}, "counts_toward_scores": False,
    }
