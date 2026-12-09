import gzip
import json
import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from mfc import gdrive_archive as archive
from mfc.ai_summary import BEIJING, PUBLIC_FIELDS, _fixture_summary, to_public_ai_summary
from mfc.pipeline import run_build


def beijing(hour, day=9, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=BEIJING)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    for name in ("MFCN_RCLONE_REMOTE", "MFCN_GDRIVE_ROOT", "MFCN_RCLONE_LOCK_FILE",
                 "MFCN_ARCHIVE_LOCAL_RETENTION_DAYS", "RCLONE_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    data = tmp_path / "data"
    snapshot = tmp_path / "snapshot.json"
    html = tmp_path / "index.html"
    summary = tmp_path / "public.json"
    html.write_bytes("<!doctype html><title>研究看板</title>\r\n".encode())

    def run(**kwargs):
        return archive.archive_gdrive(data, html=html, snapshot=snapshot, ai_summary=summary, **kwargs)

    def report(generated=None, trigger="scheduled_morning", **overrides):
        generated = generated or beijing(8)
        payload = to_public_ai_summary(_fixture_summary("2026-12-09", generated))
        payload.update(trigger=trigger, **overrides)
        write_json(summary, payload)
        return payload

    def snap(value=1):
        m = {"as_of": "2026-12-09", "built_at": {"beijing": beijing(8).isoformat()}, "modules": [],
             "health": {"total": 1, "summary": {"live": 0, "cached": 0, "stale": 1, "unavailable": 0},
                        "rows": [{"id": "fred:DEX", "status": "stale", "observation_date": "2026-12-07",
                                  "issue_zh": "缓存回退", "diagnostic": "本地路径和异常 sk-secret12345"}]}}
        payload = archive.build_research_snapshot(m)
        payload["snapshot"]["fsi"]["value"] = value
        write_json(snapshot, payload)
        return payload

    calls = []

    def fake_copy(command, **options):
        staged = Path(command[2])
        calls.append((command, options, [p.relative_to(staged).as_posix() for p in staged.rglob("*") if p.is_file()]))

    monkeypatch.setattr(archive.subprocess, "run", fake_copy)
    snap()
    return SimpleNamespace(data=data, html=html, summary=summary, snapshot=snapshot, run=run, report=report, snap=snap,
                           calls=calls, stage=data / "archive-stage", state=data / ".refresh/gdrive-archive-state.json")


def test_first_sync_packages_four_artifact_types(inputs):
    report = inputs.report()
    for name in archive.HISTORY_FILES:
        write_json(inputs.data / name, {"sample": {"source": "sample", "status": "cached",
                                                  "error": "sk-secret12345 at /opt/app/.env"}} if name == "health.json"
                   else {"history": [42]})
    write_json(inputs.data / "fred-cache/cached.json", {"private_key": "not an archive input"})
    write_json(inputs.data / ".state.tmp", {"value": "not an archive input"})
    write_json(inputs.data / "ai-summary.json", {"reasoning_content": "local only"})

    result = inputs.run(now=beijing(9))

    assert result == archive.ArchiveResult("synced", 1, 1, 1, 7)
    command, options, files = inputs.calls[0]
    assert command == ["rclone", "copy", str(inputs.stage), "gdrive:MarketFragility", "--transfers=2", "--checkers=2",
                       "--exclude", ".*.tmp"]
    assert options == {"check": True, "timeout": 300, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    assert set(files) == {f"state/{name}" for name in (*archive.HISTORY_FILES, "ai-summary.json")} | {
        "ai-summary/2026-12-09/080000_scheduled_morning.json", "daily-snapshots/2026-12-09/snapshot.json",
        "daily-html/2026-12-09.html.gz",
    }
    assert read_json(inputs.stage / "ai-summary/2026-12-09/080000_scheduled_morning.json") == report
    assert read_json(inputs.stage / "state/ai-summary.json") == report
    staged_health = read_json(inputs.stage / "state/health.json")
    assert staged_health["sample"]["error"] is None
    snap = read_json(inputs.stage / "daily-snapshots/2026-12-09/snapshot.json")
    assert snap == read_json(inputs.snapshot)
    assert snap["snapshot"]["fsi"]["value"] == 1
    assert snap["health"] == {"total_sources": 1, "status_counts": {"live": 0, "cached": 0, "stale": 1, "unavailable": 0},
                              "built_at_beijing": beijing(8).isoformat(), "as_of_utc": "2026-12-09",
                              "degraded_sources": [{"id": "fred:DEX", "status": "stale", "observation_date": "2026-12-07"}]}
    compressed = (inputs.stage / "daily-html/2026-12-09.html.gz").read_bytes()
    assert gzip.decompress(compressed) == inputs.html.read_bytes()
    assert compressed[4:8] == b"\x00" * 4
    state = read_json(inputs.state)
    assert state["last_daily_date"] == "2026-12-09"
    assert state["last_daily_hour_bj"] == 9
    assert state["last_daily_sync_utc"] == "2026-12-09T01:00:00+00:00"
    assert len(state["archived_ai_hashes"]) == 1


def test_cached_display_does_not_trigger_second_sync(inputs):
    report = inputs.report()
    inputs.run(now=beijing(9))
    before = inputs.state.read_bytes()
    write_json(inputs.summary, {**report, "status": "cached", "status_zh": "沿用缓存", "stale_report": True})
    inputs.html.unlink()
    inputs.snapshot.unlink()

    assert inputs.run(now=beijing(21)).status == "skipped"
    assert len(inputs.calls) == 1
    assert inputs.state.read_bytes() == before


def test_new_report_versions_and_same_second_collision(inputs):
    morning = inputs.report()
    inputs.run(now=beijing(8))
    upgrade = inputs.report(beijing(12), trigger="alert/upgrade:1")
    assert inputs.run(now=beijing(12)).status == "synced"
    evening = inputs.report(beijing(18), trigger="scheduled_evening")
    assert inputs.run(now=beijing(18)).status == "synced"
    edited = inputs.report(beijing(18), trigger="scheduled_evening", headline=evening["headline"] + "更新")
    assert inputs.run(now=beijing(18, minute=1)).status == "synced"

    directory = inputs.stage / "ai-summary/2026-12-09"
    assert read_json(directory / "080000_scheduled_morning.json") == morning
    assert read_json(directory / "120000_alertupgrade1.json") == upgrade
    assert read_json(directory / "180000_scheduled_evening.json") == evening
    assert read_json(next(directory.glob("180000_scheduled_evening_*.json"))) == edited
    assert len(list(directory.iterdir())) == len(read_json(inputs.state)["archived_ai_hashes"]) == 4


def test_beijing_late_snapshot_refreshes_once(inputs):
    inputs.run(now=beijing(20))
    expected = inputs.snap(2)
    inputs.html.write_bytes(b"new page")
    assert inputs.run(now=beijing(21, minute=59)).status == "skipped"
    assert inputs.run(now=beijing(22)).status == "synced"
    assert inputs.run(now=beijing(23)).status == "skipped"
    assert len(inputs.calls) == 2
    assert read_json(inputs.stage / "daily-snapshots/2026-12-09/snapshot.json") == expected
    assert gzip.decompress((inputs.stage / "daily-html/2026-12-09.html.gz").read_bytes()) == b"new page"


@pytest.mark.parametrize("extra", [
    {"headline": "模型输出长文本，禁止归档 sk-secret12345"},
    {"headline": "模型输出长文本，禁止归档 -----BEGIN RSA PRIVATE KEY-----"},
    {"reasoning_content": "private chain"},
    {"slot_key": "non-public field"},
    {"status": "unavailable"},
    {"generated_at_beijing": "2026-12-09"},
])
def test_invalid_ai_report_is_excluded_from_both_locations(inputs, extra):
    inputs.report(**extra)

    assert inputs.run(now=beijing(9)).ai_reports == 0
    assert not (inputs.stage / "ai-summary").exists()
    assert not (inputs.stage / "state/ai-summary.json").exists()
    assert read_json(inputs.state)["archived_ai_hashes"] == []


@pytest.mark.parametrize("args", [
    {"remote": "gdrive:other"}, {"remote": "gdrive\n"}, {"remote": "-gdrive"},
    {"root": "Research/../other"}, {"root": "Research:other"}, {"root": "Research\\other"},
    {"root": "Research\nother"}, {"root": "/Research"}, {"root": "Research//other"}, {"retention_days": 0},
])
def test_invalid_archive_config(inputs, args):
    with pytest.raises(ValueError):
        inputs.run(now=beijing(9), **args)
    assert inputs.calls == []


def test_dry_run_has_separate_staging_and_preserves_state(inputs):
    report = inputs.report()
    result = inputs.run(now=beijing(9), dry_run=True)
    assert result.status == "dry-run" and result.ai_reports == 1
    assert not inputs.state.exists() and not inputs.stage.exists()
    assert inputs.calls[0][0][-1] == "--dry-run"
    assert "state/ai-summary.json" in inputs.calls[0][2]
    assert not Path(inputs.calls[0][0][2]).parent.exists()

    inputs.run(now=beijing(9))
    before = inputs.state.read_bytes()
    inputs.report(beijing(10), trigger="alert_upgrade")
    assert inputs.run(now=beijing(10), dry_run=True).status == "dry-run"
    assert inputs.state.read_bytes() == before
    assert read_json(inputs.stage / "state/ai-summary.json") == report
    assert inputs.run(now=beijing(10)).status == "synced"


def test_retention_prunes_three_categories_after_sync(inputs, monkeypatch):
    monkeypatch.setenv("MFCN_ARCHIVE_LOCAL_RETENTION_DAYS", "2")
    for day in (7, 8, 9):
        inputs.report(beijing(9, day))
        inputs.run(now=beijing(9, day))

    for category in ("ai-summary", "daily-snapshots", "daily-html"):
        assert [path.name[:10] for path in sorted((inputs.stage / category).iterdir())] == ["2026-12-08", "2026-12-09"]
    command, _, files = inputs.calls[-1]
    assert command[1] == "copy" and "daily-html/2026-12-07.html.gz" in files
    assert len(read_json(inputs.state)["archived_ai_hashes"]) == 3

    older_revision = inputs.report(beijing(9, 7), headline="更正此前的研究报告并保留原版以供核对。")
    uploads = []

    def capture(command, **_):
        for path in (Path(command[2]) / "ai-summary/2026-12-07").glob("*.json"):
            uploads.append((path.name, read_json(path)))

    monkeypatch.setattr(archive.subprocess, "run", capture)
    assert inputs.run(now=beijing(10)).status == "synced"
    [(name, contents)] = uploads
    assert name.startswith("090000_scheduled_morning_") and contents == older_revision


def test_failed_sync_retries_staged_reports_without_advancing_state(inputs, monkeypatch):
    inputs.report()
    original = archive.subprocess.run

    def fail(command, **_):
        raise subprocess.CalledProcessError(7, command, stderr="sk-must-never-echo")

    monkeypatch.setattr(archive.subprocess, "run", fail)
    with pytest.raises(archive.ArchiveError, match="退出码 7") as error:
        inputs.run(now=beijing(9))
    assert "sk-must-never-echo" not in str(error.value)
    assert not inputs.state.exists()

    monkeypatch.setattr(archive.subprocess, "run", original)
    inputs.report(beijing(10), trigger="alert_upgrade")
    assert inputs.run(now=beijing(10)).ai_reports == 2
    assert len(read_json(inputs.state)["archived_ai_hashes"]) == 2


def test_shared_lock_defaults_to_config_sibling_and_fails_fast_when_busy(inputs, tmp_path, monkeypatch):
    config = tmp_path / "shared/rclone.conf"
    lock = config.with_name("rclone.lock")
    monkeypatch.setenv("RCLONE_CONFIG", str(config))
    with archive._exclusive_lock(lock, "already held"):
        with pytest.raises(archive.ArchiveError, match="共享 rclone 锁"):
            inputs.run(now=beijing(9))
    assert not inputs.state.exists() and not inputs.calls
    assert inputs.run(now=beijing(9)).status == "synced"
    assert lock.is_file()
    assert not (inputs.data / ".refresh/rclone.lock").exists()


def test_archived_hash_journal_keeps_last_two_hundred_in_order(inputs):
    previous = [f"hash_{index}" for index in range(200)]
    write_json(inputs.state, {"archived_ai_hashes": [previous[0], *previous]})
    inputs.report()
    inputs.run(now=beijing(9))
    hashes = read_json(inputs.state)["archived_ai_hashes"]
    assert len(hashes) == 200 and hashes[:-1] == previous[1:]
    assert len(hashes[-1]) == 64


def test_retained_files_do_not_reenter_full_hash_journal(inputs):
    old = inputs.report()
    archived_file = inputs.stage / "ai-summary/2026-12-09/080000_scheduled_morning.json"
    write_json(archived_file, old)
    os.utime(archived_file, (1_700_000_000, 1_700_000_000))
    previous = [f"hash_{index}" for index in range(200)]
    write_json(inputs.state, {"last_daily_date": "2026-12-09", "last_daily_hour_bj": 9, "archived_ai_hashes": previous})
    inputs.summary.unlink()

    assert inputs.run(now=beijing(10), force=True).status == "synced"
    assert read_json(inputs.state)["archived_ai_hashes"] == previous


def test_contaminated_staging_is_never_copied(inputs):
    write_json(inputs.stage / "fred-cache/private.json", {"secret": "never upload"})
    with pytest.raises(archive.ArchiveError, match="白名单"):
        inputs.run(now=beijing(9))
    assert inputs.calls == []


def test_fixture_build_cli_writes_sanitized_snapshot(tmp_path, inputs, monkeypatch):
    from scripts import archive_gdrive, build

    snapshot = tmp_path / "snapshot.json"
    data = tmp_path / "data"
    output = tmp_path / "index.html"
    ai = tmp_path / "public.json"
    monkeypatch.setattr(sys, "argv", ["build", "--fixture", "--no-save-state", "--data-dir", str(data),
                                    "--output", str(output), "--ai-summary-output", str(ai),
                                    "--snapshot-output", str(snapshot)])
    assert build.main() == 0
    payload = read_json(snapshot)
    assert len(payload["snapshot"]["fragility_chain"]["stages"]) > 0
    assert date.fromisoformat(payload["health"]["as_of_utc"])
    assert payload["health"]["built_at_beijing"].endswith("+08:00")
    assert sum(payload["health"]["status_counts"].values()) == payload["health"]["total_sources"]
    assert all(set(row) == {"id", "status", "observation_date"} for row in payload["health"]["degraded_sources"])
    assert output.exists() and set(read_json(ai)) == set(PUBLIC_FIELDS) and not data.exists()
    monkeypatch.setattr(sys, "argv", ["archive", "--data-dir", str(data), "--html", str(output),
                                    "--snapshot", str(snapshot), "--ai-summary", str(ai), "--dry-run"])
    assert archive_gdrive.main() == 0
    assert inputs.calls[-1][0][-1] == "--dry-run"
    assert not inputs.state.exists() and not inputs.stage.exists()


@pytest.mark.parametrize("conflict", ["page", "summary", "health"])
def test_snapshot_output_cannot_overwrite_existing_build_output_or_state(tmp_path, conflict):
    data = tmp_path / "data"
    page, summary = tmp_path / "index.html", tmp_path / "ai.json"
    paths = {"page": page, "summary": summary, "health": data / "health.json"}
    with pytest.raises(ValueError, match="研究快照必须使用独立"):
        run_build(page, data, fixture=True, ai_summary_output=summary, snapshot_output=paths[conflict])
