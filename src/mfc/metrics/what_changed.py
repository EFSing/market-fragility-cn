from dataclasses import dataclass
from datetime import date, timedelta

from mfc.sources.fred_catalog import CATALOG
from mfc.state_store import StateStore

from ._inputs import SeriesMap, dated, finite, indicator, most_recent
from .conditions import backstop_tools, balance_sheet, credit_conditions, funding_locus, rates_conditions
from .fragility_chain import ChainResult
from .fsi import compute_fsi
from .funding_pressure import reserves_to_gdp
from .stats import WATCH, Indicator, IndicatorState, trailing_change_zscore

ACCUMULATING = "正在累积历史对比样本"


@dataclass(frozen=True, slots=True)
class IndicatorTransition:
    id: str
    name_zh: str
    name_en: str
    from_state: IndicatorState
    to_state: IndicatorState
    previous_observation_date: date | None
    observation_date: date | None
    reason: str


@dataclass(frozen=True, slots=True)
class DashSnapshot:
    as_of: date
    stages: dict[str, str]


@dataclass(frozen=True, slots=True)
class RecentChanges:
    as_of: date
    comparison_date: date
    transitions: tuple[IndicatorTransition, ...]
    unusual_moves: tuple[Indicator, ...]
    chain_snapshot_date: date | None
    chain_changes: dict[str, tuple[str, str]]
    chain_message: str


def fred_indicator_states(series: SeriesMap, *, as_of: date) -> dict[str, Indicator]:
    items = {id: indicator(id, as_of, most_recent(dated(series.get(id), as_of)))
             for id, spec in CATALOG.items() if spec.provider == "FRED"}
    for section in (balance_sheet(series, as_of=as_of), backstop_tools(series, as_of=as_of),
                    credit_conditions(series, as_of=as_of), rates_conditions(series, as_of=as_of)):
        items.update(section.indicators)
    for id, metric in funding_locus(series, as_of=as_of).spreads.items():
        if id in items and id in series and metric.available:
            items[id] = metric
    items["FSI"] = compute_fsi(series, as_of=as_of).headline
    items["reserves_gdp"] = reserves_to_gdp(series.get("WRESBAL"), series.get("GDP"), as_of=as_of)
    return items


def standard_weekly_moves(series: SeriesMap, *, as_of: date) -> tuple[Indicator, ...]:
    items = []
    for id, spec in CATALOG.items():
        if spec.provider != "FRED" or spec.frequency == "Quarterly":
            continue
        points = dated(series.get(id), as_of)
        latest = most_recent(points)
        if latest is None:
            continue
        weekly = spec.frequency.startswith("Weekly")
        step = 1 if weekly else 7 if spec.frequency == "Daily, 7-Day" else 5
        window, min_obs = (156, 52) if weekly else (252, 100)
        data = [point.value for point in points.values()]
        if len(data) <= step:
            continue
        zscore = finite(trailing_change_zscore(data, change_step=step, z_window=window, min_obs=min_obs)[-1])
        if zscore is None or abs(zscore) < 1.5:
            continue
        observed = indicator(id, as_of, latest, state=WATCH, zscore=zscore,
                             reason="一周变动的绝对标准分 ≥1.5",
                             details={"weekly_change": data[-1] - data[-step - 1]})
        if observed.available:
            items.append(observed)
    return tuple(sorted(items, key=lambda row: (-abs(row.zscore), row.id)))


def snapshot_from_chain(chain: ChainResult) -> DashSnapshot:
    stages = {f"stage_{stage.index}": stage.status.value for stage in chain.stages if stage.known}
    if chain.state_known:
        stages["level"] = chain.headline.state.value
    return DashSnapshot(chain.as_of, stages)


def _snapshots(payload):
    rows = payload.get("snapshots", [])
    if not isinstance(rows, list):
        return {}
    result = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["as_of"])
            if isinstance(row["stages"], dict):
                stages = {key: val for key, val in row["stages"].items()
                          if val in ("normal", "watch", "elevated", "stress", "quiet", "partial", "confirmed")}
                if stages:
                    result[day] = DashSnapshot(day, stages)
        except (TypeError, ValueError, KeyError):
            continue
    return result


def load_dash_snapshots(store: StateStore) -> tuple[DashSnapshot, ...]:
    return tuple(item for _, item in sorted(_snapshots(store.read("dash-state")).items()))


def update_dash_state(store: StateStore, snapshot: DashSnapshot) -> None:
    if not snapshot.stages:
        return

    def update(payload):
        items = _snapshots(payload)
        same = items.get(snapshot.as_of)
        items[snapshot.as_of] = DashSnapshot(snapshot.as_of, {**(same.stages if same else {}), **snapshot.stages})
        cutoff = max(items) - timedelta(days=44)
        return {**payload, "snapshots": [{"as_of": day.isoformat(), "stages": item.stages}
                                        for day, item in sorted(items.items()) if day >= cutoff]}
    store.update("dash-state", update, {})


def what_changed(
    series: SeriesMap, *, as_of: date, current_chain: DashSnapshot | None = None,
    snapshots: tuple[DashSnapshot, ...] = (),
) -> RecentChanges:
    target = as_of - timedelta(days=7)
    current, prior = fred_indicator_states(series, as_of=as_of), fred_indicator_states(series, as_of=target)
    transitions = []
    for id in sorted(current.keys() & prior.keys()):
        old, new = prior[id], current[id]
        if old.state == new.state:
            continue
        transitions.append(IndicatorTransition(id, new.name_zh, new.name_en, old.state, new.state,
                                              old.observation_date, new.observation_date, new.reason))
    comparable = [item for item in snapshots if 5 <= (as_of - item.as_of).days <= 10
                  and current_chain and item.stages.keys() & current_chain.stages.keys()]
    baseline = min(comparable, key=lambda item: (abs((item.as_of - target).days), item.as_of), default=None)
    changes = {}
    if baseline:
        changes = {id: (baseline.stages[id], current_chain.stages[id])
                   for id in sorted(baseline.stages.keys() & current_chain.stages.keys())
                   if baseline.stages[id] != current_chain.stages[id]}
    message = ACCUMULATING if baseline is None else "有已确认阶段变化" if changes else "可比阶段状态未变"
    return RecentChanges(as_of, target, tuple(transitions), standard_weekly_moves(series, as_of=as_of),
                         baseline.as_of if baseline else None, changes, message)
