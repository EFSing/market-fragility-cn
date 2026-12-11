from datetime import date, timedelta
from math import sin

import pytest

from mfc.metrics.conditions import backstop_tools, balance_sheet, credit_conditions, funding_locus, rates_conditions
from mfc.metrics.stats import CONTEXT, ELEVATED, STRESS, UNAVAILABLE, WATCH


@pytest.mark.parametrize("secured,effr,locus", [(4, 0, "broad"), (4, -1, "secured"),
                                                 (0, 0, "unsecured"), (0, -1, "calm")])
def test_funding_locus_matrix_and_anchoring(series_factory, metrics_day, secured, effr, locus):
    series = {"IORB": series_factory("IORB", [4] * 23)}
    for id in ("SOFR", "BGCR", "TGCRRATE", "OBFR", "EFFR"):
        series[id] = series_factory(id, [4 + (effr if id == "EFFR" else secured) / 100] * 23)
    result = funding_locus(series, as_of=metrics_day)
    assert result.locus == locus
    assert result.spreads["EFFR"].value == effr
    if effr == -1:
        assert result.spreads["EFFR"].state == WATCH


def test_unsecured_locus_uses_twenty_observation_change(series_factory, metrics_day):
    series = {id: series_factory(id, [4] * 21) for id in ("SOFR", "BGCR", "TGCRRATE", "IORB")}
    series["EFFR"] = series_factory("EFFR", [3.96] * 20 + [3.98])
    result = funding_locus(series, as_of=metrics_day)
    assert result.locus == "unsecured" and result.spreads["EFFR"].details["change_20_bp"] == 2


def test_backstop_thresholds_and_20_1_day_amount(series_factory, metrics_day):
    series = {
        "RPONTSYD": series_factory("RPONTSYD", [0] * 250 + [1]),
        "SWPT": series_factory("SWPT", [1] * 52 + [4.9], step=7),
        "H41RESPPALGTRFNWW": series_factory("H41RESPPALGTRFNWW", [0] * 52 + [1], step=7),
        "WLCFLPCL": series_factory("WLCFLPCL", [0] * 52 + [2], step=7),
        "WLRRAFOIAL": series_factory("WLRRAFOIAL", [999]),
    }
    result = backstop_tools(series, as_of=metrics_day).indicators
    assert result["active_backstops"].value == 2
    assert result["RPONTSYD"].details["seven_day_bn"] == 1
    assert result["WLCFLPCL"].state == WATCH
    assert result["WLRRAFOIAL"].state == CONTEXT


def test_net_liquidity_weekly_alignment_does_not_advance_tail(series_factory, metrics_day):
    first = metrics_day - timedelta(weeks=2)
    days = [first, first + timedelta(days=7), metrics_day]
    series = {"WALCL": series_factory("WALCL", {days[0]: 7000, days[1]: 7010, days[2]: 7020}),
              "WTREGEN": series_factory("WTREGEN", {days[0]: 800, days[1]: 802, days[2]: 805}),
              "RRPONTSYD": series_factory("RRPONTSYD", {days[0]: 100, days[1] - timedelta(days=1): 90,
                                                      days[2] - timedelta(days=1): 80}),
              "WSHOBL": series_factory("WSHOBL", {date(2025, 12, 10): 200, days[1]: 250, days[2]: 260})}
    official = {"WALCL": series_factory("WALCL", {days[1]: 7011})}
    metrics = balance_sheet(series, as_of=metrics_day, h41=official).indicators
    net = metrics["net_liquidity"]
    assert net.observation_date == days[1] and net.value == 6119
    assert net.details["contributions_bn"] == {"assets": 11, "tga": -2, "on_rrp": 10}
    assert net.details["change_1w_bn"] == 19
    assert net.details["history"][-1].input_dates[-1] == days[1] - timedelta(days=1)
    assert metrics["RMP"].details["weekly_pace_bn"] > 0


def test_credit_joint_percentile_zscore_and_units(series_factory, metrics_day):
    values = [300 + 10 * sin(i / 4) for i in range(300)] + [450]
    series = {"BAMLH0A0HYM2": series_factory("BAMLH0A0HYM2", values),
              "BAMLC0A0CM": series_factory("BAMLC0A0CM", [100] * len(values)),
              "DCPF3M": series_factory("DCPF3M", [4.2]), "DTB3": series_factory("DTB3", [4.1]),
              "NFCI": series_factory("NFCI", [1]), "ANFCI": series_factory("ANFCI", [0])}
    metrics = credit_conditions(series, as_of=metrics_day).indicators
    assert metrics["BAMLH0A0HYM2"].state == metrics["HY_IG"].state == STRESS
    assert metrics["HY_IG"].value == 350
    assert metrics["CP_TBILL"].value == 10 and metrics["CP_TBILL"].state == UNAVAILABLE
    assert metrics["NFCI"].state == ELEVATED and metrics["ANFCI"].state == WATCH


@pytest.mark.parametrize("id", ["BAMLC0A0CMEY", "BAMLH0A0HYM2EY", "BAMLH0A3HYCEY"])
def test_effective_yield_matches_causal_oas_grading_in_percent(id, series_factory, metrics_day):
    values = [5 + .15 * sin(i / 7) for i in range(820)] + [7]
    later = metrics_day + timedelta(days=1)
    history = series_factory(id, values + [100], end=later)
    oas = series_factory("BAMLC0A0CM", [v * 100 for v in values])
    cards = credit_conditions({id: history, oas.id: oas}, as_of=metrics_day).indicators
    yield_card, spread = cards[id], cards[oas.id]
    assert yield_card.value == 7 and yield_card.unit == "%" and yield_card.observation_date == metrics_day
    assert yield_card.state == spread.state == STRESS
    assert yield_card.percentile == spread.percentile and yield_card.zscore == pytest.approx(spread.zscore)


def test_rates_ranks_zscores_and_both_realized_volumes(series_factory, metrics_day):
    values = [4 + .1 * sin(i / 4) for i in range(300)] + [4.6]
    readings = rates_conditions({id: series_factory(id, values) for id in ("DGS2", "DGS10", "DGS30")},
                                as_of=metrics_day).indicators
    assert readings["DGS30"].state == ELEVATED
    assert readings["DGS2_VOL"].unit == "bp" and readings["DGS10_VOL"].value > 100
    assert readings["DGS10_VOL"].percentile > 80
