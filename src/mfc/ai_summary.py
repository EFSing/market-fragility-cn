"""从看板数据生成并缓存低谷时段的中文摘要。"""
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone

import requests

from .models import utc_now
from .state_store import StateStore

BEIJING = timezone(timedelta(hours=8))
DISCLAIMER = "本摘要由模型根据看板快照整理，仅供数据研究参考，不构成投资建议。"
DEFAULT_MODEL = "deepseek-reasoner"
TRIGGER_LABELS = {
    "manual": "手动更新", "alert_upgrade": "告警升级加更", "morning_window": "早盘汇总",
    "evening_window": "晚间更新", "bootstrap": "首次生成", "fixture": "离线演练",
    "disabled": "总结已停用", "no_api_key": "未配置总结服务", "peak_hours": "等待低谷时段",
    "unchanged_snapshot": "数据未变", "outside_schedule": "等待汇总窗口", "request_failed": "总结暂不可用",
}
REPORT_FIELDS = ("tone", "verdict_tag", "headline", "key_changes", "upcoming_risks", "watch_checklist")
PUBLIC_FIELDS = ("schema_version", "status", "status_zh", "trigger", "trigger_zh", "model", "as_of",
                 "generated_at_beijing", "generated_at_utc", "off_peak", "stale_report",
                 *REPORT_FIELDS, "disclaimer_zh")
SEVERITY = {"normal": 0, "quiet": 0, "watch": 1, "partial": 1, "elevated": 2,
            "stress": 3, "confirmed": 3, "unavailable": -1, "context": -1}
CARD_FIELDS = ("id", "name_zh", "display_value", "state_zh", "percentile", "zscore", "observation_date")
PRIVATE_TEXT_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{8,}|bearer\s+\S+|authorization[\"']?\s*[:=])|reasoning_content",
    re.IGNORECASE,
)
SYSTEM_PROMPT = """严格依据输入的 JSON 快照作答，只引用快照中有依据的数据。用直白、通俗、克制的中文研报口吻，帮助非专业机构人士看懂当前市场资金面松紧，以及暗池机构承接是否积极。明确提示缓存、过期或缺样本造成的局限。只输出一个合法 JSON 对象，且恰好包含以下字段：
tone：只能是 green、yellow、orange、red 之一。
verdict_tag：4–8 字的短标签，例如“整体平稳”“局部偏紧”“警惕传导”或“压力显著”。
headline：40–80 字，一句话定性。
key_changes：2–3 条字符串，每条 45–100 字，串联关键变化和暗池承接。
upcoming_risks：50–120 字，结合流动性日历说明未来一至两周重点防什么。
watch_checklist：2–3 条字符串，明确容易理解、能够观察的拐点条件。"""
LOGGER = logging.getLogger(__name__)


def _bounded_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return min(maximum, max(minimum, value))


@dataclass(frozen=True, slots=True)
class SummarySettings:
    api_key: str = field(repr=False)
    model: str = DEFAULT_MODEL
    base_url: str = "https://api.deepseek.com"
    timeout: int = 90
    max_tokens: int = 4096
    enabled: bool = True

    @classmethod
    def from_env(cls, enabled: bool | None = None):
        return cls(
            api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
            model=os.getenv("DEEPSEEK_MODEL", "").strip() or DEFAULT_MODEL,
            base_url=os.getenv("DEEPSEEK_BASE_URL", "").strip() or "https://api.deepseek.com",
            timeout=_bounded_env("DEEPSEEK_TIMEOUT_SECONDS", 90, 10, 300),
            max_tokens=_bounded_env("DEEPSEEK_MAX_TOKENS", 4096, 512, 16384),
            enabled=os.getenv("MFCN_AI_SUMMARY_ENABLED", "1") != "0" if enabled is None else enabled,
        )


def _pick(row, *fields):
    return {key: row[key] for key in fields if key in row}


def build_summary_snapshot(view_model: dict) -> dict:
    modules = {module["id"]: module for module in view_model["modules"]}

    def data(id):
        return modules.get(id, {}).get("data", {})

    def cards(id):
        return modules.get(id, {}).get("cards", [])

    def first(id):
        return next(iter(cards(id)), {})

    def reading(card, *extra):
        return _pick(card, "value", "display_value", "state", "state_zh", "source_status", *extra)

    chain = data("fragility-chain")
    stages = []
    for stage in chain.get("stages", []):
        stage_result = _pick(stage, "index", "name_zh", "status", "on_count", "evaluable_count")
        stage_result["triggered_signals"] = [
            _pick(signal, "name_zh", "reason")
            for signal in (*stage.get("signals", []), *stage.get("hard_triggers", [])) if signal["state"] == "on"
        ]
        stages.append(stage_result)
    dix, sm_gex = (cards("dark-pool-dix") + [{}, {}])[:2]
    recovery = data("recovery")
    recent = data("recent-changes").get("recent", {})
    health = view_model.get("health", {})
    as_of = view_model["as_of"]
    end = (date.fromisoformat(as_of) + timedelta(days=14)).isoformat()
    return {
        "as_of": as_of,
        "fragility_chain": {**reading(first("fragility-chain")), "state_known": chain.get("state_known"),
                            "stages": stages},
        "fsi": reading(first("fsi"), "percentile"),
        "lpi": {**reading(first("lpi")), **_pick(data("lpi"), "band_zh", "common_as_of_week", "stale",
                                                 "factor_observation_dates")},
        "funding_pressure": {"active_count": data("funding-pressure").get("active_count"), "total_legs": 3,
                             "legs": [reading(card, "id", "name_zh", "leg_status", "leg_status_zh")
                                      for card in cards("funding-pressure")[1:]]},
        "dark_pool": {
            "DIX": {**reading(dix, "percentile"), **_pick(dix.get("details", {}), "ma_5", "regime_zh")},
            "SM_GEX": {**reading(sm_gex), **_pick(sm_gex.get("details", {}), "negative_regime")},
        },
        "dealer_gex": {card["id"]: {**reading(card), "cached": data("dealer-gex").get("cached", {}).get(
            card["id"].removesuffix("_GEX"))} for card in cards("dealer-gex")},
        "recovery": _pick(recovery, "confirmed", "evaluable", "votes"),
        "notable_indicators": [_pick(card, *CARD_FIELDS) for module in view_model["modules"]
                               for card in module["cards"] if card.get("state") in {"watch", "elevated", "stress"}],
        "recent_changes": {
            **_pick(recent, "comparison_date", "chain_snapshot_date", "chain_changes"),
            "transitions": [_pick(item, "id", "name_zh", "from_state", "to_state", "observation_date", "reason")
                            for item in recent.get("transitions", [])],
            "unusual_moves": [_pick(card, *CARD_FIELDS) for card in cards("recent-changes")[1:]],
        },
        "upcoming_calendar_14d": [
            _pick(event, "event_date", "name_zh", "status", "status_zh", "weight", "amount_usd")
            for event in data("liquidity-calendar").get("events", []) if as_of <= event["event_date"] <= end
        ],
        "health_summary": {
            "status_counts": _pick(health.get("summary", {}), "live", "cached", "stale", "unavailable"),
            "non_live_sources": [_pick(row, "id", "name_zh", "status", "observation_date", "issue_zh")
                                 for row in health.get("rows", []) if row["status"] != "live"][:10],
        },
    }


def _canonical_json(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def summary_snapshot_hash(snapshot: dict) -> str:
    return hashlib.sha256(_canonical_json(snapshot).encode("utf-8")).hexdigest()


def _beijing(dt: datetime) -> datetime:
    return dt.replace(tzinfo=BEIJING) if dt.utcoffset() is None else dt.astimezone(BEIJING)


def is_off_peak_beijing(dt_bj: datetime) -> bool:
    local = _beijing(dt_bj)
    clock = local.time()
    return local.weekday() >= 5 or not (time(9) <= clock < time(12) or time(14) <= clock < time(18))


def _schedule_slot(dt_bj: datetime) -> tuple[str, str | None]:
    weekday, clock, day = dt_bj.weekday(), dt_bj.time(), dt_bj.date()
    if 1 <= weekday <= 5 and time(7) <= clock < time(8, 55):
        return "morning_window", f"{day}:morning"
    if weekday < 5 and time(22) <= clock <= time(23, 55):
        return "evening_window", f"{day}:evening"
    return "outside_schedule", None


@dataclass(frozen=True, slots=True)
class RefreshDecision:
    refresh: bool
    trigger: str
    slot_key: str | None = None


def _generated_at(record: dict | None) -> datetime | None:
    try:
        timestamp = datetime.fromisoformat((record or {})["generated_at_utc"])
    except (KeyError, TypeError, ValueError):
        return None
    return timestamp if timestamp.utcoffset() is not None else None


def decide_refresh(*, enabled: bool, api_key_present: bool, dt_bj: datetime, snapshot_hash: str,
                   chain_severity: int, fsi_severity: int, prev: dict | None = None,
                   force: bool = False) -> RefreshDecision:
    if not enabled:
        return RefreshDecision(False, "disabled")
    if not api_key_present:
        return RefreshDecision(False, "no_api_key")
    local = _beijing(dt_bj)
    window, slot = _schedule_slot(local)
    previous_slot = prev.get("slot_key") if prev else None
    if force:
        return RefreshDecision(True, "manual", slot or previous_slot)
    if not is_off_peak_beijing(local):
        return RefreshDecision(False, "peak_hours")
    generated = _generated_at(prev)
    if generated and prev.get("snapshot_hash") == snapshot_hash:
        return RefreshDecision(False, "unchanged_snapshot")
    old_chain, old_fsi = (prev.get("chain_severity", 0), prev.get("fsi_severity", 0)) if generated else (0, 0)
    upgrade = (chain_severity >= 1 and chain_severity > max(0, old_chain)
               or fsi_severity >= 1 and fsi_severity > max(0, old_fsi))
    if upgrade and (generated is None or local - generated >= timedelta(minutes=30)):
        return RefreshDecision(True, "alert_upgrade", slot or previous_slot)
    if slot is not None and slot != previous_slot:
        return RefreshDecision(True, window, slot)
    if generated is None:
        return RefreshDecision(True, "bootstrap")
    return RefreshDecision(False, "outside_schedule")


def contains_private_text(text: str, api_key: str = "") -> bool:
    return bool(PRIVATE_TEXT_PATTERN.search(text)) or bool(api_key and api_key in text)


def _valid_report(report) -> bool:
    def text(value, minimum, maximum):
        return isinstance(value, str) and minimum <= len(value.strip()) <= maximum

    def texts(values, minimum, maximum):
        return isinstance(values, list) and 1 <= len(values) <= 5 and all(text(item, minimum, maximum) for item in values)

    return (isinstance(report, dict) and set(report) == set(REPORT_FIELDS)
            and isinstance(report["tone"], str) and report["tone"].strip() in ("green", "yellow", "orange", "red")
            and text(report["verdict_tag"], 2, 20) and text(report["headline"], 10, 240)
            and texts(report["key_changes"], 10, 300) and text(report["upcoming_risks"], 10, 360)
            and texts(report["watch_checklist"], 6, 240))


def parse_summary_content(content: str) -> dict:
    if not isinstance(content, str) or (start := content.find("{")) < 0:
        raise ValueError("响应缺少 JSON 对象")
    report, _ = json.JSONDecoder().raw_decode(content, start)
    if not _valid_report(report):
        raise ValueError("响应字段或长度无效")
    return {key: [item.strip() for item in value] if isinstance(value, list) else value.strip()
            for key, value in report.items()}


def _request_summary(snapshot: dict, settings: SummarySettings) -> dict:
    payload = {
        "model": settings.model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": _canonical_json(snapshot)}],
        "max_tokens": settings.max_tokens,
    }
    if "reasoner" not in settings.model.casefold():
        payload["temperature"] = 0.3
    response = requests.post(
        f"{settings.base_url.rstrip('/')}/chat/completions", json=payload,
        headers={"Authorization": f"Bearer {settings.api_key}"}, timeout=settings.timeout,
    )
    if response.status_code != 200:
        raise ValueError("总结服务返回非 200 状态")
    report = parse_summary_content(response.json()["choices"][0]["message"]["content"])
    if any(
        contains_private_text(value, settings.api_key)
        for field in REPORT_FIELDS for value in (report[field] if isinstance(report[field], list) else [report[field]])
    ):
        raise ValueError("响应包含私有字段")
    return report


def to_public_ai_summary(record: dict) -> dict:
    return {key: record.get(key) for key in PUBLIC_FIELDS}


def _metadata(as_of: str, model: str, local: datetime, trigger: str, *, ready: bool) -> dict:
    if ready:
        status, status_zh = "ready", "已生成"
    elif trigger == "no_api_key":
        status, status_zh = "unconfigured", "待配置密钥"
    else:
        status, status_zh = "unavailable", "暂无总结"
    return {
        "schema_version": 1, "status": status, "status_zh": status_zh, "model": model, "as_of": as_of,
        "trigger": trigger, "trigger_zh": TRIGGER_LABELS[trigger],
        "generated_at_beijing": local.isoformat(timespec="seconds") if ready else None,
        "generated_at_utc": local.astimezone(UTC).isoformat(timespec="seconds") if ready else None,
        "off_peak": is_off_peak_beijing(local), "stale_report": False, "disclaimer_zh": DISCLAIMER,
    }


def _valid_cache(record: dict, api_key: str) -> bool:
    if (record.get("schema_version") != 1 or record.get("status") != "ready" or _generated_at(record) is None
            or not isinstance(record.get("snapshot_hash"), str)
            or any(type(record.get(field)) is not int for field in ("chain_severity", "fsi_severity"))):
        return False
    public = to_public_ai_summary(record)
    if not _valid_report(_pick(public, *REPORT_FIELDS)):
        return False
    # 私有字段忽略，已知公开字段中也不接受嵌套对象、密钥或推理内容。
    for value in public.values():
        if isinstance(value, list):
            if any(not isinstance(item, str) or contains_private_text(item, api_key) for item in value):
                return False
        elif isinstance(value, str):
            if contains_private_text(value, api_key):
                return False
        elif value is not None and type(value) not in (bool, int):
            return False
    return True


def _fixture_summary(as_of: str, local: datetime) -> dict:
    return {
        **_metadata(as_of, f"{DEFAULT_MODEL}（演练样例）", local, "fixture", ready=True),
        "tone": "yellow", "verdict_tag": "局部偏紧",
        "headline": "这组演练数据反映资金面局部偏紧，暗池仍有一定承接，接下来要看隔夜融资压力是否持续并扩散到其他市场。",
        "key_changes": [
            "先看美元隔夜融资成本和准备金是否一起承压。若融资变贵持续多日、银行手头的资金同时减少，局部压力就更容易传导出去。",
            "暗池买入指数能补充判断机构承接力度。若指数和五日均线一起下行，说明买盘接力可能在减弱，要结合市场波动观察。",
        ],
        "upcoming_risks": "未来一至两周留意国债结算相对集中的日子。结算时现金可能流向财政部账户，隔夜资金若同步变贵，再关注信用利差是否被带动扩大。",
        "watch_checklist": ["隔夜融资相对准备金利率的价差是否接连走高。", "暗池买入指数跌近四成后，五日均线是否跟着走低。"],
    }


def build_ai_summary(view_model: dict, store: StateStore, *, fixture: bool = False, save_state: bool = True,
                     force: bool = False, enabled: bool | None = None, now: datetime | None = None) -> dict:
    local = _beijing(now or utc_now())
    as_of = view_model["as_of"]
    if fixture:
        return _fixture_summary(as_of, local)
    settings = SummarySettings.from_env(enabled)
    stored = store.read("ai-summary")
    prev = stored if _valid_cache(stored, settings.api_key) else None
    snapshot = build_summary_snapshot(view_model)
    digest = summary_snapshot_hash(snapshot)
    chain_severity, fsi_severity = (SEVERITY.get(snapshot[key].get("state"), -1) for key in ("fragility_chain", "fsi"))
    decision = decide_refresh(enabled=settings.enabled, api_key_present=bool(settings.api_key), dt_bj=local,
                              snapshot_hash=digest, chain_severity=chain_severity, fsi_severity=fsi_severity,
                              prev=prev, force=force)
    trigger = decision.trigger
    model = DEFAULT_MODEL if contains_private_text(settings.model, settings.api_key) else settings.model
    if decision.refresh:
        try:
            report = _request_summary(snapshot, settings)
        except (requests.RequestException, OSError, ValueError, KeyError, IndexError, TypeError, RecursionError):
            LOGGER.warning("DeepSeek 总结生成失败，继续检查本地缓存。")
            trigger = "request_failed"
        else:
            generated = _beijing(now or utc_now())
            record = {**_metadata(as_of, model, generated, trigger, ready=True), **report,
                      "off_peak": is_off_peak_beijing(local), "snapshot_hash": digest, "slot_key": decision.slot_key,
                      "chain_severity": chain_severity, "fsi_severity": fsi_severity}
            if save_state:
                try:
                    store.write("ai-summary", record)
                except OSError:
                    LOGGER.warning("DeepSeek 总结缓存无法写入。")
            return record
    if prev is not None:
        return {**prev, "status": "cached", "status_zh": "沿用缓存",
                "stale_report": local - _generated_at(prev) > timedelta(hours=36)}
    return {**_metadata(as_of, model, local, trigger, ready=False), "tone": None, "verdict_tag": None,
            "headline": None, "key_changes": [], "upcoming_risks": None, "watch_checklist": []}
