"""发布门禁及数据源退化检测，可独立于看板依赖运行。"""

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
import json
from math import isfinite
from pathlib import Path
import re
import sys


TITLE = "美股与美元流动性脆弱性看板"
MODULE_IDS = frozenset((
    "parallel-overview", "corporate-private-credit", "ai-capex-sensitivity",
    "fragility-chain", "fsi", "recent-changes", "key-takeaway", "lpi", "tail-returns",
    "funding-pressure", "reserves-gdp", "nyfed-repo", "funding-locus", "balance-sheet",
    "credit", "rates", "cftc-positioning", "spy-concentration", "ai-breadth",
    "market-tape", "dealer-gex", "dark-pool-dix", "recovery", "liquidity-calendar",
))
MIN_HTML_BYTES = 512
MAX_HTML_BYTES = 24 * 1024 * 1024
MAX_HEALTH_BYTES = 4 * 1024 * 1024
DEFAULT_MIN_HEALTHY = 10
HEALTH_STATES = ("live", "cached", "stale", "unavailable")
HEALTHY = {"live", "cached"}
DEGRADED = {"unavailable", "cached"}
BACKOFF_SECONDS = (300, 900, 1800)
BAD_TEXT = re.compile(r"(?<![A-Za-z0-9_])(?:NaN|undefined)(?![A-Za-z0-9_])")


class GuardError(ValueError):
    """产物或快照未通过校验。"""


@dataclass(frozen=True, slots=True)
class ValidatedPage:
    content: bytes
    healthy_sources: int
    size: int


@dataclass(frozen=True, slots=True)
class RetryDecision:
    degraded_sources: tuple[str, ...]
    delay_seconds: int

    @property
    def retry(self) -> bool:
        return self.delay_seconds > 0


class DashboardParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.section_ids = set()
        self.end_tags = set()
        self.model_scripts = 0
        self.model_text = []
        self.title = []
        self.bad_text = False
        self.in_head = False
        self.in_title = False
        self.in_style = False
        self.in_script = False
        self.in_model = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
        if tag == "title":
            self.in_title = True
        if tag == "style":
            self.in_style = True
        if tag == "script":
            self.in_script = True
            self.in_model = attrs.get("id") == "mfc-view-model"
            if self.in_model:
                self.model_scripts += 1
                if attrs.get("type") != "application/json" or attrs.get("src") is not None:
                    raise GuardError("mfc-view-model 必须是内嵌 JSON 脚本")
        # 导航章节可以用与模块同名的外层区块，计数只针对真实模块。
        is_module = tag == "section" and "zone" not in (attrs.get("class") or "").split()
        if is_module and (id_ := (attrs.get("data-module-id") or attrs.get("id"))) in MODULE_IDS:
            if id_ in self.section_ids:
                raise GuardError(f"HTML 重复渲染模块 {id_}")
            self.section_ids.add(id_)

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "title":
            self.in_title = False
        if tag == "style":
            self.in_style = False
        if tag == "script":
            self.in_script = self.in_model = False
        if tag in ("body", "html"):
            self.end_tags.add(tag)

    def handle_data(self, data):
        if self.in_model:
            self.model_text.append(data)
        elif self.in_title:
            self.title.append(data)
            self.bad_text |= bool(BAD_TEXT.search(data))
        elif not (self.in_head or self.in_style or self.in_script):
            self.bad_text |= bool(BAD_TEXT.search(data))


def _read_bounded(path: Path, limit: int) -> bytes:
    limit_label = f"{limit // 1024} KiB" if limit < 1024 * 1024 else f"{limit // (1024 * 1024)} MiB"
    try:
        if not path.is_file():
            raise GuardError(f"文件不存在或不是普通文件：{path.name}")
        if path.stat().st_size > limit:
            raise GuardError(f"{path.name} 超过 {limit_label} 上限")
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError as exc:
        raise GuardError(f"无法读取 {path.name}：{exc.strerror or type(exc).__name__}") from exc
    if len(data) > limit:
        raise GuardError(f"{path.name} 超过 {limit_label} 上限")
    return data


def _invalid_constant(_constant):
    raise GuardError("JSON 含非有限数值")


def _finite_float(value):
    number = float(value)
    return number if isfinite(number) else _invalid_constant(value)


def _decode_object(text, label):
    try:
        obj = json.loads(text, parse_constant=_invalid_constant, parse_float=_finite_float)
    except (json.JSONDecodeError, RecursionError, UnicodeDecodeError) as exc:
        raise GuardError(f"{label} 无法解析为有效 JSON") from exc
    if not isinstance(obj, dict):
        raise GuardError(f"{label} 须为 JSON 对象")
    return obj


def _healthy_ids(rows, as_of):
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        id_, status = row.get("id"), row.get("status")
        if not isinstance(id_, str) or not id_.strip() or not isinstance(status, str) or status not in HEALTHY:
            continue
        try:
            observation = date.fromisoformat(row["observation_date"])
            fetched = datetime.fromisoformat(row["fetched_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if observation <= as_of and fetched.utcoffset() is not None:
            ids.add(id_)
    return ids


def validate_html(path: Path | str, min_live_or_cached=DEFAULT_MIN_HEALTHY, *, require_live=False) -> ValidatedPage:
    if min_live_or_cached < 1:
        raise GuardError("有效源门槛至少为 1")
    content = _read_bounded(Path(path), MAX_HTML_BYTES)
    if len(content) < MIN_HTML_BYTES:
        raise GuardError("HTML 为空或体积过小")
    parser = DashboardParser()
    try:
        parser.feed(content.decode("utf-8-sig"))
        parser.close()
    except UnicodeDecodeError as exc:
        raise GuardError("HTML 不是有效的 UTF-8") from exc
    if TITLE not in "".join(parser.title):
        raise GuardError("缺少中文看板标题")
    if parser.bad_text:
        raise GuardError("页面正文含裸露 NaN 或 undefined")
    if parser.model_scripts != 1 or not parser.model_text or parser.end_tags != {"body", "html"}:
        raise GuardError("HTML 缺少完整且唯一的 mfc-view-model")
    model = _decode_object("".join(parser.model_text), "mfc-view-model")
    if model.get("title_zh") != TITLE:
        raise GuardError("视图模型缺少正确的中文标题")
    if require_live and model.get("mode") != "live":
        raise GuardError("生产发布只接受公开来源页面")
    modules = model.get("modules")
    ids = [row.get("id") for row in modules if isinstance(row, dict)] if isinstance(modules, list) else []
    if (not isinstance(modules, list) or len(modules) != len(MODULE_IDS)
            or len(ids) != len(MODULE_IDS) or any(not isinstance(id_, str) for id_ in ids)
            or set(ids) != MODULE_IDS or parser.section_ids != MODULE_IDS):
        raise GuardError(f"HTML 或视图模型未完整包含 {len(MODULE_IDS)} 个看板模块")
    health = model.get("health")
    rows = health.get("rows") if isinstance(health, dict) else None
    if not isinstance(rows, list):
        raise GuardError("视图模型缺少数据源健康明细")
    try:
        as_of = date.fromisoformat(model["as_of"])
    except (KeyError, TypeError, ValueError) as exc:
        raise GuardError("视图模型缺少有效的观测截止日") from exc
    count = len(_healthy_ids(rows, as_of))
    if count < min_live_or_cached:
        raise GuardError(f"有效在线或缓存源仅 {count} 项，至少需要 {min_live_or_cached} 项")
    return ValidatedPage(content, count, len(content))


def read_health(path: Path | str) -> dict:
    return _decode_object(_read_bounded(Path(path), MAX_HEALTH_BYTES), "健康快照")


def health_statuses(snapshot: dict) -> dict[str, str]:
    states = {}
    for id_, row in snapshot.items():
        status = row.get("status") if isinstance(row, dict) else row
        if isinstance(id_, str) and id_.strip() and status in HEALTH_STATES:
            states[id_] = status
    if snapshot and not states:
        raise GuardError("健康快照没有可识别的数据源状态")
    return states


def check_retry(before: dict, after: dict, attempt: int, max_attempts: int = 3, *, sources=None) -> RetryDecision:
    if attempt < 1 or not 0 <= max_attempts <= len(BACKOFF_SECONDS):
        raise GuardError("重试序号至少为 1，重试上限须在 0 至 3 之间")
    previous, current = health_statuses(before), health_statuses(after)
    selected = set(previous) if sources is None else set(sources)
    degraded = tuple(sorted(
        id_ for id_ in selected if previous.get(id_) == "live" and current.get(id_) in DEGRADED
    ))
    delay = BACKOFF_SECONDS[attempt - 1] if degraded and attempt <= max_attempts else 0
    return RetryDecision(degraded, delay)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate-html", help="检查 HTML 是否达到发布门槛")
    validate.add_argument("--html", type=Path, required=True)
    validate.add_argument("--min-live-or-cached", type=int, default=DEFAULT_MIN_HEALTHY)
    validate.add_argument("--require-live", action="store_true")
    retry = commands.add_parser("check-retry", help="比较构建前后的健康快照")
    retry.add_argument("--before", type=Path, required=True)
    retry.add_argument("--after", type=Path, required=True)
    retry.add_argument("--attempt", type=int, required=True, help="下一次重试的序号，从 1 开始")
    retry.add_argument("--max-attempts", type=int, default=3)
    retry.add_argument("--sources", help="逗号分隔的关键数据源 ID，省略时检查所有数据源")
    retry.add_argument("--format", choices=("json", "delay"), default="json")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-html":
            page = validate_html(args.html, args.min_live_or_cached, require_live=args.require_live)
            print(f"发布门禁通过，页面共 {page.size:,} 字节，有效数据源 {page.healthy_sources} 项。")
        else:
            sources = None if args.sources is None else [id_.strip() for id_ in args.sources.split(",") if id_.strip()]
            decision = check_retry(read_health(args.before), read_health(args.after),
                                   args.attempt, args.max_attempts, sources=sources)
            if args.format == "delay":
                print(decision.delay_seconds)
                if decision.degraded_sources:
                    print(f"发现新退化数据源：{', '.join(decision.degraded_sources)}", file=sys.stderr)
            else:
                print(json.dumps({"retry": decision.retry, "delay_seconds": decision.delay_seconds,
                                  "degraded_sources": decision.degraded_sources}, ensure_ascii=False))
    except GuardError as exc:
        print(f"校验失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
