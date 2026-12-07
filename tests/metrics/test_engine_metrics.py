from mfc.metrics import MetricsInputs, evaluate_dashboard
from mfc.metrics.stats import ELEVATED, UNAVAILABLE
from mfc.sources.fed_official import BUNDLED_FOMC


def test_dashboard_entrypoint_is_state_free_and_carries_all_sections(series_factory, bars_factory, metrics_day, tmp_path):
    fred = {"IORB": series_factory("IORB", [4] * 420), "EFFR": series_factory("EFFR", [4] * 420),
            "SOFR": series_factory("SOFR", [4.06] * 420), "SOFR99": series_factory("SOFR99", [4.1] * 420),
            "DGS10": series_factory("DGS10", [4] * 260)}
    market = {"^VIX": bars_factory([17] * 60, step=7), "^GSPC": bars_factory([6500] * 60, step=7)}
    result = evaluate_dashboard(MetricsInputs(fred=fred, market=market, fomc=BUNDLED_FOMC), as_of=metrics_day)
    assert result.fsi.headline.available and result.lpi.headline.available
    assert len(result.tail_returns) == 16 and len(result.chain.stages) == 5
    assert result.chain.headline.state == ELEVATED
    assert result.positions == {} and result.recovery.evaluable == 0
    assert all(reading.metric.state == UNAVAILABLE for reading in result.dealer_gex.values())
    assert not list(tmp_path.iterdir())


def test_latest_nyfed_and_prates_observations_override_fred_across_engine(series_factory, metrics_day, monkeypatch):
    from datetime import timedelta
    import mfc.metrics.engine as engine

    yesterday = metrics_day - timedelta(days=1)
    observed = engine.what_changed
    supplied = []
    def capture(series, **kwargs):
        supplied.append(series)
        return observed(series, **kwargs)
    monkeypatch.setattr(engine, "what_changed", capture)
    fred = {"SOFR": series_factory("SOFR", [3.95] * 420, end=yesterday),
            "SOFR99": series_factory("SOFR99", [4] * 420, end=yesterday),
            "IORB": series_factory("IORB", [4] * 420), "EFFR": series_factory("EFFR", [4] * 420)}
    nyfed = {"SOFR": series_factory("SOFR", [4.2] * 7), "SOFR99": series_factory("SOFR99", [4.25] * 7)}
    result = evaluate_dashboard(MetricsInputs(fred=fred, nyfed=nyfed,
                                              fed_iorb=series_factory("IORB", [4.1, 4.1])), as_of=metrics_day)
    assert supplied[0]["SOFR"].points[-2].value == 4.2
    assert supplied[0]["SOFR"].latest.observation_date == metrics_day
    assert result.fsi.components["repo"].value == result.funding.price.metric.details["raw_bp"] == 10
    assert result.locus.spreads["SOFR"].value == 10
    assert result.fsi.components["tail"].value == 5
