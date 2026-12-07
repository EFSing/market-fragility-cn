from datetime import date, timedelta

import pytest

from mfc.metrics.calendar import calendar_noise_dates
from mfc.metrics.funding_pressure import LegStatus, compute_funding_pressure, funding_price, repo_acceptance, reserves_to_gdp
from mfc.metrics.stats import ELEVATED, NORMAL, UNAVAILABLE, WATCH


def test_calendar_noise_month_quarter_tax_and_settlement():
    dates = (date(2026, 6, 15), date(2026, 6, 30), date(2026, 10, 30), date(2027, 12, 16),
             date(2028, 4, 17), date(2026, 6, 16))
    marks = calendar_noise_dates(dates, {date(2026, 6, 16): 30_000_000_000})
    assert marks[date(2026, 6, 30)] == ("月末", "季末")
    assert marks[date(2026, 10, 30)] == ("月末",)
    assert marks[date(2026, 6, 15)] == ("企业预缴税",)
    assert marks[date(2028, 4, 17)] == ("企业预缴税",)
    assert marks[date(2026, 6, 16)] == ("大额国债结算",)


def test_funding_price_excludes_calendar_outlier_and_retains_reference(series_factory, auction_factory):
    day = date(2026, 6, 30)
    dates = [date(2026, 6, n) for n in (22, 23, 24, 25, 26, 29, 30)]
    sofr = dict(zip(dates, (4.03, 4.03, 5.99, 4.03, 4.03, 4.03, 9), strict=True))
    rows = (auction_factory("SETTLE", dates[2]),)
    feeds = {"SOFR": series_factory("SOFR", sofr), "IORB": series_factory("IORB", dict.fromkeys(dates, 4))}
    leg, noise = funding_price(feeds, as_of=day, auctions=rows)
    assert leg.status == LegStatus.ACTIVE and leg.metric.value == 3
    assert leg.metric.observation_date == dates[-2]
    assert leg.metric.details["reference_band"] == WATCH
    assert noise[dates[2]] == ("大额国债结算",)


def test_balance_legs_require_level_and_real_four_week_change(series_factory, metrics_day):
    series = {
        "WRESBAL": series_factory("WRESBAL", [3010, 2990, 2980, 2930, 2890], step=7),
        "WTREGEN": series_factory("WTREGEN", [900, 905, 908, 910, 920], step=7),
    }
    feed = compute_funding_pressure(series, as_of=metrics_day)
    assert feed.reserves.status == LegStatus.ELEVATED and feed.reserves.metric.details["weekly_pace_bn"] == -30
    assert feed.tga.status == LegStatus.APPROACHING
    assert feed.active_count == 1 and feed.incomplete_data
    short = {"WRESBAL": series_factory("WRESBAL", [2800, 2700], step=7)}
    incomplete = compute_funding_pressure(short, as_of=metrics_day)
    assert incomplete.reserves.status == LegStatus.INCOMPLETE and incomplete.active_count == 0


def test_tga_dts_tail_uses_daily_only_if_weekly_stale_and_never_future(series_factory, metrics_day):
    weekly = series_factory("WTREGEN", {metrics_day - timedelta(days=28): 880,
                                       metrics_day - timedelta(days=21): 890,
                                       metrics_day + timedelta(days=7): 2000})
    daily = series_factory("TGA_DTS", [980, 990, 1000], unit="十亿美元")
    feed = compute_funding_pressure({"WTREGEN": weekly}, as_of=metrics_day, dts=daily)
    assert feed.tga.mixed_cadence and feed.tga.status == LegStatus.ELEVATED
    assert feed.tga.metric.details["change_4w_bn"] == 120
    assert feed.tga.metric.details["change_1w_bn"] is None


@pytest.mark.parametrize("reserve,unit", [(3000, "十亿美元"), (3_000_000, "百万美元"), (3, "万亿美元")])
def test_reserves_to_gdp_accepts_consistent_physical_units(series_factory, metrics_day, reserve, unit):
    reserve = series_factory("WRESBAL", [reserve, reserve], step=7, unit=unit)
    gdp = series_factory("GDP", {date(2026, 7, 1): 28000, date(2026, 10, 1): 50000})
    metric = reserves_to_gdp(reserve, gdp, as_of=metrics_day)
    assert metric.value == pytest.approx(100 * 3000 / 28000)
    assert metric.state == UNAVAILABLE


@pytest.mark.parametrize("ranks,state", [((55, 60), NORMAL), ((15, 19), WATCH),
                                        ((8, 9), ELEVATED), ((18, 35), NORMAL),
                                        ((float("nan"), 8), UNAVAILABLE)])
def test_reserve_ratio_uses_two_consecutive_percentiles(series_factory, metrics_day, monkeypatch, ranks, state):
    import numpy as np

    def percentile(values, *, window, min_obs):
        assert (window, min_obs) == (156, 52)
        assert list(values)[-2:] == [12, 12]
        return np.asarray(ranks)

    monkeypatch.setattr("mfc.metrics.funding_pressure.causal_percentile", percentile)
    reserves = series_factory("WRESBAL", [3360, 3360], step=7)
    gdp = series_factory("GDP", {date(2026, 7, 1): 28000})
    result = reserves_to_gdp(reserves, gdp, as_of=metrics_day)
    assert result.value == 12 and result.state == state


@pytest.mark.parametrize("spreads", [(4.04, 4.04, 4.04, 4.01, 4.04),
                                     (4.04, 4.04, 4.02, 4.04, 4.02)])
def test_one_funding_price_threshold_is_approaching(series_factory, spreads):
    day = date(2026, 12, 9)
    days = tuple(date(2026, 12, item) for item in (1, 2, 3, 4, 7, 8, 9))
    # 连续三次达标时必然抬高五次中位数，真实序列可出现只有中位数达标。
    sources = {"SOFR": series_factory("SOFR", dict(zip(days[-5:], spreads, strict=True))),
               "IORB": series_factory("IORB", dict.fromkeys(days, 4))}
    result, _ = funding_price(sources, as_of=day)
    assert result.status == LegStatus.APPROACHING and not result.active


def test_repo_acceptance_aggregates_only_last_seven_calendar_days(series_factory, metrics_day):
    obs = {metrics_day - timedelta(days=7): 500, metrics_day - timedelta(days=6): 1, metrics_day: 2}
    metric = repo_acceptance(series_factory("NYFED_REPO", obs, unit="$B"), as_of=metrics_day)
    assert metric.state == WATCH and metric.details["seven_day_bn"] == 3
    assert repo_acceptance(series_factory("NYFED_REPO", obs, unit="$B"),
                           as_of=metrics_day + timedelta(days=6)).stale
