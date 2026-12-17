from copy import deepcopy
from datetime import UTC, date, datetime

from bs4 import BeautifulSoup
import pytest

from mfc.ai_summary import build_summary_snapshot
from mfc.freshness import assess_market_lag
from mfc.models import SourceHealthRecord, SourceStatus
from mfc.pipeline import build_fixture_inputs, run_build
from mfc.render import render_dashboard_html
from mfc.render.html import _lag_badge
from mfc.sources.fred_catalog import CATALOG
from mfc.view_model import _health_table


@pytest.fixture(scope="module")
def fixture_build(tmp_path_factory):
    root = tmp_path_factory.mktemp("freshness")
    stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
    inputs = build_fixture_inputs(stamp.date())
    return run_build(root / "index.html", root / "data", fixture=True, save_state=False,
                     as_of=stamp.date(), inputs=inputs)


def test_t_plus_1_midweek_is_pending_not_warn():
    res = assess_market_lag(date(2026, 12, 15), date(2026, 12, 16), cadence="t_plus_1")
    assert res.lag_calendar_days == 1
    assert res.lag_business_days == 1
    assert res.lagging_market_close is True
    assert res.freshness_tier == "pending"
    assert res.lag_calendar_noise_skipped is False

    html = _lag_badge({
        "observation_date": "2026-12-15",
        "lag_calendar_days": res.lag_calendar_days,
        "lag_business_days": res.lag_business_days,
        "lagging_market_close": res.lagging_market_close,
        "freshness_tier": res.freshness_tier,
        "freshness_cadence": res.freshness_cadence,
        "lag_calendar_noise_skipped": res.lag_calendar_noise_skipped,
    })
    assert "is-pending" in html
    assert "is-warn" not in html
    assert "T-1 口径·待官源" in html
    assert "2026-12-15" in html


def test_t_plus_1_monday_across_weekend_is_pending():
    # 周五 2026-12-11 vs 周一 2026-12-14：日历差 3 天，交易日差 1 天
    res = assess_market_lag(date(2026, 12, 11), date(2026, 12, 14), cadence="t_plus_1")
    assert res.lag_calendar_days == 3
    assert res.lag_business_days == 1
    assert res.lagging_market_close is True
    assert res.freshness_tier == "pending"


def test_t_plus_1_across_us_holidays_is_pending():
    # 耶稣受难日（2026-04-03）：周四 2026-04-02 vs 周一 2026-04-06
    good_friday = assess_market_lag(date(2026, 4, 2), date(2026, 4, 6), cadence="t_plus_1")
    assert good_friday.lag_calendar_days == 4
    assert good_friday.lag_business_days == 1
    assert good_friday.freshness_tier == "pending"

    # 劳动节（2026-09-07）：周五 2026-09-04 vs 周二 2026-09-08
    labor_day = assess_market_lag(date(2026, 9, 4), date(2026, 9, 8), cadence="t_plus_1")
    assert labor_day.lag_calendar_days == 4
    assert labor_day.lag_business_days == 1
    assert labor_day.freshness_tier == "pending"

    # 哥伦布日（2026-10-12，美股开盘但联邦假日）：周五 2026-10-09 vs 周一 2026-10-12 / 周二 2026-10-13
    columbus_mon = assess_market_lag(date(2026, 10, 9), date(2026, 10, 12), cadence="t_plus_1")
    columbus_tue = assess_market_lag(date(2026, 10, 9), date(2026, 10, 13), cadence="t_plus_1")
    assert columbus_mon.freshness_tier == "pending"
    assert columbus_tue.freshness_tier == "pending"


def test_sofr_spread_calendar_noise_exclusion_not_warn():
    # 2026-12-15 为 12 月 15 日企业预缴税日历噪点日：观测日 2026-12-14 vs 收盘日 2026-12-16
    tax_day = assess_market_lag(
        date(2026, 12, 14), date(2026, 12, 16),
        cadence="t_plus_1", exclude_calendar_noise=True,
    )
    assert tax_day.lag_calendar_days == 2
    assert tax_day.lag_business_days == 1
    assert tax_day.lag_calendar_noise_skipped is True
    assert tax_day.freshness_tier == "pending"

    badge = _lag_badge({
        "observation_date": "2026-12-14",
        "lag_calendar_days": tax_day.lag_calendar_days,
        "lag_business_days": tax_day.lag_business_days,
        "lagging_market_close": tax_day.lagging_market_close,
        "freshness_tier": tax_day.freshness_tier,
        "freshness_cadence": tax_day.freshness_cadence,
        "lag_calendar_noise_skipped": tax_day.lag_calendar_noise_skipped,
    })
    assert "is-pending" in badge
    assert "is-warn" not in badge
    assert "避日历日·T-1" in badge

    # 月末（2026-11-30 周一）剔除：观测日 2026-11-27 vs 收盘日 2026-12-01
    month_end = assess_market_lag(
        date(2026, 11, 27), date(2026, 12, 1),
        cadence="t_plus_1", exclude_calendar_noise=True,
    )
    assert month_end.lag_calendar_noise_skipped is True
    assert month_end.freshness_tier == "pending"

    # 若除去日历噪点后仍落后 >= 2 个常规交易日（2026-12-11 vs 2026-12-16），应亮黄警告
    truly_stale = assess_market_lag(
        date(2026, 12, 11), date(2026, 12, 16),
        cadence="t_plus_1", exclude_calendar_noise=True,
    )
    assert truly_stale.lag_business_days == 2
    assert truly_stale.freshness_tier == "warn"


def test_genuine_abnormal_lag_keeps_warn():
    # T+1 官方源落后 2 个交易日（无日历噪点剔除）→ 黄色 warn
    t1_stale = assess_market_lag(date(2026, 12, 14), date(2026, 12, 16), cadence="t_plus_1")
    assert t1_stale.lag_business_days == 2
    assert t1_stale.freshness_tier == "warn"

    # 同日行情源落后 1 个交易日 → 黄色 warn
    same_day_lag = assess_market_lag(date(2026, 12, 15), date(2026, 12, 16), cadence="same_day")
    assert same_day_lag.lag_calendar_days == 1
    assert same_day_lag.lag_business_days == 1
    assert same_day_lag.freshness_tier == "warn"

    badge = _lag_badge({
        "observation_date": "2026-12-15",
        "lag_calendar_days": same_day_lag.lag_calendar_days,
        "lag_business_days": same_day_lag.lag_business_days,
        "lagging_market_close": same_day_lag.lagging_market_close,
        "freshness_tier": same_day_lag.freshness_tier,
        "freshness_cadence": same_day_lag.freshness_cadence,
        "lag_calendar_noise_skipped": False,
    })
    assert "is-warn" in badge
    assert "前日读数·待补验" in badge


def test_batch_lagged_fred_series_and_health_table_classification():
    assert CATALOG["DTWEXBGS"].batch_lagged is True
    assert CATALOG["THREEFYTP10"].batch_lagged is True
    assert CATALOG["BAMLH0A0HYM2"].batch_lagged is False

    now = datetime(2026, 12, 17, 2, 0, tzinfo=UTC)
    close = date(2026, 12, 16)

    def rec(source, obs, freq="Daily"):
        return SourceHealthRecord(source, SourceStatus.LIVE, obs, now, now, freq, (close - obs).days)

    health = {
        "fred:DTWEXBGS": rec("fred:DTWEXBGS", date(2026, 12, 11)),
        "fred:THREEFYTP10": rec("fred:THREEFYTP10", date(2026, 12, 11)),
        "fred:SOFR": rec("fred:SOFR", date(2026, 12, 15)),
        "fred:BAMLH0A0HYM2": rec("fred:BAMLH0A0HYM2", date(2026, 12, 14)),
        "nyfed:SOFR": rec("nyfed:SOFR", date(2026, 12, 15)),
        "treasury:dts": rec("treasury:dts", date(2026, 12, 15)),
        "ssga:spy": rec("ssga:spy", date(2026, 12, 15), "Daily, Close"),
        "cboe:VIX": rec("cboe:VIX", date(2026, 12, 15), "Daily, Close"),
        "cboe:VIX3M": rec("cboe:VIX3M", date(2026, 12, 15), "Daily, Close"),
        "cboe:term_structure": rec("cboe:term_structure", date(2026, 12, 16), "Daily, Close"),
        "yahoo:price:HYG": rec("yahoo:price:HYG", date(2026, 12, 15)),
        "squeezemetrics:DIX": rec("squeezemetrics:DIX", date(2026, 12, 15), "日频"),
    }
    table = _health_table(health, close)
    rows = {row["id"]: row for row in table["rows"]}

    # 层级 0：周频/批量滞后源与同日源不挂滞后标签
    for key in ("fred:DTWEXBGS", "fred:THREEFYTP10"):
        assert rows[key]["freshness_tier"] == "normal"
        assert rows[key]["lagging_market_close"] is False
        assert rows[key]["lag_calendar_days"] is None
    assert rows["cboe:term_structure"]["freshness_tier"] == "normal"
    assert rows["cboe:term_structure"]["lagging_market_close"] is False

    # 层级 1：官方/机构 T+1 源落后 1 个交易日 → 中性灰 pending
    for key in ("fred:SOFR", "nyfed:SOFR", "treasury:dts", "ssga:spy", "cboe:VIX"):
        assert rows[key]["freshness_tier"] == "pending"
        assert rows[key]["lagging_market_close"] is True

    # 层级 2：T+1 源落后 >= 2 个交易日，或同日行情源落后 1 天 → 黄色 warn
    for key in ("fred:BAMLH0A0HYM2", "cboe:VIX3M", "yahoo:price:HYG", "squeezemetrics:DIX"):
        assert rows[key]["freshness_tier"] == "warn"
        assert rows[key]["lagging_market_close"] is True


def test_fixture_excludes_batch_lagged_cards_and_renders_health_legend(fixture_build):
    model = fixture_build.view_model
    cards = {c["id"]: c for m in model["modules"] for c in m["cards"]}
    for cid in ("DTWEXBGS", "THREEFYTP10"):
        assert cards[cid]["freshness_tier"] == "normal"
        assert cards[cid]["lagging_market_close"] is False
        assert cards[cid]["lag_calendar_days"] is None

    chain_mod = next(m for m in model["modules"] if m["id"] == "fragility-chain")
    signals = {s["id"]: s for st in chain_mod["data"]["stages"] for s in st["signals"] + st["hard_triggers"]}
    assert signals["dollar_z"]["freshness_tier"] == "normal"
    assert signals["dollar_z"]["lag_calendar_days"] is None
    assert signals["sectors"]["freshness_tier"] == "warn"

    # 健康表包含三级鲜度白话图例，且 ai_summary 快照兼容无损
    soup = BeautifulSoup(fixture_build.output.read_text(encoding="utf-8"), "html.parser")
    legend = soup.select_one("#data-health .health-freshness-legend")
    assert legend is not None
    assert legend.select_one(".micro-tag.is-pending") is not None
    assert legend.select_one(".micro-tag.is-warn") is not None
    assert "T-1 口径·待官源" in legend.get_text()
    assert "前日读数·待补验" in legend.get_text()

    snapshot = build_summary_snapshot(deepcopy(model))
    assert snapshot["credit_and_rates_always"]["THREEFYTP10"]["lagging_market_close"] is False
