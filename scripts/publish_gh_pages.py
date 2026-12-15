"""将已验证的静态看板作为全新的单个根提交发布。"""

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mfc._temporary import scratch_parent
from mfc.ai_summary import PUBLIC_FIELDS, SUPPORTED_SCHEMA_VERSIONS, contains_private_text, valid_public_ai_summary

if __package__:
    from .refresh_guard import (DEFAULT_MIN_HEALTHY, HEALTH_STATES, GuardError, _decode_object, _read_bounded,
                                health_statuses, read_health, validate_html)
else:
    from refresh_guard import (DEFAULT_MIN_HEALTHY, HEALTH_STATES, GuardError, _decode_object, _read_bounded,
                               health_statuses, read_health, validate_html)


class PublishError(RuntimeError):
    """静态页发布失败，诊断中不回显远端地址。"""


@dataclass(frozen=True, slots=True)
class Publication:
    commit: str
    branch: str
    files: tuple[str, ...]
    pushed: bool


_REPO_ENV = {
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_DIR", "GIT_GRAFT_FILE", "GIT_INDEX_FILE",
    "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX", "GIT_QUARANTINE_PATH", "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
}


def _git(directory: Path, operation: str, *args: str, timeout=40) -> str:
    environment = {key: value for key, value in os.environ.items() if key.upper() not in _REPO_ENV}
    environment["GIT_TERMINAL_PROMPT"] = "0"
    try:
        process = subprocess.run(
            ["git", *args], cwd=directory, env=environment, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PublishError(f"{operation}超时") from exc
    except OSError as exc:
        raise PublishError(f"无法执行 Git，检查 Git 是否已安装，操作为{operation}") from exc
    if process.returncode:
        raise PublishError(f"{operation}失败（Git 退出码 {process.returncode}）")
    return process.stdout.strip()


def _destination(repo: Path, remote: str, remote_url: str | None) -> str:
    if remote_url is None:
        if not remote or remote.startswith("-"):
            raise PublishError("远端名称无效")
        urls = _git(repo, "读取远端推送地址", "remote", "get-url", "--push", "--all", remote).splitlines()
        if len(urls) != 1:
            raise PublishError("远端须有唯一推送地址，可通过 --remote-url 显式指定")
        remote_url = urls[0]
    if not remote_url or remote_url.startswith("-") or any(char in remote_url for char in ("\r", "\n", "\x00")):
        raise PublishError("远端地址无效")
    path = Path(remote_url)
    if path.is_absolute():
        return str(path)
    if re.match(r"^[^/\\:]+:", remote_url):
        return remote_url
    return str((repo / path).resolve())


def _public_health(path: Path) -> str:
    states = health_statuses(read_health(path))
    counts = {status: sum(value == status for value in states.values()) for status in HEALTH_STATES}
    payload = {"schema_version": 1, "published_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
               "total_sources": len(states), "status_counts": counts}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"


def _public_ai_summary(path: Path) -> bytes:
    content = _read_bounded(path, 512 * 1024)
    try:
        raw = content.decode("utf-8")
        payload = _decode_object(raw, "AI 总结")
    except ValueError as exc:
        raise PublishError("AI 总结须为有效的 UTF-8 JSON 对象") from exc
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if contains_private_text(raw, api_key) or contains_private_text(payload, api_key):
        raise PublishError("AI 总结包含敏感内容")
    version = payload.get("schema_version")
    if type(version) is not int or version not in SUPPORTED_SCHEMA_VERSIONS:
        raise PublishError("AI 总结 schema_version 须为 2 或 3")
    if set(payload).difference(PUBLIC_FIELDS):
        raise PublishError("AI 总结包含非公开字段")
    if not valid_public_ai_summary(payload):
        raise PublishError("AI 总结字段或长度无效")
    # 发布已验证的对象，避免把解析时被重复键覆盖的原始内容写入产物。
    return (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def publish_gh_pages(
    html: Path | str, *, remote: str = "origin", remote_url: str | None = None,
    branch: str = "gh-pages", include_health: Path | str | None = None,
    include_ai_summary: Path | str | None = None,
    message: str = "Publish market fragility dashboard", dry_run: bool = False,
    min_live_or_cached: int = DEFAULT_MIN_HEALTHY, require_live: bool = False,
    repository: Path | None = None,
) -> Publication:
    repo = (repository or Path.cwd()).resolve()
    if not branch or branch.startswith(("-", "refs/")) or branch.casefold() in {"main", "master", "head"}:
        raise PublishError("发布分支无效或为主分支")
    if not message.strip():
        raise PublishError("提交消息不能为空")
    ref = f"refs/heads/{branch}"
    _git(repo, "校验发布分支名", "check-ref-format", ref)
    # 同一份通过门禁的字节直接用于提交，避免校验后重新读取被更换的文件。
    page = validate_html(html, min_live_or_cached, require_live=require_live)
    published_health = _public_health(Path(include_health)) if include_health is not None else None
    published_ai = _public_ai_summary(Path(include_ai_summary)) if include_ai_summary is not None else None
    if not dry_run:
        destination = _destination(repo, remote, remote_url)
    with TemporaryDirectory(prefix="mfcn-publish-", dir=scratch_parent()) as scratch:
        work = Path(scratch)
        _git(work, "初始化隔离仓库", "init", "--quiet", "--template=")
        (work / "index.html").write_bytes(page.content)
        (work / ".nojekyll").touch()
        files = ["index.html", ".nojekyll"]
        if published_health is not None:
            (work / "health-summary.json").write_bytes(published_health.encode("utf-8"))
            files.append("health-summary.json")
        if published_ai is not None:
            (work / "ai-summary.json").write_bytes(published_ai)
            files.append("ai-summary.json")
        git_options = (
            "-c", "core.autocrlf=false", "-c", f"core.attributesFile={os.devnull}",
            "-c", f"core.hooksPath={work / 'disabled-hooks'}",
            "-c", "pack.threads=1", "-c", "pack.windowMemory=16m", "-c", "gc.auto=0",
        )
        _git(work, "暂存静态产物", *git_options, "add", "--", *files)
        _git(work, "创建孤立提交", *git_options,
             "-c", "user.name=Market Fragility Pages", "-c", "user.email=market-fragility-pages@localhost",
             "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", message)
        commit = _git(work, "检查孤立提交", "rev-list", "--parents", "-1", "HEAD")
        if len(commit.split()) != 1:
            raise PublishError("发布产物必须恰好有一个根提交")
        if not dry_run:
            _git(work, "覆盖推送静态分支", *git_options,
                 "push", "--force", "--", destination, f"HEAD:{ref}", timeout=120)
        return Publication(commit, branch, tuple(files), not dry_run)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, default=Path("dist/index.html"))
    remote = parser.add_mutually_exclusive_group()
    remote.add_argument("--remote", default="origin", help="主仓库已配置的远端名称")
    remote.add_argument("--remote-url", help="显式指定推送地址")
    parser.add_argument("--branch", default="gh-pages")
    parser.add_argument("--include-health", type=Path, help="生成脱敏的 health-summary.json")
    parser.add_argument("--include-ai-summary", type=Path, help="发布已通过脱敏校验的 ai-summary.json")
    parser.add_argument("--message", default="Publish market fragility dashboard")
    parser.add_argument("--dry-run", action="store_true", help="仅构造并验证本地根提交")
    parser.add_argument("--min-live-or-cached", type=int, default=DEFAULT_MIN_HEALTHY)
    parser.add_argument("--require-live", action="store_true")
    args = parser.parse_args(argv)
    try:
        publication = publish_gh_pages(**vars(args))
    except (PublishError, GuardError, OSError) as exc:
        print(f"发布失败：{exc}", file=sys.stderr)
        return 1
    operation = "已发布" if publication.pushed else "干跑通过，本地构造"
    print(f"{operation}：{publication.branch} 根提交 {publication.commit}，文件 {', '.join(publication.files)}。")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
