from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from mfc.freshness import is_fresh
from mfc.models import SeriesPoint, TimeSeries

from ._inputs import SeriesMap, before, finite, indicator, most_recent, priority, spread
from .stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, Indicator, causal_percentile, rolling_median

IORB_START = date(2021, 7, 29)


def iorb_anchor(series: SeriesMap) -> TimeSeries | None:
    return priority(series.get("IORB"), before(series.get("IOER"), IORB_START))


def fsi_state(value: float):
    return STRESS if value >= 95 else ELEVATED if value >= 80 else WATCH if value >= 60 else NORMAL


@dataclass(frozen=True, slots=True)
class FsiResult:
    headline: Indicator
    components: dict[str, Indicator]
    history: tuple[SeriesPoint, ...]


def compute_fsi(series: SeriesMap, *, as_of: date, window: int = 1260, min_obs: int = 250) -> FsiResult:
    anchor, sofr = iorb_anchor(series), series.get("SOFR")
    repo = spread(sofr, anchor, as_of)
    interbank = spread(series.get("EFFR"), anchor, as_of)
    tail = spread(series.get("SOFR99"), sofr, as_of)
    histories = {}
    components = {}
    names = {
        "repo": ("回购融资利差", "Repo spread"),
        "interbank": ("银行间融资利差", "Interbank spread"),
        "tail": ("回购尾端融资利差", "Repo tail spread"),
    }
    for id, points, smooth in (("repo", repo, True), ("interbank", interbank, False), ("tail", tail, True)):
        values = [point.value for point in points.values()]
        if smooth:
            values = rolling_median(values, 5)
        ranks = causal_percentile(values, window=window, min_obs=min_obs)
        histories[id] = {day: replace(point, value=float(rank))
                         for (day, point), rank in zip(points.items(), ranks) if finite(rank) is not None}
        latest = most_recent(points)
        rank = finite(ranks[-1]) if len(ranks) else None
        components[id] = indicator(id, as_of, latest, names=names[id], unit="bp", percentile=rank,
                                   state=fsi_state(rank) if rank is not None else UNAVAILABLE,
                                   reason="融资利差历史分位" if rank is not None else "有效历史样本不足",
                                   details={"smoothed_bp": finite(values[-1]) if len(values) else None})
    history = []
    for day in sorted({day for rank in histories.values() for day in rank}):
        points = [rank[day] for rank in histories.values() if day in rank]
        if len(points) >= 2:
            history.append(SeriesPoint(day, mean(point.value for point in points),
                                       max(point.fetched_at for point in points)))
    point = history[-1] if history else None
    peers = sum(component.available for component in components.values())
    headline = indicator("FSI", as_of, point, names=("资金压力指数", "Funding Stress Index"),
                         age=5, unit="分", state=fsi_state(point.value) if point and peers >= 2 else UNAVAILABLE,
                         reason="至少两条同日融资利差分位的等权均值" if peers >= 2 else "可用融资利差不足两条",
                         details={"usable_components": peers})
    return FsiResult(headline, components, tuple(history))
