from dataclasses import replace
from datetime import timedelta

from mfc.metrics._inputs import indicator
from mfc.metrics.amplifiers import market_tape, recovery_signals
from mfc.metrics.conditions import backstop_tools, credit_conditions, funding_locus, rates_conditions
from mfc.metrics.fragility_chain import SignalState, StageStatus, compute_fragility_chain, update_chain_state
from mfc.metrics.fsi import compute_fsi
from mfc.metrics.funding_pressure import compute_funding_pressure
from mfc.metrics.lpi import LpiBand, compute_lpi
from mfc.metrics.stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH
from mfc.models import SeriesPoint, SourceStatus
from mfc.sources.cboe import VixTermPoint
from mfc.state_store import StateStore


def _input(day, stamp, **overrides):
    inputs = {
        "as_of": day, "lpi": compute_lpi({}, (), (), as_of=day), "fsi": compute_fsi({}, as_of=day),
        "funding": compute_funding_pressure({}, as_of=day), "funding_locus": funding_locus({}, as_of=day),
        "backstops": backstop_tools({}, as_of=day), "credit": credit_conditions({}, as_of=day),
        "rates": rates_conditions({}, as_of=day), "recovery": recovery_signals((), {}, None, {}, as_of=day),
        "tape": market_tape({}, as_of=day), "basis": indicator("basis_trade", day, None),
    }
    return {**inputs, **overrides}


def test_stage_two_effr_hard_trigger_confirms_and_stale_is_unknown(series_factory, metrics_day, stamp):
    series = {"EFFR": series_factory("EFFR", [4] * 21), "IORB": series_factory("IORB", [4] * 21)}
    inputs = _input(metrics_day, stamp, funding_locus=funding_locus(series, as_of=metrics_day))
    result = compute_fragility_chain(**inputs)
    assert result.stages[2].status == StageStatus.CONFIRMED
    assert result.stages[2].hard_triggers[0].state == SignalState.ON
    assert result.stages[2].on_count == 1
    assert result.headline.state == ELEVATED
    future = metrics_day + timedelta(days=14)
    stale = compute_fragility_chain(**_input(future, stamp, funding_locus=funding_locus(series, as_of=future)))
    assert stale.stages[2].hard_triggers[0].state == SignalState.UNAVAILABLE
    assert stale.headline.state == UNAVAILABLE


def test_stage_two_srf_hard_trigger_is_strictly_above_one(series_factory, metrics_day, stamp):
    inputs = _input(metrics_day, stamp)
    for value, expected in ((1, StageStatus.PARTIAL), (1.01, StageStatus.CONFIRMED)):
        srf = series_factory("RPONTSYD", [0] * 250 + [value])
        inputs["backstops"] = backstop_tools({"RPONTSYD": srf}, as_of=metrics_day)
        result = compute_fragility_chain(**inputs)
        assert result.stages[2].status == expected


def test_two_major_stages_produce_stress_and_preserve_unknown_votes(series_factory, bars_factory, metrics_day, stamp):
    series = {"EFFR": series_factory("EFFR", [4] * 21), "IORB": series_factory("IORB", [4] * 21)}
    spy = bars_factory([110] * 20 + [100])
    spy = (*spy[:-1], replace(spy[-1], volume=160))
    recovery = recovery_signals((VixTermPoint(metrics_day, stamp, 24, 20, None, "Cboe"),), {},
                                None, {}, as_of=metrics_day)
    result = compute_fragility_chain(**_input(
        metrics_day, stamp, funding_locus=funding_locus(series, as_of=metrics_day),
        recovery=recovery, tape=market_tape({"SPY": spy}, as_of=metrics_day),
    ))
    assert result.headline.state == STRESS and result.state_known
    assert result.stages[4].status == StageStatus.CONFIRMED
    assert result.stages[4].evaluable_count == 2


def test_backdrop_promotion_and_repo_requires_two_rules(metrics_day, stamp):
    inputs = _input(metrics_day, stamp)
    lpi = indicator("LPI", metrics_day, SeriesPoint(metrics_day, 60, stamp), state=ELEVATED)
    basis = indicator("basis", metrics_day, SeriesPoint(metrics_day, 80, stamp), state=WATCH)
    inputs["lpi"] = replace(inputs["lpi"], headline=lpi, band=LpiBand.ELEVATED)
    inputs["basis"] = basis
    result = compute_fragility_chain(**inputs)
    assert result.stages[0].status == StageStatus.CONFIRMED and result.headline.state == WATCH
    tail = indicator("tail", metrics_day, SeriesPoint(metrics_day, 4, stamp), percentile=90, state=WATCH)
    inputs["fsi"] = replace(inputs["fsi"], components={"tail": tail})
    price = replace(inputs["funding"].price, metric=replace(tail, details={"median_5_bp": 3}))
    inputs["funding"] = replace(inputs["funding"], price=price)
    result = compute_fragility_chain(**inputs)
    assert result.stages[1].status == StageStatus.CONFIRMED and result.headline.state == ELEVATED


def test_chain_log_tracks_only_effective_known_changes(tmp_path, metrics_day, stamp):
    store = StateStore(tmp_path)
    source = _input(metrics_day, stamp)
    blank = compute_fragility_chain(**source)
    update_chain_state(store, blank, source["fsi"])
    assert not store.path("chain-state").exists()
    known = tuple(replace(stage, known=True) for stage in blank.stages)
    point = SeriesPoint(metrics_day, 0, stamp)
    baseline = replace(blank, state_known=True, stages=known,
                       headline=indicator("chain", metrics_day, point, state=NORMAL))
    fsi = replace(source["fsi"], headline=indicator("FSI", metrics_day, point, state=NORMAL))
    first = update_chain_state(store, baseline, fsi)
    assert first["events"] == []
    day2 = metrics_day + timedelta(days=1)
    affected = replace(known[1], status=StageStatus.CONFIRMED)
    changed = replace(baseline, as_of=day2, stages=(known[0], affected, *known[2:]),
                      headline=replace(baseline.headline, state=WATCH))
    second = update_chain_state(store, changed, source["fsi"])
    assert second["events"] == [{"date": day2.isoformat(), "changes": {
        "stage_1": {"from": "quiet", "to": "confirmed"}, "level": {"from": "normal", "to": "watch"},
    }}]
    assert second["known"]["fsi"] == "normal"
    assert update_chain_state(store, changed, fsi)["events"] == second["events"]
    assert update_chain_state(store, baseline, fsi) == second
