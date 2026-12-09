from datetime import UTC, datetime, timedelta
import hashlib
import json
from types import SimpleNamespace

import pytest
import requests

from mfc.ai_summary import (BEIJING, PUBLIC_FIELDS, SummarySettings, build_ai_summary, build_summary_snapshot,
                            contains_private_text, decide_refresh, is_off_peak_beijing, parse_summary_content,
                            summary_snapshot_hash, to_public_ai_summary)
from mfc.state_store import StateStore

KEY = "test-summary-credential"
REPORT = {
    "tone": "yellow", "verdict_tag": "局部偏紧",
    "headline": "市场资金面局部偏紧，暗池买盘仍有承接，接下来观察融资成本会不会连续抬升，以及压力是否传到信用市场。",
    "key_changes": [
        "先观察隔夜融资成本与银行准备金，如果融资价格连续抬升、准备金同时继续下降，就需要留意局部压力是否正在扩散。",
        "暗池买入指数和五日均线可以一起看。两项读数都下降时，大资金逢低买入的力度可能变弱，需要结合标普的波动表现观察。",
    ],
    "upcoming_risks": "未来一到两周留意国债集中结算，如果现金流向财政部账户的同时隔夜借钱持续变贵，可以跟踪信用利差是否开始扩大。",
    "watch_checklist": ["观察隔夜融资价差有无连续抬升。", "观察暗池买入指数与均线是否一起下行。"],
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
    ("06:59:59", "07:00", "08:55", "morning_window", 8, 12),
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
        final = "08:54:59" if trigger == "morning_window" else "23:55"
        assert decision(bj(day, final), prev=prior).trigger == trigger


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
    assert "private" not in canonical
    model["built_at"] = {"utc": "2026-12-07T20:00:00+00:00"}
    model["health"]["rows"][0]["diagnostic"] = "new private details"
    assert summary_snapshot_hash(build_summary_snapshot(model)) == first
    model["health"]["rows"][0]["status"] = "live"
    assert summary_snapshot_hash(build_summary_snapshot(model)) != first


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
    headline = "暗池承接转弱，市场进入 risk-off 阶段。"

    def post(url, **kwargs):
        seen.append((url, kwargs))
        return response({**REPORT, "headline": f"  {headline}\n"})

    monkeypatch.setattr(requests, "post", post)
    store = StateStore(tmp_path)
    record = build_ai_summary(model, store, force=True, now=bj(7, "09:05"))
    [(url, request)] = seen
    assert url == "https://example.test/v1/chat/completions"
    assert request["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert request["timeout"] == 300 and request["json"]["max_tokens"] == 512
    assert "response_format" not in request["json"]
    if "reasoner" in model_name:
        assert "temperature" not in request["json"]
    else:
        assert request["json"]["temperature"] == .3
    public = to_public_ai_summary(record)
    assert set(public) == set(PUBLIC_FIELDS) and public["status"] == "ready"
    assert public["trigger"] == "manual" and not public["off_peak"]
    assert public["headline"] == headline
    assert store.read("ai-summary") == record and len(record["snapshot_hash"]) == 64
    for serialized in (json.dumps(public), store.path("ai-summary").read_text(encoding="utf-8")):
        assert all(private not in serialized for private in (KEY, "reasoning_content", "private analysis"))


def test_parser_extracts_fenced_object_and_rejects_wrong_schema():
    encoded = json.dumps(REPORT, ensure_ascii=False)
    assert parse_summary_content(f"```json\n{encoded}\n```\n") == REPORT
    for invalid in (None, "arbitrary text", "{ invalid JSON }", json.dumps({**REPORT, "tone": "blue"}),
                    json.dumps({**REPORT, "headline": "太短"}), json.dumps({**REPORT, "extra": "field"})):
        with pytest.raises(ValueError):
            parse_summary_content(invalid)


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


@pytest.mark.parametrize("tag,headline,key_change,upcoming,watch,count", [
    (2, 10, 10, 10, 6, 1), (20, 240, 300, 360, 240, 5),
])
def test_parser_accepts_new_length_bounds_and_strips_whitespace(tag, headline, key_change, upcoming, watch, count):
    report = {
        "tone": "yellow", "verdict_tag": "偏" * tag, "headline": "紧" * headline,
        "key_changes": ["变" * key_change] * count, "upcoming_risks": "险" * upcoming,
        "watch_checklist": ["看" * watch] * count,
    }
    padded = {key: [f" {item}\t" for item in value] if isinstance(value, list) else f"\n{value}  "
              for key, value in report.items()}
    assert parse_summary_content(json.dumps(padded, ensure_ascii=False)) == report


@pytest.mark.parametrize("key,invalid", [
    ("verdict_tag", "偏" * 21), ("headline", "紧" * 241),
    ("key_changes", []), ("key_changes", ["变" * 301]), ("key_changes", ["变" * 10] * 6),
    ("upcoming_risks", "险" * 361), ("watch_checklist", ["看" * 5]), ("watch_checklist", ["看" * 241]),
])
def test_parser_rejects_reports_outside_defensive_bounds(key, invalid):
    with pytest.raises(ValueError, match="长度无效"):
        parse_summary_content(json.dumps({**REPORT, key: invalid}, ensure_ascii=False))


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
        return response({**REPORT, "watch_checklist": [KEY, "观察暗池承接力度"]})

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
    assert SummarySettings.from_env().timeout == 90
    assert build_ai_summary(model, store, now=now, force=True)["trigger"] == "disabled"
    sample = build_ai_summary(model, store, now=now, fixture=True, force=True)
    assert sample["model"] == "deepseek-reasoner（演练样例）" and sample["status"] == "ready"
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
