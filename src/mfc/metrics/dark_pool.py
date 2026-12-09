"""计算暗池承接与标普做市商日频 Gamma 对照。"""
from dataclasses import dataclass, replace
from datetime import date
from statistics import fmean, pstdev

from mfc.models import SeriesPoint, SourceStatus
from mfc.sources.squeezemetrics import DIX_MAX_AGE_DAYS, DixObservation

from ._inputs import indicator
from .stats import CONTEXT, ELEVATED, NORMAL, WATCH, Indicator, causal_percentile

HISTORY_WINDOW = 756
MIN_OBSERVATIONS = 60
DIX_NAMES = "暗池买入指数（DIX）", "Dark Pool Index (SqueezeMetrics)"
GEX_NAMES = "标普日频做市商 Gamma", "SqueezeMetrics SPX GEX"


@dataclass(frozen=True, slots=True)
class DarkPoolMetrics:
    dix: Indicator
    sm_gex: Indicator


def _mean(values: list[float], size: int) -> float | None:
    return fmean(values[-size:]) if len(values) >= size else None


def _distribution(values: list[float]) -> tuple[float | None, float | None]:
    history = values[-HISTORY_WINDOW:]
    if len(history) < MIN_OBSERVATIONS:
        return None, None
    rank = causal_percentile(history, min_obs=MIN_OBSERVATIONS)[-1]
    deviation = pstdev(history)
    return rank, (history[-1] - fmean(history)) / deviation if deviation else 0.0


def _regime(dix_pct: float):
    if dix_pct >= 45.0:
        return NORMAL, "暗池强承接"
    if dix_pct >= 40.0:
        return NORMAL, "中性承接"
    if dix_pct >= 38.0:
        return WATCH, "承接偏弱"
    return ELEVATED, "承接疲弱"


def compute_dark_pool(history: tuple[DixObservation, ...], *, as_of: date, cached: bool = False) -> DarkPoolMetrics:
    rows = [row for row in history if row.observation_date <= as_of]
    if not rows:
        return DarkPoolMetrics(
            indicator("DIX", as_of, None, names=DIX_NAMES, unit="%"),
            indicator("SM_GEX", as_of, None, names=GEX_NAMES, unit="十亿美元"),
        )
    latest = rows[-1]
    dix = [row.dix_pct for row in rows]
    gex = [row.gex_bn for row in rows]
    dix_state, regime = _regime(latest.dix_pct)

    def card(id, values, state, reason, names, unit, details):
        rank, zscore = _distribution(values)
        point = SeriesPoint(latest.observation_date, values[-1], latest.fetched_at)
        item = indicator(id, as_of, point, state=state, reason=reason, names=names, unit=unit,
                         age=DIX_MAX_AGE_DAYS, percentile=rank, zscore=zscore, details=details)
        if item.source_status == SourceStatus.STALE:
            return replace(item, state=state)
        return replace(item, source_status=SourceStatus.CACHED) if cached else item

    return DarkPoolMetrics(
        card("DIX", dix, dix_state, regime, DIX_NAMES, "%", {
            "ma_5": _mean(dix, 5), "ma_20": _mean(dix, 20),
            "change_5d_pp": dix[-1] - dix[-6] if len(dix) > 5 else None,
            "spx_close": latest.spx, "regime_zh": regime,
        }),
        card("SM_GEX", gex, CONTEXT, "日频 Gamma 对照", GEX_NAMES, "十亿美元", {
            "ma_5_bn": _mean(gex, 5), "negative_regime": latest.gex_bn < 0,
        }),
    )
