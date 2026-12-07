from datetime import timedelta
from math import sin

from mfc.metrics.stats import ELEVATED, WATCH
from mfc.metrics.what_changed import (
    ACCUMULATING, DashSnapshot, load_dash_snapshots, standard_weekly_moves, update_dash_state, what_changed,
)
from mfc.state_store import StateStore


def test_what_changed_reconstructs_fred_states_without_future(series_factory, metrics_day):
    old = metrics_day - timedelta(days=7)
    points = {old: 0, metrics_day: 1.1, metrics_day + timedelta(days=1): -50}
    result = what_changed({"NFCI": series_factory("NFCI", points)}, as_of=metrics_day)
    n = next(row for row in result.transitions if row.id == "NFCI")
    assert (n.from_state, n.to_state) == (WATCH, ELEVATED)
    assert n.previous_observation_date == old and n.observation_date == metrics_day
    assert result.chain_message == ACCUMULATING


def test_what_changed_emits_only_fresh_large_standardized_moves(series_factory, metrics_day):
    values = [100 + sin(i) for i in range(160)] + [120]
    series = {"DTWEXBGS": series_factory("DTWEXBGS", values),
              "DGS5": series_factory("DGS5", values, end=metrics_day - timedelta(days=12))}
    result = standard_weekly_moves(series, as_of=metrics_day)
    assert [row.id for row in result] == ["DTWEXBGS"]
    assert result[0].zscore >= 1.5


def test_what_changed_retains_45_days_and_picks_nearest_comparable_week(tmp_path, metrics_day):
    store = StateStore(tmp_path)
    for i in range(52):
        day = metrics_day - timedelta(days=i)
        update_dash_state(store, DashSnapshot(day, {"stage_1": "quiet", "stage_2": "partial"}))
    snaps = load_dash_snapshots(store)
    assert len(snaps) == 45 and snaps[0].as_of == metrics_day - timedelta(days=44)
    update_dash_state(store, DashSnapshot(metrics_day, {"stage_1": "confirmed"}))
    newest = load_dash_snapshots(store)[-1]
    assert newest.stages == {"stage_1": "confirmed", "stage_2": "partial"}
    result = what_changed({}, as_of=metrics_day, current_chain=newest, snapshots=snaps)
    assert result.chain_snapshot_date == metrics_day - timedelta(days=7)
    assert result.chain_changes == {"stage_1": ("quiet", "confirmed")}
    assert what_changed({}, as_of=metrics_day, current_chain=newest, snapshots=snaps[-5:]).chain_message == ACCUMULATING
