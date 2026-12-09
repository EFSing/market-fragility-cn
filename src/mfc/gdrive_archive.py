"""Stage and incrementally archive the public research artifacts of a published build."""

import gzip
import json
import os
import re
import subprocess
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import category

from .ai_summary import (BEIJING, build_summary_snapshot, contains_private_text, summary_snapshot_hash,
                         to_public_ai_summary, valid_public_ai_summary)
from .models import SourceStatus, utc_now
from .state_store import atomic_binary, atomic_text

if os.name == "nt":
    import msvcrt
else:
    import fcntl

HISTORY_FILES = ("dix-history.json", "gex-history.json", "spy-concentration-history.json",
                 "chain-state.json", "dash-state.json", "health.json")
STATE_FILES = (*HISTORY_FILES, "ai-summary.json")
HEALTH_FIELDS = ("source", "status", "observation_date", "fetched_at", "checked_at", "frequency", "delay_days")
ISO_DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
STAGED_PATH = re.compile(rf"daily-html/{ISO_DAY}\.html\.gz|daily-snapshots/{ISO_DAY}/snapshot\.json"
                         rf"|ai-summary/{ISO_DAY}/[0-9]{{6}}_[A-Za-z0-9_-]+\.json")
STAGED_STATE_PATHS = {f"state/{name}" for name in STATE_FILES}
AI_HASH_LIMIT = 200


class ArchiveError(RuntimeError):
    pass


class ArchiveConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ArchiveResult:
    status: str
    ai_reports: int = 0
    daily_snapshots: int = 0
    daily_html: int = 0
    state_files: int = 0


def build_research_snapshot(view_model: dict) -> dict:
    snapshot = build_summary_snapshot(view_model)
    snapshot.pop("health_summary")
    health = view_model["health"]
    return {
        "snapshot": snapshot,
        "health": {
            "total_sources": health["total"],
            "status_counts": {status.value: health["summary"][status.value] for status in SourceStatus},
            "built_at_beijing": view_model["built_at"]["beijing"],
            "as_of_utc": view_model["as_of"],
            "degraded_sources": [
                {key: row[key] for key in ("id", "status", "observation_date")}
                for row in health["rows"] if row["status"] != SourceStatus.LIVE
            ],
        },
    }


def _destination(remote: str | None, root: str | None) -> str:
    remote = remote if remote is not None else os.getenv("MFCN_RCLONE_REMOTE", "gdrive")
    root = root if root is not None else os.getenv("MFCN_GDRIVE_ROOT", "MarketFragility")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. -]*", remote):
        raise ArchiveConfigError("MFCN_RCLONE_REMOTE 必须是有效的 rclone 远程名称。")
    if (any(not part.strip() or part.strip() == "." or ".." in part for part in root.split("/"))
            or any(char in ":\\" or category(char) == "Cc" for char in root)):
        raise ArchiveConfigError("MFCN_GDRIVE_ROOT 必须是有效的相对目录。")
    return f"{remote}:{root}"


def _retention_days(value: int | None) -> int:
    if value is None:
        raw = os.getenv("MFCN_ARCHIVE_LOCAL_RETENTION_DAYS", "7")
        try:
            value = int(raw) if re.fullmatch(r"[0-9]+", raw) else 0
        except ValueError:
            value = 0
    if type(value) is not int or value < 1:
        raise ArchiveConfigError("MFCN_ARCHIVE_LOCAL_RETENTION_DAYS 必须是正整数。")
    return value


@contextmanager
def _exclusive_lock(path: Path, error_message: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ArchiveError(error_message) from None
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _write_json(path: Path, payload) -> None:
    with atomic_text(path) as file:
        json.dump(payload, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        file.write("\n")


def _ai_report(path: Path | str | None, api_key: str) -> tuple[dict, datetime] | None:
    if path is None:
        return None
    try:
        raw = Path(path).read_text(encoding="utf-8")
        report = json.loads(raw)
        if (not isinstance(report, dict) or report.get("status") not in ("ready", "cached")
                or contains_private_text(raw, api_key) or contains_private_text(report, api_key)
                or not valid_public_ai_summary(report)):
            return None
        timestamp = report["generated_at_beijing"]
        if len(timestamp) < 19:
            return None
        generated = datetime.fromisoformat(timestamp)
    except (FileNotFoundError, ValueError, RecursionError):
        return None
    if generated.utcoffset() is None:
        generated = generated.replace(tzinfo=BEIJING)
    return to_public_ai_summary(report), generated.astimezone(BEIJING)


def _report_hash(report: dict) -> str:
    # Cached displays change these fields without generating a new report.
    return summary_snapshot_hash({key: value for key, value in report.items()
                                  if key not in ("status", "status_zh", "stale_report")})


def _stage_report(stage: Path, report: dict, generated: datetime, digest: str, pruned_before: str,
                  api_key: str) -> None:
    day = generated.date().isoformat()
    trigger = re.sub(r"[^A-Za-z0-9_-]", "", report["trigger"])[:96] or "report"
    folder = stage / "ai-summary" / day
    stem = f"{generated:%H%M%S}_{trigger}"
    base = folder / f"{stem}.json"
    versioned = folder / f"{stem}_{digest}.json"
    for path in (base, versioned):
        existing = _ai_report(path, api_key)
        if existing and _report_hash(existing[0]) == digest:
            return
    if versioned.exists():
        raise ArchiveError("AI 总结归档文件名冲突。")
    # An older base name may still exist in Drive after local retention removed it.
    target = versioned if base.exists() or day < pruned_before else base
    _write_json(target, report)


def _stage_daily(stage: Path, day: str, html: Path, snapshot: Path, api_key: str) -> None:
    raw = snapshot.read_text(encoding="utf-8")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or contains_private_text(raw, api_key) or contains_private_text(payload, api_key):
        raise ArchiveError("研究快照包含无效数据或敏感内容。")
    with html.open("rb") as source, atomic_binary(stage / "daily-html" / f"{day}.html.gz") as target:
        with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=6, mtime=0) as compressed:
            for line in source:
                if contains_private_text(line.decode("utf-8"), api_key):
                    raise ArchiveError("已发布页面包含敏感内容，归档已停止。")
                compressed.write(line)
    _write_json(stage / "daily-snapshots" / day / "snapshot.json", payload)


def _linked(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _stage_history(stage: Path, data_dir: Path, report: dict | None, api_key: str) -> None:
    for name in HISTORY_FILES:
        source, target = data_dir / name, stage / "state" / name
        if _linked(source) or not source.is_file():
            target.unlink(missing_ok=True)
            continue
        raw = source.read_text(encoding="utf-8")
        payload = json.loads(raw)
        if name == "health.json" and isinstance(payload, dict):
            # Keep the restorable health schema, with exception text removed at the source.
            payload = {key: {**{field: row.get(field) for field in HEALTH_FIELDS}, "error": None}
                       for key, row in payload.items() if isinstance(row, dict)}
            raw = json.dumps(payload, ensure_ascii=False)
        if (not isinstance(payload, (dict, list)) or contains_private_text(raw, api_key)
                or contains_private_text(payload, api_key)):
            raise ArchiveError("历史状态包含无效数据或敏感内容。")
        _write_json(target, payload)
    summary = stage / "state" / "ai-summary.json"
    if report is None:
        summary.unlink(missing_ok=True)
    else:
        _write_json(summary, report)


def _stage_files(stage: Path) -> list[Path]:
    def raise_walk_error(error: OSError):
        raise error

    if _linked(stage):
        raise ArchiveError("归档暂存目录含有链接。")
    files = []
    for folder, dirs, names in stage.walk(on_error=raise_walk_error) if stage.exists() else ():
        if any(_linked(folder / name) for name in dirs):
            raise ArchiveError("归档暂存目录含有链接。")
        for name in names:
            path = folder / name
            relative = path.relative_to(stage).as_posix()
            if _linked(path) or not path.is_file():
                raise ArchiveError("归档暂存目录含有特殊文件。")
            if fnmatchcase(name, ".*.tmp"):
                continue
            if not STAGED_PATH.fullmatch(relative) and relative not in STAGED_STATE_PATHS:
                raise ArchiveError("归档暂存目录含有白名单以外的文件。")
            files.append(path)
    return files


def _copy_to_drive(stage: Path, destination: str, lock_file: Path, *, dry_run: bool) -> None:
    command = ["rclone", "copy", str(stage), destination, "--transfers=2", "--checkers=2", "--exclude", ".*.tmp"]
    if dry_run:
        command.append("--dry-run")
    with _exclusive_lock(lock_file, "共享 rclone 锁当前不可用，后续构建会重试归档。"):
        try:
            subprocess.run(command, check=True, timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise ArchiveError("Google Drive 归档超过 300 秒。") from None
        except subprocess.CalledProcessError as error:
            raise ArchiveError(f"rclone 归档失败（退出码 {error.returncode}）。") from None
        except OSError:
            raise ArchiveError("无法启动 rclone。") from None


def _get_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict):
        raise ArchiveError("Google Drive 归档节流状态无效。")
    return state


def _prune(stage: Path, files: list[Path], earliest: str) -> None:
    for path in files:
        parts = path.relative_to(stage).parts
        if parts[0] == "state" or parts[1][:10] >= earliest:
            continue
        path.unlink()
        if len(parts) == 3 and not any(path.parent.iterdir()):
            path.parent.rmdir()


def archive_gdrive(
    data_dir: Path | str, *, html: Path | str, snapshot: Path | str, ai_summary: Path | str | None = None,
    remote: str | None = None, root: str | None = None, lock_file: Path | str | None = None,
    retention_days: int | None = None, dry_run: bool = False, force: bool = False, now: datetime | None = None,
) -> ArchiveResult:
    data_dir = Path(data_dir)
    refresh = data_dir / ".refresh"
    state_path = refresh / "gdrive-archive-state.json"
    local_lock = refresh / "gdrive-archive.lock"
    destination = _destination(remote, root)
    retention_days = _retention_days(retention_days)
    config = os.getenv("RCLONE_CONFIG")
    configured_lock = lock_file if lock_file is not None else os.getenv("MFCN_RCLONE_LOCK_FILE")
    shared_lock = (Path(configured_lock) if configured_lock else
                   (Path(config).parent if config else refresh) / "rclone.lock")
    resolved_lock = shared_lock.resolve()
    reserved = {local_lock.resolve(), state_path.resolve()}
    if config:
        reserved.add(Path(config).resolve())
    if resolved_lock in reserved or resolved_lock.is_relative_to((data_dir / "archive-stage").resolve()):
        raise ArchiveConfigError("共享 rclone 锁必须独立于配置文件、本地归档状态和暂存目录。")
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    instant = now or utc_now()
    local = instant.replace(tzinfo=BEIJING) if instant.utcoffset() is None else instant.astimezone(BEIJING)
    day = local.date().isoformat()
    earliest = date.fromordinal(max(1, local.date().toordinal() - retention_days + 1)).isoformat()

    with _exclusive_lock(local_lock, "已有 Google Drive 归档任务运行。"):
        state = _get_state(state_path)
        archived_hashes = state.get("archived_ai_hashes", [])
        if not isinstance(archived_hashes, list) or any(not isinstance(item, str) for item in archived_hashes):
            raise ArchiveError("Google Drive 归档节流状态无效。")
        candidate = _ai_report(ai_summary, api_key)
        if candidate and candidate[0]["trigger"] == "fixture" and not dry_run:
            candidate = None
        digest = _report_hash(candidate[0]) if candidate else None
        late_daily = local.hour >= 22 and state.get("last_daily_hour_bj", 0) < 22
        new_report = digest is not None and digest not in archived_hashes
        if not (force or state.get("last_daily_date") != day or late_daily or new_report):
            return ArchiveResult("skipped")

        # A staged report newer than the last successful state write is still pending.
        checkpoint = state_path.stat().st_mtime_ns if state else 0
        pruned_before = max(state.get("ai_pruned_before", ""), earliest)
        scratch = TemporaryDirectory(prefix="gdrive-dry-run-", dir=refresh) if dry_run else nullcontext()
        with scratch as folder:
            stage = (Path(folder) if dry_run else data_dir) / "archive-stage"
            _stage_files(stage)
            if candidate and digest and (dry_run or new_report):
                _stage_report(stage, *candidate, digest, state.get("ai_pruned_before", ""), api_key)
            _stage_daily(stage, day, Path(html), Path(snapshot), api_key)
            _stage_history(stage, data_dir, candidate[0] if candidate else None, api_key)
            files = _stage_files(stage)
            ai_paths = [path for path in files if path.relative_to(stage).parts[0] == "ai-summary"]
            staged_hashes = []
            ordered_ai = sorted((path.stat().st_mtime_ns, path) for path in ai_paths)
            for staged_at, path in ordered_ai:
                staged = _ai_report(path, api_key)
                if staged is None:
                    raise ArchiveError("暂存的 AI 总结包含无效数据或敏感内容。")
                staged_digest = _report_hash(staged[0])
                if staged_at > checkpoint or (new_report and staged_digest == digest):
                    staged_hashes.append(staged_digest)
            _copy_to_drive(stage, destination, shared_lock, dry_run=dry_run)
            if not dry_run:
                hashes = list(dict.fromkeys([*archived_hashes, *staged_hashes]))[-AI_HASH_LIMIT:]
                _write_json(state_path, {"last_daily_date": day, "last_daily_hour_bj": local.hour,
                                         "last_daily_sync_utc": (local if now else utc_now()).astimezone(UTC).isoformat(),
                                         "archived_ai_hashes": hashes, "ai_pruned_before": pruned_before})
                _prune(stage, files, earliest)
            categories = [path.relative_to(stage).parts[0] for path in files]
            return ArchiveResult("dry-run" if dry_run else "synced", len(ai_paths), categories.count("daily-snapshots"),
                                 categories.count("daily-html"), categories.count("state"))
