from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from math import sqrt

import numpy as np
import pandas as pd

from mfc.models import SourceStatus


class IndicatorState(StrEnum):
    NORMAL = "normal"
    WATCH = "watch"
    ELEVATED = "elevated"
    STRESS = "stress"
    CONTEXT = "context"
    UNAVAILABLE = "unavailable"

    @property
    def label_zh(self) -> str:
        return _STATE_DISPLAY[self][0]

    @property
    def color(self) -> str:
        return _STATE_DISPLAY[self][1]


NORMAL, WATCH, ELEVATED, STRESS, CONTEXT, UNAVAILABLE = IndicatorState
_STATE_DISPLAY = {
    NORMAL: ("正常", "green"), WATCH: ("观察", "yellow"), ELEVATED: ("升高", "orange"),
    STRESS: ("压力", "red"), CONTEXT: ("背景", "gray"), UNAVAILABLE: ("不可用", "gray"),
}
ACTIVE_STATES = (NORMAL, WATCH, ELEVATED, STRESS)


@dataclass(frozen=True, slots=True)
class Indicator:
    id: str
    name_zh: str
    name_en: str
    state: IndicatorState
    value: float | None
    observation_date: date | None
    reason: str
    unit: str = ""
    source_status: SourceStatus = SourceStatus.UNAVAILABLE
    fetched_at: datetime | None = None
    percentile: float | None = None
    zscore: float | None = None
    details: dict = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.state != UNAVAILABLE

    @property
    def stale(self) -> bool:
        return self.source_status == SourceStatus.STALE


def causal_percentile(values, *, window: int | None = None, min_obs: int = 1) -> np.ndarray:
    """Mid-rank 含当期，窗口按输入位置滚动，忽略非有限数值。"""
    if min_obs < 1 or (window is not None and window < 1):
        raise ValueError("历史窗口和最小样本数必须为正")
    data = np.asarray(values, dtype=float)
    output = np.full(len(data), np.nan)
    for i in np.flatnonzero(np.isfinite(data)):
        history = data[max(0, i + 1 - window) if window else 0:i + 1]
        history = history[np.isfinite(history)]
        if len(history) >= min_obs:
            output[i] = (np.count_nonzero(history < data[i])
                         + .5 * np.count_nonzero(history == data[i])) * 100 / len(history)
    return output


def trailing_change_zscore(values, *, change_step: int, z_window: int, min_obs: int) -> np.ndarray:
    """比较当期变动与前序变动，基准窗口不含当期。"""
    if min(change_step, z_window, min_obs) < 1:
        raise ValueError("统计窗口必须为正")
    data = pd.Series(values, dtype=float).replace([np.inf, -np.inf], np.nan)
    changes = data.diff(change_step)
    base = changes.shift().rolling(z_window, min_periods=min(min_obs, z_window))
    mean, std = base.mean(), base.std(ddof=0)
    delta = changes - mean
    zscore = (delta / std.where(std > 0)).mask((std == 0) & np.isclose(delta, 0), 0)
    if min_obs > z_window:
        zscore[:] = np.nan
    return zscore.to_numpy()


def rolling_median(values, window: int) -> np.ndarray:
    return pd.Series(values, dtype=float).rolling(window).median().to_numpy()


def moving_average(values, window: int) -> np.ndarray:
    return pd.Series(values, dtype=float).rolling(window).mean().to_numpy()


def realized_vol_bp(yield_pct_series, window: int = 20) -> np.ndarray:
    return (pd.Series(yield_pct_series, dtype=float).diff().rolling(window).std() * sqrt(252) * 100).to_numpy()


def section_badge_state(states) -> IndicatorState:
    states = tuple(states)
    directional = [state for state in states if state in ACTIVE_STATES]
    if not directional:
        return NORMAL if CONTEXT in states else UNAVAILABLE
    levels = [ACTIVE_STATES.index(state) for state in directional if state != NORMAL]
    cap = {0: 0, 1: 1, 2: 2}.get(len(levels), 3)
    return ACTIVE_STATES[min(max(levels, default=0), cap)]
