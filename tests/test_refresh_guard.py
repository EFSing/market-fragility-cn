import json
from pathlib import Path

import pytest

from mfc.pipeline import run_build
from scripts.refresh_guard import MODULE_IDS, GuardError, check_retry, main, validate_html


def test_guard_accepts_actual_dashboard_build(tmp_path, stamp):
    path = tmp_path / "dashboard.html"
    report = run_build(path, tmp_path / "data", fixture=True, save_state=False, as_of=stamp.date())
    validated = validate_html(path)
    assert len(MODULE_IDS) == 24 and "dark-pool-dix" in MODULE_IDS
    assert validated.healthy_sources == sum(
        record.status.value in {"live", "cached"} for record in report.health.values()
    )
    assert validated.content == path.read_bytes()
    assert validated.size == len(validated.content)
    with pytest.raises(GuardError, match="实网|公开来源"):
        validate_html(path, require_live=True)


@pytest.mark.parametrize("mutate", [
    lambda model: model["modules"].pop(),
    lambda model: model["modules"].__setitem__(0, model["modules"][1]),
    lambda model: model["modules"].__setitem__(0, {"id": "different"}),
])
def test_guard_requires_all_expected_model_module_ids(publish_page, mutate):
    assert main(["validate-html", "--html", str(publish_page(update_model=mutate))]) != 0


def test_guard_requires_rendered_sections_too(publish_page):
    for module in ("fsi", "dark-pool-dix"):
        assert main(["validate-html", "--html", str(publish_page(omit_section=module))]) != 0


@pytest.mark.parametrize("text", ["<p>异常NaN基点</p>", "<p>摘要 undefined</p>", "<p>&#78;aN</p>"])
def test_guard_rejects_visible_bare_placeholders(publish_page, text):
    assert main(["validate-html", "--html", str(publish_page(extra_text=text))]) != 0


def test_guard_allows_script_keywords_but_rejects_false_json_numbers(publish_page):
    html = publish_page(extra_text="<script>if (typeof source === 'undefined') console.log(NaN);</script>")
    assert validate_html(html).healthy_sources == 12
    for token in ("NaN", "Infinity", "1e999", "undefined"):
        corrupt = publish_page(literal_json='{"score":' + token + "}")
        assert main(["validate-html", "--html", str(corrupt)]) != 0


def test_count_uses_distinct_valid_rows_and_ignores_forged_summary(publish_page):
    def invalidate(model):
        model["health"]["summary"] = {"live": 1000, "cached": 1000}
        rows = model["health"]["rows"]
        for row in rows[:3]:
            row["status"] = "unavailable"
        rows[3]["fetched_at"] = None
        rows[4]["observation_date"] = "2026-12-08"
        rows[5]["id"] = rows[6]["id"]
    page = publish_page(update_model=invalidate)
    with pytest.raises(GuardError, match="仅 6 项"):
        validate_html(page)
    assert validate_html(page, min_live_or_cached=6).healthy_sources == 6
    assert main(["validate-html", "--html", str(page), "--min-live-or-cached", "0"]) != 0


def test_all_sources_unavailable_is_refused_even_at_minimum_one(publish_page):
    def all_failed(model):
        for row in model["health"]["rows"]:
            row["status"] = "unavailable"
    assert main(["validate-html", "--html", str(publish_page(update_model=all_failed)),
                 "--min-live-or-cached", "1"]) == 1


def test_missing_empty_duplicate_model_and_truncated_documents_are_rejected(publish_page, tmp_path):
    assert main(["validate-html", "--html", str(tmp_path / "absent.html")]) == 1
    page = publish_page()
    original = page.read_text(encoding="utf-8")
    for text in ("", original.replace("</html>", ""), original.replace("</body>", '<script id="mfc-view-model"></script></body>')):
        page.write_text(text, encoding="utf-8")
        assert main(["validate-html", "--html", str(page)]) == 1


def _status(**entries):
    return {id_: {"status": state} for id_, state in entries.items()}


@pytest.mark.parametrize("attempt,delay", [(1, 300), (2, 900), (3, 1800), (4, 0)])
def test_retry_thresholds_apply_only_to_new_degradation(attempt, delay):
    before = _status(fail="live", fallback="live", lag="live", other="cached", absent="live")
    after = _status(fail="unavailable", fallback="cached", lag="stale", other="unavailable", new="unavailable")
    retry = check_retry(before, after, attempt)
    assert retry.degraded_sources == ("fail", "fallback")
    assert (retry.retry, retry.delay_seconds) == (bool(delay), delay)


def test_retry_runtime_limits_and_key_subset(tmp_path, capsys):
    before, after = tmp_path / "before.json", tmp_path / "after.json"
    before.write_text(json.dumps(_status(a="live", b="live")), encoding="utf-8")
    after.write_text(json.dumps(_status(a="stale", b="unavailable")), encoding="utf-8")
    base = ["check-retry", "--before", str(before), "--after", str(after)]
    assert main([*base, "--attempt", "1", "--sources", "a"]) == 0
    assert json.loads(capsys.readouterr().out) == {"retry": False, "delay_seconds": 0, "degraded_sources": []}
    assert main([*base, "--attempt", "2", "--sources", "b", "--format", "delay"]) == 0
    assert capsys.readouterr().out.strip() == "900"
    assert main([*base, "--attempt", "2", "--max-attempts", "1", "--format", "delay"]) == 0
    assert capsys.readouterr().out.strip() == "0"
    assert main([*base, "--attempt", "1", "--max-attempts", "4"]) != 0


def test_vps_files_use_lf_and_requested_unit_limits():
    root = Path(__file__).resolve().parents[1] / "deploy" / "vps"
    for path in (*root.glob("*.sh"), *root.glob("*.service"), *root.glob("*.timer")):
        assert b"\r" not in path.read_bytes()
    service = (root / "market-fragility-cn.service").read_text(encoding="utf-8")
    for setting in ("MemoryMax=512M", "TimeoutStartSec=15min", "Nice=10",
                    "EnvironmentFile=-/etc/market-fragility-cn.env"):
        assert setting in service
    timer = (root / "market-fragility-cn.timer").read_text(encoding="utf-8")
    for setting in ("OnCalendar=hourly", "OnCalendar=Tue..Sat *-*-* 08:10:00 Asia/Shanghai",
                    "RandomizedDelaySec=120", "Persistent=true"):
        assert setting in timer
    hourly = (root / "run-hourly.sh").read_text(encoding="utf-8")
    assert '--ai-summary-output "$work/ai-summary.json"' in hourly
    assert '--include-ai-summary "$work/ai-summary.json"' in hourly
