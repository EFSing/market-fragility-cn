from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
import hashlib
import json
from types import SimpleNamespace

import pytest
import requests

from mfc.ai_summary import (BEIJING, BRIEF_IDS, PUBLIC_FIELDS, SECTION_IDS, V3_FIELDS, SummarySettings, build_ai_summary,
                            build_summary_snapshot, contains_private_text, decide_refresh, is_off_peak_beijing,
                            parse_summary_content, snapshot_notice, summary_counts, summary_snapshot_hash,
                            to_public_ai_summary, valid_public_ai_summary)
from mfc._fixture import build_fixture_inputs
from mfc.metrics.engine import evaluate_dashboard
from mfc.state_store import StateStore
from mfc.view_model import build_view_model

KEY = "test-summary-credential"
V2_REPORT = {
    "tone": "orange", "regime_label": "转谨慎", "regime_tilt": "维持转谨慎，向中性边界靠近",
    "verdict_tag": "局部偏紧", "stance_zh": "留足风险预算，重点关注国债结算窗口的杠杆暴露。",
    "headline": "市场资金面局部偏紧，暗池买盘仍有承接，接下来观察融资成本会不会连续抬升，以及压力是否传到信用市场。",
    "sections": [
        {"id": "funding", "title": "隔夜融资成本", "body":
         "先观察隔夜融资成本与银行准备金，如果融资价格连续抬升、准备金同时继续下降，就需要留意局部压力是否正在扩散。"
         "关注剔除结算日扰动后的利差是否超过观察线。"},
        {"id": "equity_dark_pool", "title": "暗池承接力度", "body":
         "暗池买入指数和五日均线可以一起看。两项读数都下降时，大资金逢低买入的力度可能变弱，需要结合标普的波动表现观察。"
         "同时核对期权链的观测时点和缓存状态。"},
        {"id": "credit_calendar", "title": "信用与结算日历", "body":
         "未来一到两周留意国债集中结算，如果现金流向财政部账户的同时隔夜借钱持续变贵，可以跟踪信用利差是否开始扩大。"
         "最新信用数据仍需官方发布后补验。"},
    ],
    "downgrade_conditions": ["隔夜融资价差连续三天低于 +3bp。", "暗池买入指数连续三日高于 45%。"],
    "upgrade_conditions": ["隔夜融资价差连续三天达到 +5bp。", "投资级信用利差升穿 100bp。"],
    "data_caveats": "信用与期权敞口可能来自较早观测时点，待官方更新补验。",
}
REPORT = {
    **V2_REPORT,
    "plain_takeaway": "市场仍有点紧，隔夜借钱贵了一些，压力主要出在银行短期资金面，企业信用暂时还稳得住。",
    "three_lines_brief": [
        {"id": "funding", "label": "美元资金面", "tone": "orange", "status_short": "局部偏紧",
         "one_liner": "银行隔夜借钱变贵了，仍要观察资金压力是否进一步扩散。", "key_metric": "SOFR-IORB +3bp"},
        {"id": "credit", "label": "企业与非银信用", "tone": "yellow", "status_short": "等候补验",
         "one_liner": "低评级企业的借钱成本仍偏高，暂未见到明显的信用扩散。", "key_metric": "HY 380bp"},
        {"id": "ai_equity", "label": "AI 与股市传导", "tone": "green", "status_short": "仍有承接",
         "one_liner": "股市仍有买盘托底，算力公司的相对表现还要继续观察。", "key_metric": "DIX 44%"},
    ],
    "watchpoints": [
        {"direction": "up", "label": "升档红线", "text": "隔夜借钱比准备金利率多付的价钱，距下一档还有两个基点。"},
        {"direction": "watch", "label": "关键补验", "text": "高收益债利差距离警戒线还有二十个基点，等最新官方读数核验。"},
    ],
}


def bj(day, clock="12:00"):
    return datetime.fromisoformat(f"2026-12-{day:02d}T{clock}").replace(tzinfo=BEIJING)


def previous(generated, *, chain=0, fsi=0, slot=None):
    return {"generated_at_utc": generated.astimezone(UTC).isoformat(), "snapshot_hash": "previous",
            "chain_severity": chain, "fsi_severity": fsi, "slot_key": slot}


def decision(now, **kwargs):
    return decide_refresh(**{"enabled": True, "api_key_present": True, "dt_bj": now, "snapshot_hash": "current",
                             "chain_severity": 0, "fsi_severity": 0, **kwargs})


@pytest.mark.parametrize("clock,off_peak", [
    ("00:00", True), ("08:59:59", True), ("09:00", False), ("11:59:59", False),
    ("12:00", True), ("13:59:59", True), ("14:00", False), ("17:59:59", False), ("18:00", True),
])
def test_weekday_peaks_and_beijing_conversion(clock, off_peak):
    monday = bj(7, clock)
    assert is_off_peak_beijing(monday) is off_peak
    assert is_off_peak_beijing(monday.astimezone(UTC)) is off_peak
    if not off_peak:
        blocked = decision(monday, prev=previous(bj(7, "00:00")), chain_severity=3)
        assert not blocked.refresh and blocked.trigger == "peak_hours"


@pytest.mark.parametrize("day", (12, 13))
@pytest.mark.parametrize("clock", ("00:00", "09:00", "14:00", "23:59:59"))
def test_weekends_are_off_peak_all_day(day, clock):
    assert is_off_peak_beijing(bj(day, clock))


@pytest.mark.parametrize("day", range(7, 14))
@pytest.mark.parametrize("start,inside,end,trigger,first_day,last_day", [
    ("08:04:59", "08:05", "08:30", "morning_window", 8, 12),
    ("21:59:59", "22:00", "23:55:01", "evening_window", 7, 11),
])
def test_each_scheduled_slot_runs_only_once(day, start, inside, end, trigger, first_day, last_day):
    prior = previous(bj(6), slot="2026-12-05:morning")
    allowed = first_day <= day <= last_day
    assert not decision(bj(day, start), prev=prior).refresh
    assert not decision(bj(day, end), prev=prior).refresh
    verdict = decision(bj(day, inside), prev=prior)
    assert verdict.refresh is allowed
    if allowed:
        assert verdict.trigger == trigger
        assert verdict.slot_key == f"2026-12-{day:02d}:{trigger.removesuffix('_window')}"
        consumed = previous(bj(day, inside), slot=verdict.slot_key)
        assert decision(bj(day, inside) + timedelta(minutes=3), prev=consumed).trigger == "outside_schedule"
        final = "08:29:59" if trigger == "morning_window" else "23:55"
        assert decision(bj(day, final), prev=prior).trigger == trigger


@pytest.mark.parametrize("day", range(8, 12))
@pytest.mark.parametrize("clock", ("12:00", "13:55"))
def test_midday_requires_changed_morning_snapshot(day, clock):
    prior = previous(bj(day, "08:15"), slot=f"2026-12-{day:02d}:morning")
    now = bj(day, clock)
    verdict = decision(now.astimezone(UTC), prev=prior)
    assert verdict.refresh and verdict.trigger == "midday_window"
    assert verdict.slot_key == f"2026-12-{day:02d}:midday"
    assert not decision(now).refresh
    for version in (2, 3):
        assert not decision(now, prev={**prior, "schema_version": version}, snapshot_hash="previous").refresh


def test_midday_reuses_cache_before_change_and_after_success(model, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        return response()

    monkeypatch.setattr(requests, "post", post)
    store = StateStore(tmp_path)
    morning = build_ai_summary(model, store, now=bj(8, "08:15"))
    cached = build_ai_summary(model, store, now=bj(8))
    assert cached["status"] == "cached" and store.read("ai-summary") == morning and len(calls) == 1
    model["as_of"] = "2026-12-08"
    fresh = build_ai_summary(model, store, now=bj(8, "12:02"))
    assert fresh["trigger"] == "midday_window" and fresh["trigger_zh"] == "午间汇总"
    assert valid_public_ai_summary(to_public_ai_summary(fresh))
    model["as_of"] = "2026-12-09"
    repeated = build_ai_summary(model, store, now=bj(8, "13:02"))
    assert repeated["status"] == "cached" and store.read("ai-summary") == fresh and len(calls) == 2


@pytest.mark.parametrize("day,clock", [(7, "12:05"), (8, "11:55"), (8, "13:55:01"), (8, "14:05")])
def test_no_regular_refresh_outside_midday(day, clock):
    assert not decision(bj(day, clock), prev=previous(bj(day, "08:15"))).refresh


@pytest.mark.parametrize("day,clock", [(12, "08:30"), (12, "12:05"), (12, "22:00"),
                                       (13, "08:15"), (13, "12:05"), (13, "23:55")])
def test_weekend_after_saturday_morning_requires_confirmed_upgrade(day, clock):
    now = bj(day, clock)
    prior = previous(now - timedelta(minutes=30))
    assert not decision(now).refresh
    assert not decision(now, chain_severity=1).refresh
    assert not decision(now, prev=prior).refresh
    assert not decision(now, prev=prior, snapshot_hash="previous", chain_severity=1).refresh
    assert not decision(now, prev=previous(now - timedelta(seconds=1799)), chain_severity=1).refresh
    assert decision(now, prev=prior, chain_severity=1).trigger == "alert_upgrade"


def test_saturday_morning_still_runs():
    assert decision(bj(12, "08:15"), prev=previous(bj(11, "22:00"))).trigger == "morning_window"


@pytest.mark.parametrize("which", ("chain_severity", "fsi_severity"))
def test_alert_upgrade_respects_peak_and_thirty_minute_cooldown(which):
    stress = {which: 2}
    prior = previous(bj(7, "08:45"))
    assert decision(bj(7, "08:50"), prev=prior, **stress).trigger == "outside_schedule"
    assert decision(bj(7, "11:59"), prev=prior, **stress).trigger == "peak_hours"
    assert decision(bj(7, "12:00"), prev=prior, **stress).trigger == "alert_upgrade"
    now = bj(7, "18:00")
    assert decision(now, prev=previous(now - timedelta(minutes=30)), **stress).trigger == "alert_upgrade"
    assert decision(now, prev=previous(now - timedelta(seconds=1799)), **stress).trigger == "outside_schedule"
    assert decision(now, **stress).trigger == "alert_upgrade"
    assert decision(now).trigger == "bootstrap"


@pytest.mark.parametrize("indicator", ("chain", "fsi"))
def test_restored_reading_only_upgrades_once_it_enters_alert(indicator):
    now = bj(7, "18:00")
    generated = now - timedelta(hours=1)
    restored = decision(now, prev=previous(generated, **{indicator: -1}))
    assert not restored.refresh and restored.trigger == "outside_schedule"
    alert = decision(now, prev=previous(generated), **{f"{indicator}_severity": 1})
    assert alert.refresh and alert.trigger == "alert_upgrade"


def test_force_bypasses_only_peak_hash_and_schedule():
    now = bj(7, "09:00")
    prior = {**previous(bj(7, "08:45")), "snapshot_hash": "current"}
    assert decision(now, prev=prior, force=True).trigger == "manual"
    assert decision(now, prev=prior, force=True, enabled=False).trigger == "disabled"
    assert decision(now, prev=prior, force=True, api_key_present=False).trigger == "no_api_key"
    assert decision(bj(7, "22:00"), prev=prior, chain_severity=3).trigger == "unchanged_snapshot"


def test_snapshot_hash_is_canonical_and_excludes_build_and_diagnostic_metadata():
    model = {"as_of": "2026-12-07", "modules": [], "health": {"rows": [
        {"id": "test-feed", "status": "cached", "diagnostic": "private failure details"},
    ]}}
    snapshot = build_summary_snapshot(model)
    first = summary_snapshot_hash(snapshot)
    reverse = summary_snapshot_hash(dict(reversed(snapshot.items())))
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert first == reverse == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert "private failure details" not in canonical and "diagnostic" not in canonical
    model["built_at"] = {"utc": "2026-12-07T20:00:00+00:00"}
    model["health"]["rows"][0]["diagnostic"] = "new private details"
    assert summary_snapshot_hash(build_summary_snapshot(model)) == first
    model["health"]["rows"][0]["status"] = "live"
    assert summary_snapshot_hash(build_summary_snapshot(model)) != first


@pytest.fixture(scope="module")
def dashboard():
    as_of = date(2026, 12, 7)
    inputs = build_fixture_inputs(as_of)
    metrics = evaluate_dashboard(inputs, as_of=as_of)
    return build_view_model(metrics, inputs, {}, built_at=bj(7))


def test_parallel_snapshot_and_prompt_keep_signals_and_official_yields_dated(dashboard):
    from mfc.ai_summary import SYSTEM_PROMPT

    snapshot = build_summary_snapshot(dashboard)
    credit = snapshot["corporate_private_credit"]
    assert len(credit["signals"]) == 5 and credit["evaluable_count"] == 4
    assert credit["missing"] == ["BANK_SPILLOVER"]
    bank = credit["signals"]["BANK_SPILLOVER"]
    assert bank["lagging_market_close"] and bank["observation_date"] < snapshot["market_close_date"]
    ai = snapshot["ai_capex_sensitivity"]
    assert len(ai["signals"]) == ai["evaluable_count"] == 4
    assert ai["signals"]["SMH_SPY_STRESS"]["details"]["change_60_pct"] is not None
    for key in ("BAMLC0A0CMEY", "BAMLH0A0HYM2EY", "BAMLH0A3HYCEY"):
        anchor = snapshot["credit_and_rates_always"][key]
        assert anchor["observation_date"] and "lagging_market_close" in anchor
    for text in ("首屏 10 秒说人话 + 折叠区留完整专业依据", "严禁念指标流水账",
                 "funding 美元资金面 / credit 企业与非银信用 / ai_equity AI 与股市传导",
                 "绝不能把「企业与非银信用压力」或「AI 基建融资敏感代理」的触发数计入或等同于",
                 "不能据此断言违约或实际融资缺口", "必须如实标明待补验",
                 "仅输出一个合法的纯 JSON 对象", "严禁输出任何敏感凭据、私有路径"):
        assert text in SYSTEM_PROMPT


def test_funding_snapshot_uses_regular_sessions_and_distinguishes_repo_dates(dashboard):
    model = deepcopy(dashboard)
    dates = [(date(2026, 11, 14) + timedelta(days=i)).isoformat() for i in range(23)]
    regular = model["charts"]["funding-price-chart"]["data"][0]
    regular.update(x=dates, y=[99, *([0] * 12), 13, -1, *([2] * 7), 1])
    model["charts"]["funding-price-chart"]["data"].insert(0, {
        "name": "日历扰动（空心点）", "x": [dates[-1]], "y": [300],
    })
    repo = model["charts"]["repo-acceptance"]["data"][0]
    repo.update(x=dates[-7:], y=[0, 0, 0, 1.5, 0, 0, 0])
    modules = {module["id"]: module for module in model["modules"]}
    repo_card = modules["nyfed-repo"]["cards"][0]
    repo_card.update(value=0.0, observation_date=dates[-1], details={"seven_day_bn": 1.5, "nonzero_days": 1})
    tga = next(card for card in modules["funding-pressure"]["cards"] if card["id"] == "tga_pressure")
    tga["mixed_cadence"] = True
    funding = build_summary_snapshot(model)["funding_detail"]
    assert len(funding["recent_10d"]) == 10 and funding["recent_10d"][-1] == [dates[-1], 1]
    assert funding["consecutive_positive_days"] == 8
    assert funding["recent_20d_peak"] == {"date": dates[13], "bp": 13, "sessions_since_peak": 9}
    assert funding["recent_calendar_noise"][-1][:2] == [dates[-1], 300]
    for id in ("SOFR", "EFFR", "BGCR", "TGCRRATE", "OBFR"):
        assert {"observation_date", "median_5_bp", "change_20_bp"} <= funding[id].keys()
        assert len(funding[id]["recent_5d"]) == 5
    assert len(funding["repo_tail"]["recent_5d"]) == 5
    assert funding["WRESBAL"]["value"] == pytest.approx(2.858)
    assert funding["WRESBAL"]["distance_to_2_90t_bn"] == -42
    assert {"change_1w_bn", "change_4w_bn", "observation_date"} <= funding["WRESBAL"].keys()
    assert funding["WTREGEN"]["mixed_cadence"] is True
    assert funding["NYFED_REPO"]["value"] == 0
    assert funding["NYFED_REPO"]["seven_day_bn"] == 1.5 and funding["NYFED_REPO"]["nonzero_days"] == 1
    assert funding["NYFED_REPO"]["recent_7d"] == list(map(list, zip(repo["x"], repo["y"])))
    assert funding["RPONTSYD"]["recent_7d"][-1] == [dates[-1], 0]
    assert len(funding["RPONTSYD"]["recent_7d"]) == 7 and "nonzero_days" in funding["RPONTSYD"]


@pytest.mark.parametrize("latest,older,band,quadrant", [
    (60, 59, "升高", "危险区（压力高且仍在累积）"),
    (80, 80, "极端", "减压（压力偏高但边际缓解）"),
    (59, 55, "中性", "拐点观察（最早预警，宜提前审视杠杆）"),
    (39, 43, "宽裕", "缓冲厚（流动性容错垫子充足）"),
])
def test_lpi_clock_combines_current_band_and_13_week_direction(dashboard, latest, older, band, quadrant):
    model = deepcopy(dashboard)
    module = next(module for module in model["modules"] if module["id"] == "lpi")
    module["cards"][0]["value"] = latest
    trace = model["charts"]["lpi-history"]["data"][0]
    trace["x"] = [(date(2026, 9, 2) + timedelta(weeks=i)).isoformat() for i in range(14)]
    trace["y"] = [older] + [50] * 12 + [latest]
    clock = build_summary_snapshot(model)["lpi_regime_clock"]
    assert (clock["value"], clock["band_zh"], clock["delta_13w"], clock["quadrant_zh"]) == (
        latest, band, latest - older, quadrant,
    )
    assert {"common_as_of_week", "stale", "factor_observation_dates"} <= clock.keys()
    trace["y"][0] = None
    clock = build_summary_snapshot(model)["lpi_regime_clock"]
    assert clock["delta_13w"] is None and clock["quadrant_zh"] is None


@pytest.mark.parametrize("baselines,delta", [
    ([(91, 0), (89, 54), (93, 51)], 60),
    ([(84, 44), (89, 55), (98, 47)], 5),
    ([(84, 44), (93, 51), (98, 47)], 9),
    ([(77, 52), (76, 40)], 8),
    ([(105, 50), (106, 55)], 10),
    ([(76, 40), (106, 55)], None),
])
def test_lpi_clock_uses_closest_observation_within_77_to_105_days(dashboard, baselines, delta):
    model = deepcopy(dashboard)
    trace = model["charts"]["lpi-history"]["data"][0]
    latest = date(2026, 12, 2)
    recent = [(week * 6, 60) for week in range(13)]
    points = sorted(baselines + recent, reverse=True)
    trace["x"] = [(latest - timedelta(days=lag)).isoformat() for lag, _ in points]
    trace["y"] = [value for _, value in points]
    assert build_summary_snapshot(model)["lpi_regime_clock"]["delta_13w"] == delta


def test_normal_credit_and_rates_still_include_dates_and_valid_recent_points(dashboard):
    model = deepcopy(dashboard)
    for module in model["modules"]:
        if module["id"] in ("credit", "rates"):
            for card in module["cards"]:
                card.update(state="normal", state_zh="正常", observation_date="2026-12-02")
    snapshot = build_summary_snapshot(model)
    always = snapshot["credit_and_rates_always"]
    assert len(always) == 18
    for id in ("BAMLC0A0CM", "BAMLH0A0HYM2", "DGS10", "DFII10", "HY_IG", "THREEFYTP10",
               "BAMLC0A0CMEY", "BAMLH0A0HYM2EY", "BAMLH0A3HYCEY"):
        assert always[id]["state_zh"] == "正常" and always[id]["observation_date"] == "2026-12-02"
        assert {"display_value", "value", "percentile", "unit"} <= always[id].keys()
        assert len(always[id]["recent_5d"]) == 5
        assert id not in {card["id"] for card in snapshot["notable_indicators"]}


def test_equity_snapshot_aligns_dix_by_date_and_flags_crowding_and_inversion(dashboard):
    model = deepcopy(dashboard)
    modules = {module["id"]: module for module in model["modules"]}
    dix = modules["dark-pool-dix"]["cards"][0]
    dix["value"] = 43.8
    basis, first, second, *others = modules["cftc-positioning"]["cards"]
    basis["value"] = 80
    first.update(percentile=90, zscore=0)
    second.update(percentile=50, zscore=-2.0)
    for other in others:
        other.update(percentile=50, zscore=0)
    modules["dealer-gex"]["data"]["cached"]["SPY"] = True
    modules["dealer-gex"]["cards"][0]["source_status"] = "cached"
    vix = model["charts"]["vix-curve"]["data"][0]
    vix["x"] = ["九天（VIX9D）", "三十天（VIX）", "三个月（VIX3M）"]
    vix["y"] = [26, 24, 20]
    dix_trace, _, spx_trace = model["charts"]["dark-pool-dix-chart"]["data"]
    spx_trace["x"].pop()
    spx_trace["y"].pop()
    equity = build_summary_snapshot(model)["dark_pool_and_equity"]
    assert equity["DIX"]["gap_to_45_pp"] == -1.2
    assert {"ma_5", "ma_20", "change_5d_pp", "regime_zh", "percentile"} <= equity["DIX"].keys()
    recent = equity["DIX"]["recent_10d"]
    assert len(recent) == 10 and recent[-1] == [dix_trace["x"][-1], round(dix_trace["y"][-1], 4), None]
    assert recent[-2][2] == round(spx_trace["y"][-1], 4)
    assert equity["basis_trade"]["crowded_over_80"] is True
    assert {item["id"] for item in equity["extreme_cftc"]} == {first["id"], second["id"]}
    assert equity["SPY_GEX"]["cached"] and equity["SPY_GEX"]["source_status"] == "cached"
    assert len(equity["recovery"]["votes"]) == 5
    assert equity["vix_term_structure"] == {
        "VIX9D": 26, "VIX": 24, "VIX3M": 20, "inverted": True, "observation_date": dix["observation_date"],
    }


@pytest.fixture
def model():
    return {"as_of": "2026-12-07", "modules": []}


def response(report=REPORT):
    content = "```json\n" + json.dumps(report, ensure_ascii=False) + "\n```"
    return SimpleNamespace(status_code=200, json=lambda: {"choices": [{"message": {
        "content": content, "reasoning_content": f"private analysis {KEY}",
    }}]})


@pytest.mark.parametrize("model_name", ("deepseek-reasoner", "reasoner-v2", "deepseek-chat"))
def test_request_model_compatibility_and_only_public_content(model, model_name, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setenv("DEEPSEEK_MODEL", model_name)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_SECONDS", "400")
    monkeypatch.setenv("DEEPSEEK_MAX_TOKENS", "128")
    seen = []
    headline = "暗池承接转弱，市场进入 risk-off 阶段，仍需观察隔夜融资压力是否向信用市场扩散。"

    def post(url, **kwargs):
        seen.append((url, kwargs))
        return response({**REPORT, "headline": f"  {headline}\n"})

    monkeypatch.setattr(requests, "post", post)
    store = StateStore(tmp_path)
    record = build_ai_summary(model, store, force=True, now=bj(7, "09:05"))
    [(url, request)] = seen
    assert url == "https://example.test/v1/chat/completions"
    assert request["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert request["timeout"] == 300 and request["json"]["max_tokens"] == 1024
    assert "response_format" not in request["json"]
    if "reasoner" in model_name:
        assert "temperature" not in request["json"]
    else:
        assert request["json"]["temperature"] == .3
    public = to_public_ai_summary(record)
    assert set(public) == set(PUBLIC_FIELDS) and public["status"] == "ready" and public["schema_version"] == 3
    assert public["trigger"] == "manual" and not public["off_peak"]
    assert public["headline"] == headline
    assert valid_public_ai_summary(public)
    assert {key: public[key] for key in V3_FIELDS} == {key: REPORT[key] for key in V3_FIELDS}
    assert store.read("ai-summary") == record and len(record["snapshot_hash"]) == 64
    for serialized in (json.dumps(public), store.path("ai-summary").read_text(encoding="utf-8")):
        assert all(private not in serialized for private in (KEY, "reasoning_content", "private analysis"))


def test_cached_report_keeps_original_snapshot_and_compares_only_displayed_counts(dashboard, tmp_path, monkeypatch):
    model = deepcopy(dashboard)
    store = StateStore(tmp_path)
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response())
    ready = build_ai_summary(model, store, force=True, now=bj(7, "08:10"))
    assert ready["snapshot_at_beijing"] == model["built_at"]["beijing"]
    assert ready["snapshot_counts"] == summary_counts(model)
    assert snapshot_notice(ready, model) == ""
    recovery = next(m["data"] for m in model["modules"] if m["id"] == "recovery")
    recovery.update(confirmed=1, evaluable=3)
    stages = next(m["data"]["stages"] for m in model["modules"] if m["id"] == "fragility-chain")
    for stage in stages:
        stage["status"] = "confirmed"
    model["as_of"] = "2026-12-08"
    cache = build_ai_summary(model, store, enabled=False, now=bj(8, "08:05"))
    assert cache["status"] == "cached" and cache["snapshot_counts"] == ready["snapshot_counts"]
    notice = snapshot_notice(to_public_ai_summary(cache), model)
    assert all(text in notice for text in ("1/3 项", "5/5 个阶段", "2026-12-08", "北京时间"))
    legacy = to_public_ai_summary(cache)
    del legacy["snapshot_counts"], legacy["snapshot_at_beijing"]
    assert valid_public_ai_summary(legacy) and "1/3 项" in snapshot_notice(legacy, model)
    assert not valid_public_ai_summary({**legacy, "snapshot_counts": {"secret": "untrusted"}})


def test_parser_extracts_fenced_object_and_rejects_wrong_schema():
    encoded = json.dumps(REPORT, ensure_ascii=False)
    assert parse_summary_content(f"```json\n{encoded}\n```\n") == REPORT
    for invalid in (None, "arbitrary text", "{ invalid JSON }", json.dumps(V2_REPORT),
                    json.dumps({**REPORT, "tone": "blue"}),
                    json.dumps({**REPORT, "headline": "太短"}), json.dumps({**REPORT, "extra": "field"})):
        with pytest.raises(ValueError):
            parse_summary_content(invalid)


@pytest.mark.parametrize("wrapper", [
    "以下是本期研报。\n{report}\n以上为数据研究摘要。",
    "整理如下。\n```JSON\n{report}\n```\n本期报告结束。",
    "主要字段如 {{档位}} 所示。\n```\n{report}\n```\n以上。",
])
def test_parser_extracts_report_with_surrounding_model_prose(wrapper):
    encoded = json.dumps(REPORT, ensure_ascii=False)
    assert parse_summary_content(wrapper.format(report=encoded)) == REPORT


def test_private_detection_matches_credentials_and_header_keys():
    assert not contains_private_text("risk-off, desk-level, authorization and sk-short")
    assert contains_private_text("sk-1234567890abcd")
    assert contains_private_text("Bearer abc")
    assert contains_private_text("BEARER\tabc")
    assert contains_private_text("Authorization: custom")
    assert contains_private_text('{"authorization": "custom"}')
    assert contains_private_text("Reasoning_Content")
    assert contains_private_text(f"已配置 {KEY}", KEY)
    assert not contains_private_text(KEY.upper(), KEY)


@pytest.mark.parametrize("tag,headline,tilt,stance,title,body,condition,caveat,count", [
    (2, 15, 2, 6, 2, 30, 6, 4, 1), (20, 360, 64, 180, 48, 900, 240, 400, 5),
])
def test_parser_accepts_new_length_bounds_and_strips_whitespace(tag, headline, tilt, stance, title, body,
                                                               condition, caveat, count):
    report = {
        **REPORT, "tone": "yellow", "regime_label": "观察", "regime_tilt": "稳" * tilt,
        "verdict_tag": "偏" * tag, "headline": "紧" * headline, "stance_zh": "险" * stance,
        "sections": [{"id": id, "title": "节" * title, "body": "文" * body} for id in SECTION_IDS],
        "downgrade_conditions": ["松" * condition] * count, "upgrade_conditions": ["紧" * condition] * count,
        "data_caveats": "看" * caveat,
    }

    def pad(value):
        if isinstance(value, str):
            return f"\n{value}  "
        if isinstance(value, list):
            return [pad(item) for item in value]
        return {key: pad(item) for key, item in value.items()}

    padded = pad(report)
    assert parse_summary_content(json.dumps(padded, ensure_ascii=False)) == report


@pytest.mark.parametrize("key,invalid", [
    ("verdict_tag", "偏" * 21), ("headline", "紧" * 361), ("regime_label", "局部偏紧"),
    ("regime_tilt", "稳"), ("stance_zh", "留" * 181), ("data_caveats", "险" * 401),
    ("sections", list(reversed(REPORT["sections"]))), ("sections", REPORT["sections"][:2]),
    ("sections", [{**REPORT["sections"][0], "body": "缩" * 29}, *REPORT["sections"][1:]]),
    ("sections", [{**REPORT["sections"][0], "body": "长" * 901}, *REPORT["sections"][1:]]),
    ("sections", [{**REPORT["sections"][0], "title": "长" * 49}, *REPORT["sections"][1:]]),
    ("sections", [{**REPORT["sections"][0], "extra": "内参"}, *REPORT["sections"][1:]]),
    ("downgrade_conditions", []), ("downgrade_conditions", ["松" * 241] * 2),
    ("upgrade_conditions", ["紧" * 5] * 2), ("upgrade_conditions", ["紧" * 6] * 6),
])
def test_parser_rejects_reports_outside_defensive_bounds(key, invalid):
    with pytest.raises(ValueError, match="长度无效"):
        parse_summary_content(json.dumps({**REPORT, key: invalid}, ensure_ascii=False))


@pytest.mark.parametrize("lengths", [(20, 2, 2, 10, 2, 1, 2, 8), (220, 16, 12, 120, 48, 4, 16, 160)])
def test_v3_accepts_all_new_trimmed_length_boundaries(lengths):
    plain, label, status, conclusion, metric, points, point_label, point_text = lengths
    report = {
        **REPORT, "regime_label": "正常",
        "plain_takeaway": "白" * plain,
        "three_lines_brief": [
            {"id": id, "label": "线" * label, "tone": "green", "status_short": "稳" * status,
             "one_liner": "述" * conclusion, "key_metric": "值" * metric}
            for id in BRIEF_IDS
        ],
        "watchpoints": [{"direction": "down", "label": "盯" * point_label, "text": "看" * point_text}] * points,
    }
    padded = deepcopy(report)
    padded["plain_takeaway"] = f"  {padded['plain_takeaway']}\n"
    for key in ("three_lines_brief", "watchpoints"):
        for item in padded[key]:
            item.update({field: f"  {value}\n" for field, value in item.items()})
    assert parse_summary_content(json.dumps(padded, ensure_ascii=False)) == report


@pytest.mark.parametrize("field", V3_FIELDS)
def test_v3_requires_each_new_field(field):
    report = {key: value for key, value in REPORT.items() if key != field}
    with pytest.raises(ValueError, match="长度无效"):
        parse_summary_content(json.dumps(report, ensure_ascii=False))


@pytest.mark.parametrize("field,value", [
    ("plain_takeaway", None), ("plain_takeaway", "短" * 19), ("plain_takeaway", "长" * 221),
    ("three_lines_brief", REPORT["three_lines_brief"][:2]),
    ("three_lines_brief", list(reversed(REPORT["three_lines_brief"]))),
    ("watchpoints", []), ("watchpoints", [REPORT["watchpoints"][0]] * 5),
])
def test_v3_rejects_invalid_new_top_level_fields(field, value):
    with pytest.raises(ValueError, match="长度无效"):
        parse_summary_content(json.dumps({**REPORT, field: value}, ensure_ascii=False))


@pytest.mark.parametrize("field,changes,removed", [
    ("three_lines_brief", {"extra": "多余字段"}, None),
    ("three_lines_brief", {}, "key_metric"),
    ("three_lines_brief", {"id": "credit"}, None),
    ("three_lines_brief", {"tone": "blue"}, None),
    ("three_lines_brief", {"label": "长" * 17}, None),
    ("three_lines_brief", {"status_short": "短"}, None),
    ("three_lines_brief", {"one_liner": 123}, None),
    ("three_lines_brief", {"key_metric": "长" * 49}, None),
    ("watchpoints", {"extra": "多余字段"}, None),
    ("watchpoints", {}, "text"),
    ("watchpoints", {"direction": "sideways"}, None),
    ("watchpoints", {"text": "短" * 7}, None),
    ("watchpoints", {"text": "长" * 161}, None),
    ("watchpoints", {"label": "长" * 17}, None),
])
def test_v3_rejects_invalid_nested_keys_and_values(field, changes, removed):
    report = deepcopy(REPORT)
    report[field][0].update(changes)
    if removed is not None:
        del report[field][0][removed]
    with pytest.raises(ValueError, match="长度无效"):
        parse_summary_content(json.dumps(report, ensure_ascii=False))


@pytest.mark.parametrize("field,secret", [
    ("plain_takeaway", KEY), ("plain_takeaway", r"D:\ChatGPT\local\secret.txt"),
    ("three_lines_brief", "Bearer abc"), ("watchpoints", "/home/local/secret.txt"),
])
def test_parser_rejects_private_text_in_v3_fields(field, secret):
    report = deepcopy(REPORT)
    if field == "plain_takeaway":
        report[field] += secret
    elif field == "three_lines_brief":
        report[field][0]["one_liner"] += secret
    else:
        report[field][0]["text"] += secret
    with pytest.raises(ValueError, match="私有字段"):
        parse_summary_content(json.dumps(report, ensure_ascii=False), api_key=KEY)


@pytest.mark.parametrize("field", ("sections", "downgrade_conditions", "upgrade_conditions"))
@pytest.mark.parametrize("secret", ("sk-1234567890abcd", "Bearer abc", "reasoning_content", KEY))
def test_nested_private_content_is_rejected_by_parser_and_cache(model, tmp_path, monkeypatch, field, secret):
    report = deepcopy(REPORT)
    if field == "sections":
        report[field][0]["body"] += secret
    else:
        report[field][0] += secret
    assert contains_private_text(report, KEY)
    with pytest.raises(ValueError, match="私有字段"):
        parse_summary_content(json.dumps(report, ensure_ascii=False), api_key=KEY)
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: pytest.fail("高峰窗口调用了 API"))
    store = StateStore(tmp_path)
    sample = build_ai_summary(model, store, now=bj(7), fixture=True)
    store.write("ai-summary", {**sample, **previous(bj(7)), **report})
    cached = build_ai_summary(model, store, now=bj(8, "09:01"))
    assert cached["status"] == "unavailable" and cached[field] == []


def test_parser_allows_risk_off_inside_sections_and_conditions():
    report = deepcopy(REPORT)
    report["sections"][0]["body"] += " 结合 risk-off 环境交叉核验。"
    report["upgrade_conditions"][0] += " 同时持续 risk-off。"
    assert parse_summary_content(json.dumps(report, ensure_ascii=False)) == report


def test_request_tracks_previous_report_without_changing_market_hash(model, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    store = StateStore(tmp_path)
    requests_seen = []

    def post(url, *, json, timeout, **kwargs):
        assert timeout == 180 and json["max_tokens"] == 16384
        assert "response_format" not in json and "temperature" not in json
        requests_seen.append(json["messages"][-1]["content"])
        return response()

    monkeypatch.setattr(requests, "post", post)
    first = build_ai_summary(model, store, now=bj(7, "18:00"))
    initial_snapshot = build_summary_snapshot(model)
    assert json.loads(requests_seen[0]) == {"current_snapshot": initial_snapshot, "previous_report": None}
    assert first["snapshot_hash"] == summary_snapshot_hash(initial_snapshot)
    store.write("ai-summary", {**first, "regime_tilt": "维持转谨慎，等待信用数据补验"})
    model["ai_summary"] = to_public_ai_summary(first)
    unchanged = build_ai_summary(model, store, now=bj(7, "22:00"))
    assert unchanged["status"] == "cached" and len(requests_seen) == 1
    assert summary_snapshot_hash(build_summary_snapshot(model)) == first["snapshot_hash"]

    model["as_of"] = "2026-12-08"
    second = build_ai_summary(model, store, now=bj(8, "08:10"))
    message = json.loads(requests_seen[1])
    current = build_summary_snapshot(model)
    previous_report = message["previous_report"]
    assert message["current_snapshot"] == current
    assert previous_report == {key: first[key] for key in (
        "generated_at_beijing", "as_of", "regime_label", "regime_tilt", "headline",
        "downgrade_conditions", "upgrade_conditions",
    )} | {"regime_tilt": "维持转谨慎，等待信用数据补验"}
    assert second["snapshot_hash"] == summary_snapshot_hash(current) != first["snapshot_hash"]


def test_summary_settings_enforce_timeout_and_token_bounds(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("DEEPSEEK_MAX_TOKENS", "50000")
    settings = SummarySettings.from_env()
    assert (settings.timeout, settings.max_tokens) == (15, 32768)


def test_v2_cache_survives_until_successful_refresh_in_same_slot(model, tmp_path, monkeypatch):
    store = StateStore(tmp_path)
    now = bj(7, "22:15")
    v2 = {
        **to_public_ai_summary(build_ai_summary(model, store, fixture=True, now=now)),
        **previous(now, slot="2026-12-07:evening"), **V2_REPORT,
        "schema_version": 2, "regime_label": "中性",
        "snapshot_hash": summary_snapshot_hash(build_summary_snapshot(model)),
    }
    for field in (*V3_FIELDS, "snapshot_counts", "snapshot_at_beijing"):
        del v2[field]
    store.write("ai-summary", v2)
    stored_bytes = store.path("ai-summary").read_bytes()
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: pytest.fail("跳过路径不应调用 API"))
    no_key = build_ai_summary(model, store, force=True, now=now)
    assert no_key["status"] == "cached" and no_key["schema_version"] == 2

    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    for skipped in (bj(8, "09:05"), bj(7, "20:00")):
        cache = to_public_ai_summary(build_ai_summary(model, store, now=skipped))
        assert valid_public_ai_summary(cache)
        assert cache["status"] == "cached" and cache["schema_version"] == 2
        assert {field: cache[field] for field in V2_REPORT} == {field: v2[field] for field in V2_REPORT}
        assert {field: cache[field] for field in V3_FIELDS} == {
            "plain_takeaway": None, "three_lines_brief": [], "watchpoints": [],
        }

    seen = []

    def post(url, **kwargs):
        seen.append(json.loads(kwargs["json"]["messages"][-1]["content"]))
        if len(seen) == 1:
            raise requests.Timeout()
        return response()

    monkeypatch.setattr(requests, "post", post)
    failed = build_ai_summary(model, store, now=now + timedelta(minutes=1))
    assert failed["status"] == "cached" and failed["schema_version"] == 2
    assert store.path("ai-summary").read_bytes() == stored_bytes
    upgraded = build_ai_summary(model, store, now=now + timedelta(minutes=2))
    assert upgraded["status"] == "ready" and upgraded["schema_version"] == 3
    assert upgraded["trigger"] == "evening_window"
    assert upgraded["slot_key"] == v2["slot_key"] and upgraded["snapshot_hash"] == v2["snapshot_hash"]
    assert len(seen) == 2 and all(call["previous_report"]["regime_label"] == "中性" for call in seen)
    assert store.read("ai-summary") == upgraded
    repeated = build_ai_summary(model, store, now=now + timedelta(minutes=3))
    assert repeated["status"] == "cached" and repeated["schema_version"] == 3 and len(seen) == 2


def test_schema_v1_cache_bootstraps_during_off_peak_outside_scheduled_slots(model, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    requests_seen = []

    def post(url, **kwargs):
        requests_seen.append(json.loads(kwargs["json"]["messages"][-1]["content"]))
        return response()

    monkeypatch.setattr(requests, "post", post)
    store = StateStore(tmp_path)
    old = {**previous(bj(7, "08:10")), "schema_version": 1, "status": "ready", "key_changes": ["旧版报告"],
           "snapshot_hash": summary_snapshot_hash(build_summary_snapshot(model))}
    store.write("ai-summary", old)
    placeholder = build_ai_summary(model, store, now=bj(7, "09:05"))
    assert placeholder["status"] == "unavailable" and placeholder["trigger"] == "peak_hours"
    assert valid_public_ai_summary(to_public_ai_summary(placeholder))
    assert store.read("ai-summary") == old and not requests_seen
    fresh = build_ai_summary(model, store, now=bj(7, "18:00"))
    assert fresh["schema_version"] == 3 and fresh["status"] == "ready"
    assert fresh["trigger"] == "bootstrap"
    assert requests_seen[0]["previous_report"] is None
    assert store.read("ai-summary") == fresh


def test_non_dict_cache_is_ignored(model, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: response())
    store = StateStore(tmp_path)
    monkeypatch.setattr(store, "read", lambda key: ["无效缓存"])
    fresh = build_ai_summary(model, store, now=bj(7, "18:00"))
    assert fresh["status"] == "ready" and fresh["trigger"] == "bootstrap"


@pytest.mark.parametrize("failure", ("timeout", "non_200", "bad_json", "leaked_content"))
def test_failed_requests_preserve_old_cache_and_age_it(model, tmp_path, monkeypatch, caplog, failure):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: response())
    store = StateStore(tmp_path)
    start = bj(7, "00:00")
    first = build_ai_summary(model, store, now=start)
    cache = store.path("ai-summary").read_bytes()

    def failed(url, **kwargs):
        if failure == "timeout":
            raise requests.Timeout(f"failed with {KEY}")
        if failure == "non_200":
            return SimpleNamespace(status_code=401, json=lambda: pytest.fail("非成功响应被读取"))
        if failure == "bad_json":
            return response({"text": KEY})
        return response({**REPORT, "upgrade_conditions": [KEY, "观察暗池承接力度是否跌破 40%。"]})

    monkeypatch.setattr(requests, "post", failed)
    for duration, stale in ((timedelta(hours=36), False), (timedelta(hours=36, seconds=1), True)):
        cached = build_ai_summary(model, store, force=True, now=start + duration)
        public = to_public_ai_summary(cached)
        assert (public["status"], public["status_zh"]) == ("cached", "沿用缓存")
        assert public["stale_report"] is stale
        for key in ("trigger", "trigger_zh", "generated_at_beijing", "generated_at_utc"):
            assert public[key] == first[key]
        assert store.path("ai-summary").read_bytes() == cache
        assert store.read("ai-summary")["status"] == "ready"
        assert KEY not in json.dumps(public)
    unavailable = build_ai_summary(model, StateStore(tmp_path / "empty"), now=start)
    assert unavailable["status"] == "unavailable" and unavailable["trigger"] == "request_failed"
    assert unavailable["status_zh"] == "暂无总结"
    assert KEY not in caplog.text


def test_no_key_disabled_unchanged_and_fixture_paths_do_not_call_api(model, tmp_path, monkeypatch):
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: pytest.fail("跳过路径触发了 API 请求"))
    store = StateStore(tmp_path)
    now = bj(7, "18:00")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    missing = to_public_ai_summary(build_ai_summary(model, store, now=now))
    assert (missing["status"], missing["status_zh"]) == ("unconfigured", "待配置密钥")
    assert missing["trigger"] == "no_api_key"
    assert missing["headline"] is None and not store.path("ai-summary").exists()
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setenv("MFCN_AI_SUMMARY_ENABLED", "0")
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_SECONDS", "not-a-number")
    assert SummarySettings.from_env().timeout == 180
    assert build_ai_summary(model, store, now=now, force=True)["trigger"] == "disabled"
    sample = build_ai_summary(model, store, now=now, fixture=True, force=True)
    assert sample["model"] == "deepseek-reasoner（演练样例）" and sample["status"] == "ready"
    assert valid_public_ai_summary(to_public_ai_summary(sample))
    assert all(120 <= len(section["body"]) <= 260 for section in sample["sections"])
    assert not store.path("ai-summary").exists()
    store.write("ai-summary", {**sample, **previous(now), "snapshot_hash": summary_snapshot_hash(build_summary_snapshot(model))})
    assert build_ai_summary(model, store, now=now, enabled=False)["status"] == "cached"
    unchanged = build_ai_summary(model, store, now=bj(7, "22:00"), enabled=True)
    assert unchanged["status"] == "cached" and unchanged["generated_at_utc"] == sample["generated_at_utc"]
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    assert build_ai_summary(model, store, now=now, enabled=True)["status"] == "cached"


def test_no_save_state_returns_report_without_writing_cache(model, tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEY)
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: response())
    store = StateStore(tmp_path)
    report = build_ai_summary(model, store, now=bj(7, "18:00"), save_state=False)
    assert report["status"] == "ready"
    assert not store.path("ai-summary").exists()


def test_system_prompt_documents_yield_curve_slow_variable_boundary_without_schema_change():
    from mfc.ai_summary import LEGACY_REPORT_FIELDS, REPORT_FIELDS, SCHEMA_VERSION, SYSTEM_PROMPT

    assert SCHEMA_VERSION == 3
    assert V3_FIELDS == ("plain_takeaway", "three_lines_brief", "watchpoints")
    assert REPORT_FIELDS == (*LEGACY_REPORT_FIELDS, *V3_FIELDS)
    assert "yield_curve_2y10y" in SYSTEM_PROMPT
    assert "不计入" in SYSTEM_PROMPT and "FSI" in SYSTEM_PROMPT and "LPI" in SYSTEM_PROMPT
    assert "倒挂中" in SYSTEM_PROMPT and "贴近倒挂" in SYSTEM_PROMPT and "刚解倒挂观察期" in SYSTEM_PROMPT
    assert "正斜率" in SYSTEM_PROMPT

