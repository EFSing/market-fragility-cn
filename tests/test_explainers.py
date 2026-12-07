from dataclasses import replace
from datetime import timedelta

import pytest

from mfc.content.explainers import WHAT_TO_WATCH, explain_metric, explain_stage, key_takeaway, takeaway_context
from mfc.metrics import MetricsInputs, evaluate_dashboard
from mfc.metrics._inputs import indicator
from mfc.metrics.stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH
from mfc.models import SeriesPoint, SourceStatus


@pytest.mark.parametrize(("score", "state", "expected"), [
    (30, NORMAL, "低于 60"), (61, WATCH, "60 的观察线"),
    (84, ELEVATED, "80 的升高线"), (96, STRESS, "95 的压力线"),
])
def test_fsi_current_mentions_measured_threshold(stamp, score, state, expected):
    headline = indicator("FSI", stamp.date(), SeriesPoint(stamp.date(), score, stamp), state=state)
    what, current = explain_metric(headline)
    assert 20 <= len(what) <= 42
    assert str(score) in current and expected in current


def test_cached_stale_and_unavailable_have_explicit_different_language(stamp):
    metric = indicator("DGS10", stamp.date(), SeriesPoint(stamp.date(), 4.2, stamp), state=NORMAL)
    _, cached = explain_metric(replace(metric, source_status=SourceStatus.CACHED))
    _, stale = explain_metric(replace(metric, source_status=SourceStatus.STALE,
                                      state=UNAVAILABLE, observation_date=stamp.date() - timedelta(days=9)))
    _, unavailable = explain_metric(indicator("DGS10", stamp.date(), None))
    assert "缓存" in cached and "4.2" in cached
    assert "鲜度不足" in stale and str(stamp.date() - timedelta(days=9)) in stale
    assert "暂不判断压力" in unavailable


def test_takeaway_suppresses_inference_when_lpi_is_stale(stamp):
    metrics = evaluate_dashboard(MetricsInputs(), as_of=stamp.date())
    lpi = replace(metrics.lpi, headline=replace(metrics.lpi.headline, source_status=SourceStatus.STALE))
    summary = key_takeaway(replace(metrics, lpi=lpi))
    assert "流动性背景过期，暂不作背景研判" in summary
    assert "流动性背景已过期，暂不作背景定调" in takeaway_context(replace(metrics, lpi=lpi))
    assert "暂无可评估项" in summary
    assert not any(word in summary for word in ("买入", "卖出", "一定上涨"))
    what, current = explain_stage(metrics.chain.stages[2])
    assert "准备金" in what and "无法判断" in current


@pytest.mark.parametrize("score,state,confirmed,expected", [
    (0, NORMAL, (), "当前暂无阶段确认，传导链处于正常状态。"),
    (1, WATCH, (1,), "已确认 1/5 个阶段，综合传导链等级为观察。"),
    (2, ELEVATED, (2,), "已确认 1/5 个阶段，综合传导链等级为升高。"),
    (3, STRESS, (2, 4), "已确认 2/5 个阶段，综合传导链等级为压力。"),
])
def test_fragility_summary_explains_the_stage_count_without_state_index(stamp, score, state, confirmed, expected):
    metric = indicator("fragility_chain", stamp.date(), SeriesPoint(stamp.date(), score, stamp),
                       state=state, details={"confirmed_stages": confirmed})
    assert explain_metric(metric)[1] == expected
    assert "读数" not in explain_metric(metric)[1]


def test_core_what_explanations_are_short_and_user_facing():
    assert all(20 <= len(sentence) <= 42 for sentence in WHAT_TO_WATCH.values())
    assert "准备金利率" in WHAT_TO_WATCH["funding_price"]
