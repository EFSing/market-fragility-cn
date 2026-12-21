"""从看板数据生成并缓存低谷时段的中文摘要。"""
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from math import isfinite

import requests

from .metrics.conditions import EFFECTIVE_YIELDS, FUNDING_RATES
from .metrics.lpi import LpiBand, lpi_band
from .metrics.parallel_stress import AI_ID, CREDIT_ID
from .models import utc_now
from .sources.fred_catalog import CATALOG
from .state_store import StateStore

BEIJING = timezone(timedelta(hours=8))
DISCLAIMER = "本总结基于公开市场脆弱性数据由 DeepSeek 推理模型整理，衡量系统容错缓冲而非涨跌预测，仅供数据研究参考，不构成任何投资或买卖建议。"
DEFAULT_MODEL = "deepseek-reasoner"
DEFAULT_MAX_TOKENS = 16384
DEFAULT_TIMEOUT = 180
SCHEMA_VERSION = 3
LEGACY_SCHEMA_VERSION = 2
SUPPORTED_SCHEMA_VERSIONS = (LEGACY_SCHEMA_VERSION, SCHEMA_VERSION)
TRIGGER_LABELS = {
    "manual": "手动更新",
    "alert_upgrade": "风险升级",
    "status_change": "状态变化",
    "metric_shift": "指标显著变动",
    "notable_change": "显著异常清单变化",
    "data_recovery": "数据源大幅恢复",
    "new_market_close": "新交易日收盘",
    "baseline_init": "基线初始化",
    "initial_report": "首次生成",
    "fixture": "离线演练",
    "no_material_change": "无实质变化",
    "cooldown_active": "冷却中",
    "daily_limit_reached": "今日已达上限",
    "peak_hours": "高峰时段跳过",
    "disabled": "总结已停用",
    "no_api_key": "未配置总结服务",
    "request_failed": "总结暂不可用",
    # 旧版缓存兼容显示
    "morning_window": "早盘汇总",
    "midday_window": "午间汇总",
    "evening_window": "晚间更新",
    "bootstrap": "首次生成",
    "unchanged_snapshot": "数据未变",
    "outside_schedule": "等待汇总窗口",
}
OFF_PEAK_COOLDOWN = timedelta(hours=3)
ALERT_UPGRADE_COOLDOWN = timedelta(minutes=30)
DAILY_AUTO_LIMIT = 4
HISTORY_RETENTION_HOURS = 48
HISTORY_MAX_ITEMS = 10
DATA_RECOVERY_DELTA = 5
UPGRADE_TRACKS = ("fsi", "fragility_chain", "corporate_private_credit", "ai_capex_sensitivity")
UPGRADE_STATES = frozenset({"elevated", "stress", "confirmed"})
# 指标阈值与源码单位严格对齐：
# - fsi / lpi: 0–100 分（百分位综合得分，|Δ| >= 5.0 分）；vix: 指数点；
# - hy_oas_bp (BAMLH0A0HYM2): 基点 bp（fred_catalog SPREAD ×100）；
# - sofr_iorb_bp (funding_detail.SOFR.value): 基点 bp（conditions.spread factor=100）；
# - t10y2y_bp (yield_curve_2y10y.spread_bp): 基点 bp（fred_catalog SPREAD ×100）；
# - dix_pct (dark_pool_and_equity.DIX.value): 百分数 %（如 43.8 表示 43.8%）。
METRIC_THRESHOLDS = {
    "fsi": 5.0,
    "lpi": 5.0,
    "vix": 1.5,
    "hy_oas_bp": 10.0,
    "sofr_iorb_bp": 5.0,
    "t10y2y_bp": 8.0,
    "dix_pct": 2.0,
}
LEGACY_REPORT_FIELDS = ("tone", "regime_label", "regime_tilt", "verdict_tag", "stance_zh", "headline",
                        "sections", "downgrade_conditions", "upgrade_conditions", "data_caveats")
V3_FIELDS = ("plain_takeaway", "three_lines_brief", "watchpoints")
REPORT_FIELDS = (*LEGACY_REPORT_FIELDS, *V3_FIELDS)
SECTION_IDS = ("funding", "equity_dark_pool", "credit_calendar")
BRIEF_IDS = ("funding", "credit", "ai_equity")
TONES = ("green", "yellow", "orange", "red")
LEGACY_REGIME_LABELS = ("平静", "中性", "转谨慎", "压力")
REGIME_LABELS = (*LEGACY_REGIME_LABELS, "正常", "观察")
REPORT_LIST_FIELDS = ("sections", "downgrade_conditions", "upgrade_conditions", "three_lines_brief", "watchpoints")
PREVIOUS_FIELDS = ("generated_at_beijing", "as_of", "regime_label", "regime_tilt", "headline",
                   "downgrade_conditions", "upgrade_conditions")
SNAPSHOT_FIELDS = ("snapshot_counts", "snapshot_at_beijing")
PUBLIC_FIELDS = ("schema_version", "status", "status_zh", "trigger", "trigger_zh", "model", "as_of",
                 "generated_at_beijing", "generated_at_utc", "off_peak", "stale_report",
                 *REPORT_FIELDS, "disclaimer_zh", *SNAPSHOT_FIELDS)
SEVERITY = {"normal": 0, "quiet": 0, "watch": 1, "partial": 1, "elevated": 2,
            "stress": 3, "confirmed": 3, "unavailable": -1, "context": -1}
CARD_FIELDS = ("id", "name_zh", "display_value", "state_zh", "percentile", "zscore", "observation_date")
CREDIT_RATE_TRACES = {
    "credit-effective-yields": EFFECTIVE_YIELDS,
    "credit-oas": {
        "BAMLC0A0CM": "投资级", "BAMLH0A0HYM2": "高收益", "BAMLC0A4CBBB": "BBB 级",
        "BAMLH0A2HYB": "B 级", "BAMLH0A3HYC": "CCC 级及以下",
    },
    "credit-spreads": {"HY_IG": "高收益减投资级", "TBILL_SOFR": "国库券减隔夜融资"},
    "financial-conditions": {"NFCI": "芝加哥金融条件", "ANFCI": "芝加哥调整后条件"},
    "rate-curve": {"DGS2": "两年期", "DGS10": "十年期", "DGS30": "三十年期"},
    "rate-spreads": {"T10Y2Y": "十年减两年", "THREEFYTP10": "十年期限溢价"},
    "real-inflation": {"DFII10": "十年实际利率"},
}
PRIVATE_TEXT_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{8,}|bearer\s+\S+|authorization[\"']?\s*[:=])"
    r"|reasoning_content|-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|(?<![\w/])(?:[A-Z]:[\\/]|/(?:home|users|root)/)\S",
    re.IGNORECASE,
)
SYSTEM_PROMPT = """你是服务于个人量化投资者的资深买方宏观与美股流动性策略师。你的任务是基于输入的 JSON 数据快照（current_snapshot，如有则结合 previous_report 对比边际变化），输出一份「首屏 10 秒说人话 + 折叠区留完整专业依据」的双层每日风险研报。

你必须严格遵守以下写作铁律：
一、双层分工（严禁混为一谈）
1. 首屏直觉层（plain_takeaway、three_lines_brief、stance_zh、watchpoints）是给用户早上拿手机 10 秒看懂用的，必须说透人话、直接给判断：
   - 严禁念指标流水账！禁止在 plain_takeaway 和 one_liner 里堆砌一串英文代码（如 SOFR/EFFR/OBFR/BGCR/TGCR/IORB/NYFED_REPO/HYG/IEI/BKLN/SM_GEX 等）或连续塞进 3 个以上小数点数字。
   - 请把专业读数直接翻译成人话因果：例如写成「银行间短期资金很宽裕、没有急性缺钱」「低评级企业发债成本偏高，信用端压力正在外溢」，而不是罗列一堆代码和 bp。
   - plain_takeaway（45–110 字）用资深交易员当面口述的口吻，一句话讲清三件事：今天整体什么温度、相比上期是变紧还是缓和、真正出问题的是哪条线（以及哪条线还稳着）。
   - three_lines_brief 固定按顺序输出 3 条主线（funding 美元资金面 / credit 企业与非银信用 / ai_equity AI 与股市传导）：每条的 one_liner（18–55 字）只写一句干净大白话结论；把最关键的 1 个参考读数（如 "SOFR-IORB -2bp"、"HY 380bp"、"AI 敏感链 3/4 触发"）单独放在 key_metric 字段里，绝不把多个数字挤进 one_liner。
   - stance_zh（12–65 字）直接给一句可执行的今日风控姿态（仓位、杠杆、对冲怎么摆）。
   - watchpoints（2–3 条）只提炼当前距离触发最近、最该盯紧的 2–3 个方向性观察点（升档红线 up / 转松信号 down / 关键补验 watch），用人话说清「现在离门槛还差多少」，不要照抄冗长规则公式。
2. 折叠数据拆解层（headline、sections、downgrade_conditions、upgrade_conditions、data_caveats）用于需要复核细节时展开查看：
   - 保持买方研报的严谨度：交代关键读数、相对上期变化、距离阈值差值、官方数据滞后口径与相互印证情况；但拒绝无层次堆砌，每节先给 1 句核心判断再列最关键证据。
   - sections 固定按顺序输出 3 节：funding（资金面）、equity_dark_pool（股市传导与 AI）、credit_calendar（信用与日历），每节 120–260 字，精炼克制、不凑字数。

二、事实与模型边界铁律（不可违背）
1. 所有判断、读数、日期与前期对比必须 100% 严格来自输入 JSON，严禁编造任何未出现的数字、事件或新闻。
2. 严守三线独立架构：绝不能把「企业与非银信用压力」或「AI 基建融资敏感代理」的触发数计入或等同于原「五阶段美元系统流动性传导链」的阶段数。
3. 明确区分代理信号与官方确认：AI 基建敏感代理属于市场相对价格信号，不能据此断言违约或实际融资缺口；官方信用利差/利率若滞后于收盘基准日，必须如实标明待补验。
4. 正确定位收益率曲线慢变量背景：输入快照中的 yield_curve_2y10y（2Y-10Y 期限利差）仅属宏观周期背景提醒，不计入 FSI、LPI 或五阶段传导链计数；仅当处于倒挂中、贴近倒挂或刚解倒挂观察期时，可在白话结论（plain_takeaway）或核心观察点（watchpoints）中顺带点出曲线背景与解倒挂滞后风险，正常正斜率期间保持克制、不喧宾夺主。
5. 所有美元金额必须严格使用地道中文金融单位（万亿美元、亿美元、万美元、美元，例如「2.94 万亿美元」「669 亿美元」「10.02 亿美元」「4,320 万美元」），严禁出现「十亿美元」「百万美元」「$B」「$M」等英文直译或中英夹杂写法。
6. 严禁输出任何敏感凭据、私有路径、免责声明套话或非简体中文大段文字。

三、输出格式
仅输出一个合法的纯 JSON 对象（不要使用 Markdown 代码块，不要附加任何前缀或后缀解释），必须且只能包含以下键：
{
  "tone": "green | yellow | orange | red",
  "regime_label": "正常 | 观察 | 转谨慎 | 压力",
  "regime_tilt": "6–36字，说明当前档位及向哪一侧倾斜",
  "verdict_tag": "2–12字短标签，概括今日主矛盾，如 非银信用扩散",
  "plain_takeaway": "45–110字，首屏一句话白话总判断，严禁堆砌代码和密集小数",
  "three_lines_brief": [
    {
      "id": "funding",
      "label": "美元资金面",
      "tone": "green | yellow | orange | red",
      "status_short": "2–6字状态，如 平稳宽裕",
      "one_liner": "18–55字纯白话结论",
      "key_metric": "4–26字，最多1个核心锚点读数"
    },
    {
      "id": "credit",
      "label": "企业与非银信用",
      "tone": "green | yellow | orange | red",
      "status_short": "2–6字状态，如 扩散预警",
      "one_liner": "18–55字纯白话结论",
      "key_metric": "4–26字，最多1个核心锚点读数"
    },
    {
      "id": "ai_equity",
      "label": "AI 与股市传导",
      "tone": "green | yellow | orange | red",
      "status_short": "2–6字状态，如 承压偏弱",
      "one_liner": "18–55字纯白话结论",
      "key_metric": "4–26字，最多1个核心锚点读数"
    }
  ],
  "stance_zh": "12–65字，今日仓位/杠杆/对冲可执行姿态",
  "watchpoints": [
    {
      "direction": "up | down | watch",
      "label": "2–8字标签，如 升档红线 / 转松信号 / 关键补验",
      "text": "14–70字，白话讲清临近触发点与当前距离"
    }
  ],
  "headline": "40–180字，折叠区精炼专业摘要",
  "sections": [
    {"id": "funding", "title": "4–28字标题", "body": "120–260字核心资金面拆解"},
    {"id": "equity_dark_pool", "title": "4–28字标题", "body": "120–260字股市传导与 AI 拆解"},
    {"id": "credit_calendar", "title": "4–28字标题", "body": "120–260字信用利差与日历拆解"}
  ],
  "downgrade_conditions": ["2–4条，每条8–140字"],
  "upgrade_conditions": ["2–4条，每条8–140字"],
  "data_caveats": "10–180字，清晰交代基准日与滞后待补验口径"
}"""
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
    timeout: int = DEFAULT_TIMEOUT
    max_tokens: int = DEFAULT_MAX_TOKENS
    enabled: bool = True

    @classmethod
    def from_env(cls, enabled: bool | None = None):
        return cls(
            api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
            model=os.getenv("DEEPSEEK_MODEL", "").strip() or DEFAULT_MODEL,
            base_url=os.getenv("DEEPSEEK_BASE_URL", "").strip() or "https://api.deepseek.com",
            timeout=_bounded_env("DEEPSEEK_TIMEOUT_SECONDS", DEFAULT_TIMEOUT, 15, 300),
            max_tokens=_bounded_env("DEEPSEEK_MAX_TOKENS", DEFAULT_MAX_TOKENS, 1024, 32768),
            enabled=os.getenv("MFCN_AI_SUMMARY_ENABLED", "1") != "0" if enabled is None else enabled,
        )


def _pick(row, *fields):
    return {key: row[key] for key in fields if key in row}


def _number(value) -> bool:
    return type(value) in (int, float) and isfinite(value)


def _chart_points(charts, chart_id, trace_name=None):
    traces = charts.get(chart_id, {}).get("data", ())
    trace = next((row for row in traces if trace_name is None or row.get("name") == trace_name), {})
    return {x: y for x, y in zip(trace.get("x", ()), trace.get("y", ()))
            if isinstance(x, str) and _number(y)}


def _recent_points(points, count):
    return [[day, round(points[day], 4)] for day in sorted(points)[-count:]]


_LEGACY_USD_UNITS = frozenset({"十亿美元", "百万美元", "美元／1% 价格变动"})


def _reading(card, *extra):
    row = _pick(card, "value", "display_value", "state", "state_zh", "source_status", *extra)
    if row.get("unit") in _LEGACY_USD_UNITS:
        row["unit"] = "美元（已换算中文单位）"
    return row


def _funding_detail(charts, by_id, funding, as_of):
    spreads = _chart_points(charts, "funding-price-chart", "隔夜融资利差")
    latest_days = sorted(spreads)
    peak = None
    if latest_days:
        # 并列峰值取最近一次，使回落间隔从最后一次触峰开始计算。
        peak_day = max(latest_days[-20:], key=lambda day: (spreads[day], day))
        peak = {"date": peak_day, "bp": round(spreads[peak_day], 4),
                "sessions_since_peak": len(latest_days) - 1 - latest_days.index(peak_day)}
    positive_days = 0
    for day in reversed(latest_days):
        if spreads[day] <= 0:
            break
        positive_days += 1
    noise = funding.get("calendar_noise", {})
    calendar_spreads = _chart_points(charts, "funding-price-chart", "日历扰动（空心点）")
    result = {
        "recent_10d": _recent_points(spreads, 10),
        "consecutive_positive_days": positive_days if latest_days else None,
        "recent_20d_peak": peak,
        "recent_calendar_noise": [[day, bp, noise.get(day, [])] for day, bp in _recent_points(calendar_spreads, 5)],
    }
    for id in FUNDING_RATES:
        card = by_id.get(id, {})
        points = _chart_points(charts, "locus-spreads", CATALOG[id].name_zh)
        result[id] = {**_reading(card, "observation_date", "unit"),
                      **_pick(card.get("details", {}), "median_5_bp", "change_20_bp"),
                      "recent_5d": _recent_points(points, 5)}
    tail = _chart_points(charts, "repo-tail-history")
    result["repo_tail"] = {**_reading(by_id.get("repo_tail", {}), "observation_date", "unit"),
                           "recent_5d": _recent_points(tail, 5)}
    for id, card_id in (("WRESBAL", "reserves_pressure"), ("WTREGEN", "tga_pressure")):
        card = by_id.get(card_id, {})
        result[id] = {**_reading(card, "observation_date", "unit", "mixed_cadence"),
                      **_pick(card.get("details", {}), "change_1w_bn", "change_4w_bn")}
    reserves = result["WRESBAL"].get("value")
    result["WRESBAL"]["distance_to_2_90t_bn"] = round((reserves - 2.90) * 1_000, 4) if _number(reserves) else None

    acceptance = _chart_points(charts, "repo-acceptance")
    fallback = _chart_points(charts, "backstop-history", "常备回购")
    # RPONTSYD 卡片优先采用纽约联储同日读数，FRED 补上缺少的日期。
    srf = {**fallback, **acceptance}
    week_start = (date.fromisoformat(as_of) - timedelta(days=6)).isoformat()
    for id, points in (("NYFED_REPO", acceptance), ("RPONTSYD", srf)):
        card = by_id.get(id, {})
        week = [value for day, value in points.items() if week_start <= day <= as_of]
        result[id] = {**_reading(card, "observation_date", "unit"),
                      "seven_day_bn": card.get("details", {}).get("seven_day_bn"),
                      "nonzero_days": card.get("details", {}).get("nonzero_days", sum(value > 0 for value in week)),
                      "recent_7d": _recent_points(points, 7),
                      "recent_7d_unit": "亿美元"}
    return result


def _lpi_regime_clock(charts, lpi):
    points = _chart_points(charts, "lpi-history")
    latest_day = max(points, default=None)
    prior = None
    if latest_day is not None and len(points) >= 14:
        target = date.fromisoformat(latest_day) - timedelta(weeks=13)
        prior = points.get(target.isoformat())
        if prior is None:
            first = (target - timedelta(weeks=2)).isoformat()
            last = (target + timedelta(weeks=2)).isoformat()
            candidates = (day for day in sorted(points) if first <= day <= last)
            closest = min(candidates, key=lambda day: abs(date.fromisoformat(day) - target), default=None)
            if closest is not None:
                prior = points[closest]
    value = lpi.get("value")
    delta = points[latest_day] - prior if prior is not None else None
    quadrant = None
    if _number(value) and delta is not None:
        quadrant = {
            (True, True): "危险区（压力高且仍在累积）",
            (True, False): "减压（压力偏高但边际缓解）",
            (False, True): "拐点观察（最早预警，宜提前审视杠杆）",
            (False, False): "缓冲厚（流动性容错垫子充足）",
        }[value >= 60, delta > 0]
    band = lpi_band(value) if _number(value) else None
    return {**lpi, "band_zh": "宽裕" if band == LpiBand.LOW else band.label_zh if band else "不可用",
            "delta_13w": round(delta, 6) if delta is not None else None, "quadrant_zh": quadrant}


def _credit_and_rates(charts, by_id):
    result = {}
    for chart, names in CREDIT_RATE_TRACES.items():
        for id, name in names.items():
            if id in by_id:
                result[id] = {**_reading(by_id[id], "percentile", "observation_date", "unit",
                                         "lagging_market_close", "lag_calendar_days"),
                              "recent_5d": _recent_points(_chart_points(charts, chart, name), 5)}
    return result


def _dark_pool_and_equity(charts, by_id, cftc, dealer_gex, recovery):
    dix = by_id.get("DIX", {})
    dix_value = dix.get("value")
    dix_points = _chart_points(charts, "dark-pool-dix-chart", "DIX 暗池指数")
    spx = _chart_points(charts, "dark-pool-dix-chart", "标普 500（SPX）")
    basis = by_id.get("basis_trade", {})
    vix_curve = _chart_points(charts, "vix-curve")
    vix9d, vix, vix3m = (vix_curve.get(label) for label in ("九天（VIX9D）", "三十天（VIX）", "三个月（VIX3M）"))
    extremes = []
    for card in cftc:
        percentile, zscore = card.get("percentile"), card.get("zscore")
        if card.get("id") != "basis_trade" and (
            _number(percentile) and (percentile >= 90 or percentile <= 10)
            or _number(zscore) and abs(zscore) >= 2.0
        ):
            extremes.append(_pick(card, "id", "name_zh", "percentile", "zscore", "observation_date", "source_status"))
    return {
        "DIX": {**_reading(dix, "percentile", "observation_date"),
                **_pick(dix.get("details", {}), "ma_5", "ma_20", "change_5d_pp", "regime_zh"),
                "gap_to_45_pp": round(dix_value - 45.0, 2) if _number(dix_value) else None,
                "recent_10d": [[day, value, round(spx[day], 4) if day in spx else None]
                               for day, value in _recent_points(dix_points, 10)]},
        "SM_GEX": {**_reading(by_id.get("SM_GEX", {}), "observation_date", "unit"),
                   "cached": by_id.get("SM_GEX", {}).get("source_status") == "cached"},
        **dealer_gex,
        "basis_trade": {**_reading(basis, "percentile", "observation_date"),
                        "crowded_over_80": _number(basis.get("value")) and basis["value"] >= 80},
        "extreme_cftc": extremes,
        "vix_term_structure": {
            "VIX9D": vix9d, "VIX": vix, "VIX3M": vix3m,
            "inverted": vix > vix3m if vix is not None and vix3m is not None else None,
            "observation_date": by_id.get("vix_inversion", {}).get("observation_date"),
        },
        "recovery": recovery,
    }


def build_summary_snapshot(view_model: dict) -> dict:
    modules = {module["id"]: module for module in view_model["modules"]}

    def data(id):
        return modules.get(id, {}).get("data", {})

    def cards(id):
        return modules.get(id, {}).get("cards", [])

    def first(id):
        return next(iter(cards(id)), {})

    def stress_track(id):
        fields = ("observation_date", "lagging_market_close", "lag_calendar_days", "reason")
        return {
            **_reading(first(id), *fields),
            **_pick(data(id), "active_count", "evaluable_count", "total_count", "triggered", "missing"),
            "signals": {c["id"]: _reading(c, *fields, "name_zh", "percentile", "details") for c in cards(id)[1:]},
        }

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
    recovery = _pick(data("recovery"), "confirmed", "evaluable", "votes")
    recent = data("recent-changes").get("recent", {})
    health = view_model.get("health", {})
    as_of = view_model["as_of"]
    end = (date.fromisoformat(as_of) + timedelta(days=14)).isoformat()
    charts = view_model.get("charts", {})
    by_id = {card["id"]: card for id in (
        "funding-pressure", "funding-locus", "nyfed-repo", "credit", "rates",
        "dark-pool-dix", "cftc-positioning", "recovery",
    ) for card in cards(id)}
    lpi = {**_reading(first("lpi")), **_pick(data("lpi"), "band_zh", "common_as_of_week", "stale",
                                             "factor_observation_dates")}
    dealer_gex = {
        card["id"]: {**_reading(card, "observation_date", "unit"),
                     "cached": data("dealer-gex").get("cached", {}).get(card["id"].removesuffix("_GEX"))}
        for card in cards("dealer-gex")
    }
    return {
        "as_of": as_of,
        "market_close_date": view_model.get("market_close_date"),
        "corporate_private_credit": stress_track(CREDIT_ID),
        "ai_capex_sensitivity": stress_track(AI_ID),
        "fragility_chain": {**_reading(first("fragility-chain")), "state_known": chain.get("state_known"),
                            "stages": stages},
        "fsi": _reading(first("fsi"), "percentile"),
        "lpi": lpi,
        "lpi_regime_clock": _lpi_regime_clock(charts, lpi),
        "funding_pressure": {"active_count": data("funding-pressure").get("active_count"), "total_legs": 3,
                             "legs": [_reading(card, "id", "name_zh", "leg_status", "leg_status_zh")
                                      for card in cards("funding-pressure")[1:]]},
        "funding_detail": _funding_detail(charts, by_id, data("funding-pressure"), as_of),
        "credit_and_rates_always": _credit_and_rates(charts, by_id),
        "yield_curve_2y10y": {
            **_pick(view_model.get("yield_curve_alert", {}), "status", "status_label_zh", "spread_bp", "as_of",
                    "consecutive_inverted_days", "days_since_uninversion", "last_inversion_duration_days",
                    "t10y3m_bp", "t10y3m_inverted"),
            "counts_toward_scores": False,
        },
        "dark_pool": {
            "DIX": {**_reading(dix, "percentile"), **_pick(dix.get("details", {}), "ma_5", "regime_zh")},
            "SM_GEX": {**_reading(sm_gex), **_pick(sm_gex.get("details", {}), "negative_regime")},
        },
        "dealer_gex": dealer_gex,
        "recovery": recovery,
        "dark_pool_and_equity": _dark_pool_and_equity(charts, by_id, cards("cftc-positioning"), dealer_gex, recovery),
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


def _iso_date(value) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _metric_value(value) -> float | None:
    return float(value) if _number(value) else None


def _funding_pressure_state(snapshot: dict) -> str | None:
    fp = snapshot.get("funding_pressure")
    if not isinstance(fp, dict):
        return None
    count = fp.get("active_count")
    if type(count) is int and 0 <= count <= 3:
        return ("normal", "watch", "elevated", "stress")[count]
    return None


def _extract_stages(snapshot: dict) -> dict[str, str]:
    fc = snapshot.get("fragility_chain")
    if not isinstance(fc, dict):
        return {}
    stages = {}
    for stage in fc.get("stages") or ():
        if isinstance(stage, dict) and stage.get("index") is not None and isinstance(stage.get("status"), str):
            stages[str(stage["index"])] = stage["status"]
    return dict(sorted(stages.items()))


def extract_trigger_baseline(snapshot: dict) -> dict:
    """提取用于实质变化判定的精简基准，剔除时钟与日历噪音。"""
    fsi = snapshot.get("fsi") if isinstance(snapshot.get("fsi"), dict) else {}
    chain = snapshot.get("fragility_chain") if isinstance(snapshot.get("fragility_chain"), dict) else {}
    credit = snapshot.get("corporate_private_credit") if isinstance(snapshot.get("corporate_private_credit"), dict) else {}
    ai = snapshot.get("ai_capex_sensitivity") if isinstance(snapshot.get("ai_capex_sensitivity"), dict) else {}
    lpi = snapshot.get("lpi") if isinstance(snapshot.get("lpi"), dict) else {}
    lpi_clock = snapshot.get("lpi_regime_clock") if isinstance(snapshot.get("lpi_regime_clock"), dict) else {}
    yc = snapshot.get("yield_curve_2y10y") if isinstance(snapshot.get("yield_curve_2y10y"), dict) else {}
    funding_detail = snapshot.get("funding_detail") if isinstance(snapshot.get("funding_detail"), dict) else {}
    credit_rates = snapshot.get("credit_and_rates_always") if isinstance(snapshot.get("credit_and_rates_always"), dict) else {}
    equity = snapshot.get("dark_pool_and_equity") if isinstance(snapshot.get("dark_pool_and_equity"), dict) else {}
    dark_pool = snapshot.get("dark_pool") if isinstance(snapshot.get("dark_pool"), dict) else {}

    sofr_raw = (funding_detail.get("SOFR") or {}).get("value") if isinstance(funding_detail.get("SOFR"), dict) else None
    if not _number(sofr_raw):
        recent = funding_detail.get("recent_10d") or ()
        if recent and isinstance(recent[-1], (list, tuple)) and len(recent[-1]) >= 2:
            sofr_raw = recent[-1][1]

    dix_raw = (equity.get("DIX") or {}).get("value") if isinstance(equity.get("DIX"), dict) else None
    if not _number(dix_raw) and isinstance(dark_pool.get("DIX"), dict):
        dix_raw = dark_pool["DIX"].get("value")

    t10y2y_raw = yc.get("spread_bp")
    if not _number(t10y2y_raw) and isinstance(credit_rates.get("T10Y2Y"), dict):
        t10y2y_raw = credit_rates["T10Y2Y"].get("value")

    hy_oas_raw = (credit_rates.get("BAMLH0A0HYM2") or {}).get("value") if isinstance(credit_rates.get("BAMLH0A0HYM2"), dict) else None
    vix_raw = (equity.get("vix_term_structure") or {}).get("VIX") if isinstance(equity.get("vix_term_structure"), dict) else None

    statuses = {
        "fsi": fsi.get("state"),
        "fragility_chain": chain.get("state"),
        "fragility_chain_stages": _extract_stages(snapshot),
        "corporate_private_credit": credit.get("state"),
        "ai_capex_sensitivity": ai.get("state"),
        "lpi_regime": lpi_clock.get("quadrant_zh"),
        "funding_pressure": _funding_pressure_state(snapshot),
        "yield_curve_2y10y": yc.get("status"),
    }
    metrics = {
        "fsi": _metric_value(fsi.get("value")),
        "lpi": _metric_value(lpi.get("value")),
        "vix": _metric_value(vix_raw),
        "hy_oas_bp": _metric_value(hy_oas_raw),
        "sofr_iorb_bp": _metric_value(sofr_raw),
        "t10y2y_bp": _metric_value(t10y2y_raw),
        "dix_pct": _metric_value(dix_raw),
    }
    notable = sorted({
        str(item["id"])
        for item in (snapshot.get("notable_indicators") or ())
        if isinstance(item, dict) and item.get("id")
    })
    health_summary = snapshot.get("health_summary") if isinstance(snapshot.get("health_summary"), dict) else {}
    counts = health_summary.get("status_counts")
    degraded = None
    if isinstance(counts, dict) and any(k in counts for k in ("cached", "stale", "unavailable")):
        degraded = sum(int(counts.get(k)) for k in ("cached", "stale", "unavailable")
                       if _number(counts.get(k)))
    return {
        "market_close_date": snapshot.get("market_close_date"),
        "statuses": statuses,
        "metrics": metrics,
        "notable_indicators": notable,
        "degraded_count": degraded,
    }


def _generation_history(record: dict | None) -> list[datetime]:
    raw = (record or {}).get("generation_history_bj")
    if not isinstance(raw, list):
        return []
    items = []
    for entry in raw:
        if not isinstance(entry, str):
            continue
        try:
            ts = datetime.fromisoformat(entry)
        except ValueError:
            continue
        if ts.utcoffset() is not None:
            items.append(ts.astimezone(BEIJING))
    return sorted(items)


def _update_generation_history(prev: dict | None, generated_bj: datetime) -> list[str]:
    cutoff = generated_bj - timedelta(hours=HISTORY_RETENTION_HOURS)
    combined = sorted(ts for ts in (*_generation_history(prev), _beijing(generated_bj)) if ts >= cutoff)
    return [ts.isoformat(timespec="seconds") for ts in combined[-HISTORY_MAX_ITEMS:]]


def _daily_generation_count(record: dict | None, history: list[datetime], local: datetime,
                            last_generated: datetime | None) -> int:
    today = local.date()
    if isinstance((record or {}).get("generation_history_bj"), list):
        return sum(ts.date() == today for ts in history)
    return 1 if last_generated is not None and last_generated.date() == today else 0


def _classify_material_change(current: dict, previous: dict) -> str | None:
    cur_statuses = current.get("statuses") if isinstance(current.get("statuses"), dict) else {}
    prev_statuses = previous.get("statuses") if isinstance(previous.get("statuses"), dict) else {}
    for key in UPGRADE_TRACKS:
        cur_state = cur_statuses.get(key)
        prev_state = prev_statuses.get(key)
        cur_sev = SEVERITY.get(cur_state, -1)
        prev_sev = SEVERITY.get(prev_state, -1)
        if cur_state in UPGRADE_STATES and cur_sev > max(0, prev_sev):
            return "alert_upgrade"
    for key in ("fsi", "fragility_chain", "fragility_chain_stages", "corporate_private_credit",
                "ai_capex_sensitivity", "lpi_regime", "funding_pressure", "yield_curve_2y10y"):
        if cur_statuses.get(key) != prev_statuses.get(key):
            return "status_change"
    cur_metrics = current.get("metrics") if isinstance(current.get("metrics"), dict) else {}
    prev_metrics = previous.get("metrics") if isinstance(previous.get("metrics"), dict) else {}
    for key, threshold in METRIC_THRESHOLDS.items():
        cur_val, prev_val = cur_metrics.get(key), prev_metrics.get(key)
        if _number(cur_val) and _number(prev_val) and abs(cur_val - prev_val) >= threshold - 1e-9:
            return "metric_shift"
    cur_notable = sorted(set(current.get("notable_indicators") or ()))
    prev_notable = sorted(set(previous.get("notable_indicators") or ()))
    if cur_notable != prev_notable:
        return "notable_change"
    cur_degraded = current.get("degraded_count")
    prev_degraded = previous.get("degraded_count")
    if (_number(cur_degraded) and _number(prev_degraded)
            and prev_degraded - cur_degraded >= DATA_RECOVERY_DELTA):
        return "data_recovery"
    cur_close = _iso_date(current.get("market_close_date"))
    prev_close = _iso_date(previous.get("market_close_date"))
    if cur_close is not None and prev_close is not None and cur_close > prev_close:
        return "new_market_close"
    return None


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
                   chain_severity: int = 0, fsi_severity: int = 0, prev: dict | None = None,
                   force: bool = False, baseline: dict | None = None) -> RefreshDecision:
    if not enabled:
        return RefreshDecision(False, "disabled")
    if not api_key_present:
        return RefreshDecision(False, "no_api_key")
    local = _beijing(dt_bj)
    previous_slot = prev.get("slot_key") if prev else None
    if force:
        return RefreshDecision(True, "manual", previous_slot)
    if not is_off_peak_beijing(local):
        return RefreshDecision(False, "peak_hours")
    generated = _generated_at(prev)
    history = _generation_history(prev)
    last_generated = max((generated.astimezone(BEIJING) if generated else None,
                          history[-1] if history else None),
                         key=lambda ts: ts or datetime.min.replace(tzinfo=BEIJING))
    daily_count = _daily_generation_count(prev, history, local, last_generated)
    if daily_count >= DAILY_AUTO_LIMIT:
        return RefreshDecision(False, "daily_limit_reached")
    if last_generated is None:
        return RefreshDecision(True, "initial_report")
    current_baseline = baseline if isinstance(baseline, dict) else {}
    prev_baseline = prev.get("trigger_baseline") if isinstance(prev, dict) else None
    if not isinstance(prev_baseline, dict):
        cur_close = _iso_date(current_baseline.get("market_close_date"))
        legacy_as_of = _iso_date(prev.get("as_of") if isinstance(prev, dict) else None)
        legacy_changed = (
            prev.get("snapshot_hash") != snapshot_hash
            or (cur_close is not None and legacy_as_of is not None and cur_close > legacy_as_of)
        )
        if not legacy_changed:
            return RefreshDecision(False, "no_material_change")
        if local - last_generated < OFF_PEAK_COOLDOWN:
            return RefreshDecision(False, "cooldown_active")
        return RefreshDecision(True, "baseline_init")
    reason = _classify_material_change(current_baseline, prev_baseline)
    if reason is None:
        return RefreshDecision(False, "no_material_change")
    cooldown = ALERT_UPGRADE_COOLDOWN if reason == "alert_upgrade" else OFF_PEAK_COOLDOWN
    if local - last_generated < cooldown:
        return RefreshDecision(False, "cooldown_active")
    return RefreshDecision(True, reason)


def contains_private_text(value, api_key: str = "") -> bool:
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if PRIVATE_TEXT_PATTERN.search(item) or api_key and api_key in item:
                return True
        elif isinstance(item, dict):
            if any(isinstance(key, str) and key.casefold() in {"authorization", "api_key"} for key in item):
                return True
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
    return False


def _text_length(value, minimum, maximum) -> bool:
    return isinstance(value, str) and minimum <= len(value.strip()) <= maximum


def _valid_v3_fields(report) -> bool:
    brief = report["three_lines_brief"]
    points = report["watchpoints"]
    return (
        _text_length(report["plain_takeaway"], 20, 220)
        and isinstance(brief, list) and len(brief) == len(BRIEF_IDS)
        and all(
            isinstance(item, dict) and set(item) == {"id", "label", "tone", "status_short", "one_liner", "key_metric"}
            and isinstance(item["id"], str) and item["id"].strip() == id
            and isinstance(item["tone"], str) and item["tone"].strip() in TONES
            and _text_length(item["label"], 2, 16) and _text_length(item["status_short"], 2, 12)
            and _text_length(item["one_liner"], 10, 120) and _text_length(item["key_metric"], 2, 48)
            for id, item in zip(BRIEF_IDS, brief)
        )
        and isinstance(points, list) and 1 <= len(points) <= 4
        and all(
            isinstance(item, dict) and set(item) == {"direction", "label", "text"}
            and isinstance(item["direction"], str) and item["direction"].strip() in ("up", "down", "watch")
            and _text_length(item["label"], 2, 16) and _text_length(item["text"], 8, 160)
            for item in points
        )
    )


def _valid_report(report, schema_version=SCHEMA_VERSION) -> bool:
    def texts(values, minimum, maximum):
        return (isinstance(values, list) and 1 <= len(values) <= 5
                and all(_text_length(item, minimum, maximum) for item in values))

    legacy = schema_version == LEGACY_SCHEMA_VERSION
    fields = LEGACY_REPORT_FIELDS if legacy else REPORT_FIELDS
    regime_labels = LEGACY_REGIME_LABELS if legacy else REGIME_LABELS
    if not isinstance(report, dict) or set(report) != set(fields):
        return False
    sections = report["sections"]
    return (isinstance(report["tone"], str) and report["tone"].strip() in TONES
            and isinstance(report["regime_label"], str) and report["regime_label"].strip() in regime_labels
            and _text_length(report["regime_tilt"], 2, 64) and _text_length(report["verdict_tag"], 2, 20)
            and _text_length(report["stance_zh"], 6, 180) and _text_length(report["headline"], 15, 360)
            and _text_length(report["data_caveats"], 4, 400)
            and texts(report["downgrade_conditions"], 6, 240) and texts(report["upgrade_conditions"], 6, 240)
            and isinstance(sections, list) and len(sections) == len(SECTION_IDS)
            and all(isinstance(item, dict) and set(item) == {"id", "title", "body"}
                    and isinstance(item["id"], str) and item["id"].strip() == id
                    and _text_length(item["title"], 2, 48) and _text_length(item["body"], 30, 900)
                    for id, item in zip(SECTION_IDS, sections))
            and (legacy or _valid_v3_fields(report)))


def _strip_report_text(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [_strip_report_text(item) for item in value]
    return {key: _strip_report_text(item) for key, item in value.items()}


def parse_summary_content(content: str, *, api_key: str = "") -> dict:
    if not isinstance(content, str):
        raise ValueError("响应缺少 JSON 对象")
    body = content.lstrip()
    if not body.startswith("{"):
        fence = re.search(r"```(?:json)?\s*(?=\{)", body, flags=re.IGNORECASE)
        if fence:
            body = body[fence.end():]
    start = body.find("{")
    if start < 0:
        raise ValueError("响应缺少 JSON 对象")
    report, _ = json.JSONDecoder().raw_decode(body, start)
    if contains_private_text(report, api_key):
        raise ValueError("响应包含私有字段")
    if not _valid_report(report):
        raise ValueError("响应字段或长度无效")
    return _strip_report_text(report)


def _request_summary(snapshot: dict, settings: SummarySettings, *, previous_report: dict | None = None) -> dict:
    context = {"current_snapshot": snapshot, "previous_report": previous_report}
    payload = {
        "model": settings.model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": _canonical_json(context)}],
        "max_tokens": settings.max_tokens,
    }
    if "reasoner" not in settings.model.casefold():
        payload["temperature"] = 0.3
    response = requests.post(
        f"{settings.base_url.rstrip('/')}/chat/completions", json=payload,
        headers={"Authorization": f"Bearer {settings.api_key}"}, timeout=settings.timeout,
    )
    if response.status_code != 200:
        raise ValueError(f"总结服务返回非 200 状态（{response.status_code}）")
    choice = response.json()["choices"][0]
    content = choice["message"].get("content")
    if not content:
        raise ValueError(f"总结响应正文为空（finish_reason={choice.get('finish_reason')}）")
    return parse_summary_content(content, api_key=settings.api_key)


def to_public_ai_summary(record: dict) -> dict:
    defaults = _empty_report()
    return {key: record.get(key, defaults.get(key)) for key in PUBLIC_FIELDS}


def summary_counts(view_model) -> dict:
    data = {module["id"]: module.get("data", {}) for module in view_model.get("modules", ())}
    recovery = data.get("recovery", {})
    stages = data.get("fragility-chain", {}).get("stages")
    return {"recovery_confirmed": recovery.get("confirmed"), "recovery_evaluable": recovery.get("evaluable"),
            "confirmed_stages": sum(s.get("status") == "confirmed" for s in stages) if stages is not None else None}


def snapshot_notice(report, view_model) -> str:
    if not report or report.get("status") not in {"ready", "cached"}:
        return ""
    current = summary_counts(view_model)
    saved = report.get("snapshot_counts") or {}
    changes = []
    if report.get("as_of") != view_model.get("as_of"):
        changes.append(f"看板数据基准日已更新为 {view_model.get('as_of')}")
    legacy = not saved and report.get("status") == "cached"
    recovery_changed = any(saved[k] != current[k] for k in ("recovery_confirmed", "recovery_evaluable") if k in saved)
    chain_changed = "confirmed_stages" in saved and saved["confirmed_stages"] != current["confirmed_stages"]
    if (legacy or recovery_changed) and current["recovery_evaluable"] is not None:
        changes.append(f"最新看板恢复信号为 {current['recovery_confirmed']}/{current['recovery_evaluable']} 项")
    if (legacy or chain_changed) and current["confirmed_stages"] is not None:
        changes.append(f"传导链当前确认 {current['confirmed_stages']}/5 个阶段")
    if not changes:
        return ""
    stamp = report.get("snapshot_at_beijing") or report.get("generated_at_beijing") or report.get("as_of", "")
    return f"研报基于 {stamp[:16].replace('T', ' ')}（北京时间）快照。{'，'.join(changes)}。"


def _empty_report() -> dict:
    return {key: [] if key in REPORT_LIST_FIELDS else None for key in REPORT_FIELDS}


def valid_public_ai_summary(public: dict) -> bool:
    version = public.get("schema_version")
    if type(version) is not int or version not in SUPPORTED_SCHEMA_VERSIONS:
        return False
    legacy = version == LEGACY_SCHEMA_VERSION
    fields = LEGACY_REPORT_FIELDS if legacy else REPORT_FIELDS
    empty = _empty_report()
    required = set(PUBLIC_FIELDS).difference(SNAPSHOT_FIELDS, V3_FIELDS if legacy else ())
    if not required <= public.keys() <= set(PUBLIC_FIELDS):
        return False
    if legacy and any(public.get(key, empty[key]) != empty[key] for key in V3_FIELDS):
        return False
    if (counts := public.get("snapshot_counts")) is not None and (
        not isinstance(counts, dict) or set(counts) - {"recovery_confirmed", "recovery_evaluable", "confirmed_stages"}
        or any(v is not None and (type(v) is not int or not 0 <= v <= 5) for v in counts.values())
    ):
        return False
    if (stamp := public.get("snapshot_at_beijing")) is not None:
        try:
            if datetime.fromisoformat(stamp).utcoffset() != timedelta(hours=8):
                return False
        except (TypeError, ValueError):
            return False
    status = public["status"]
    if (not all(isinstance(public[key], str) for key in ("status_zh", "trigger", "trigger_zh", "model", "as_of",
                                                       "disclaimer_zh"))
            or any(type(public[key]) is not bool for key in ("off_peak", "stale_report"))):
        return False
    report = _pick(public, *fields)
    if status in ("ready", "cached"):
        return (isinstance(public["generated_at_beijing"], str) and _generated_at(public) is not None
                and _valid_report(report, version))
    return (status in ("unavailable", "unconfigured") and public["generated_at_beijing"] is None
            and public["generated_at_utc"] is None and report == _pick(empty, *fields))


def _metadata(as_of: str, model: str, local: datetime, trigger: str, *, ready: bool) -> dict:
    if ready:
        status, status_zh = "ready", "已生成"
    elif trigger == "no_api_key":
        status, status_zh = "unconfigured", "待配置密钥"
    else:
        status, status_zh = "unavailable", "暂无总结"
    return {
        "schema_version": SCHEMA_VERSION, "status": status, "status_zh": status_zh, "model": model, "as_of": as_of,
        "trigger": trigger, "trigger_zh": TRIGGER_LABELS[trigger],
        "generated_at_beijing": local.isoformat(timespec="seconds") if ready else None,
        "generated_at_utc": local.astimezone(UTC).isoformat(timespec="seconds") if ready else None,
        "off_peak": is_off_peak_beijing(local), "stale_report": False, "disclaimer_zh": DISCLAIMER,
    }


def _valid_cache(record: object, api_key: str) -> bool:
    if (not isinstance(record, dict) or record.get("status") != "ready"
            or not isinstance(record.get("snapshot_hash"), str)
            or any(type(record.get(field)) is not int for field in ("chain_severity", "fsi_severity"))):
        return False
    public = _pick(record, *PUBLIC_FIELDS)
    return valid_public_ai_summary(public) and not contains_private_text(record, api_key)


def _fixture_summary(as_of: str, local: datetime) -> dict:
    day = date.fromisoformat(as_of)
    prior_weekday = day - timedelta(days={0: 3, 6: 2}.get(day.weekday(), 1))
    return {
        **_metadata(as_of, f"{DEFAULT_MODEL}（演练样例）", local, "fixture", ready=True),
        "tone": "orange", "regime_label": "转谨慎", "regime_tilt": "首次定档「转谨慎」，偏向中性",
        "verdict_tag": "局部偏紧",
        "plain_takeaway": ("市场仍有点紧，但隔夜借钱已经比这一轮最贵的时候容易，银行的现金缓冲却还贴近观察线，"
                           "企业发债压力暂未越线，股市也还有资金承接。"),
        "three_lines_brief": [
            {"id": "funding", "label": "美元资金面", "tone": "orange", "status_short": "回落待验",
             "one_liner": "隔夜借钱比前几天便宜了，银行手上的现金余量仍需留意。",
             "key_metric": "SOFR-IORB +1bp"},
            {"id": "credit", "label": "企业与非银信用", "tone": "yellow", "status_short": "偏紧待验",
             "one_liner": "低评级企业借钱仍偏贵，压力有没有扩散要等官方补数。",
             "key_metric": "高收益利差 365bp"},
            {"id": "ai_equity", "label": "AI 与股市传导", "tone": "yellow", "status_short": "承接有限",
             "one_liner": "股市下跌时还有资金接盘，重投入的算力公司仍弱于现金流较好的大厂。",
             "key_metric": "暗池买入指数 43.8%"},
        ],
        "stance_zh": "风险预算暂留余量，控制依赖隔夜融资的杠杆，尾部对冲重点覆盖国债集中结算窗口。",
        "watchpoints": [
            {"direction": "up", "label": "现金缓冲",
             "text": "银行准备金还有四百亿美元才碰到观察线，重点盯结算后这层缓冲会不会变薄。"},
            {"direction": "down", "label": "接盘转强",
             "text": "暗池买盘距强承接线还有一点二个百分点，连续三天回到门槛上方才算改善。"},
            {"direction": "watch", "label": "信用补验",
             "text": "上一交易日的高收益利差离警戒线还有三十五个基点，等官方更新核对当天是否扩大。"},
        ],
        "headline": ("这期演练以美元体系流动性为压力主轴，定档「转谨慎」，偏向中性。隔夜融资溢价已从峰值回落，准备金仍接近观察线。"
                     "高利率下的企业与非银信用收紧尚待有效收益率补验；AI 算力基建融资与盈利分化则用重资产公司的相对表现单独跟踪。"),
        "sections": [
            {"id": "funding", "title": "隔夜借钱便宜了多少",
             "body": ("美元融资价格已从峰值回落，银行现金缓冲仍贴近观察线。剔除结算扰动后，隔夜融资利差从近七次峰值 +13bp 回到 +1bp，"
                      "距 +3bp 观察线还有 2bp。"
                      "近七日常备回购曾有 15 亿美元接纳，最新观测为零，累计金额来自前几天。准备金为 2.94 万亿美元，"
                      "距 2.90 万亿观察线尚有 400 亿美元。LPI 为 57，较十三周前升 5 分，处于中性区的拐点观察象限。"
                      "缓冲是否继续变薄还要等新一周准备金。")},
            {"id": "equity_dark_pool", "title": "暗池有承接但缓冲有限",
             "body": ("暗池买盘有所恢复，重资产算力公司相对现金流大厂仍偏弱。DIX 从十日前的 41.6% 回到 43.8%，"
                      "高于 43.1% 的五日均线，离 45% 强承接线差 1.2 个百分点。日频标普 Gamma 仍为正，"
                      "盘外缓存的纳指期权链偏负，盘中波动是否放大仍需更新确认。去杠杆五项只确认两项。"
                      "算力公司的相对弱势属于市场代理信号，无法据此确认实际融资缺口，后续要看芯片走弱是否扩散到更多成分。")},
            {"id": "credit_calendar", "title": "信用补验与国债结算",
             "body": (f"信用利差仍在警戒线内，当天扩散情况待官方补验。{prior_weekday} 的投资级利差为 86bp，"
                      "离 100bp 关键线有 14bp；高收益利差为 365bp，距 400bp 警戒线还差 35bp。"
                      f"{as_of} 的十年实际利率为 1.82%，可先用来核对利率端。未来两周留意国债集中结算和联储决议，"
                      "若高收益债、上市放贷机构和银行股一起跑输，再用更新后的信用利差和有效收益率复核压力是否扩散。")},
        ],
        "downgrade_conditions": [
            "国债集中结算过后，普通交易日 SOFR 减 IORB 连续三次低于 +3bp，且最新 SRF 接纳额为零。",
            "官方更新后 IG 仍低于 100bp、HY 仍低于 400bp，且 DIX 连续三次回到 45% 或以上。",
        ],
        "upgrade_conditions": [
            "普通交易日 SOFR 减 IORB 连续三次达到 +5bp，同时准备金降至 2.90 万亿美元或以下。",
            "最新同日 IG 扩至 100bp 以上且继续走阔，同时 HY 达到 400bp 或 DIX 跌破 40%。",
        ],
        "data_caveats": ("以上数字为离线研报演练，信用示例滞后一个交易日，准备金与 LPI 按周公布，"
                         "纳指期权敞口为盘外缓存，几组读数来自不同观测时点。"),
    }


def build_ai_summary(view_model: dict, store: StateStore, *, fixture: bool = False, save_state: bool = True,
                     force: bool = False, enabled: bool | None = None, now: datetime | None = None) -> dict:
    local = _beijing(now or utc_now())
    as_of = view_model["as_of"]
    if fixture:
        return {**_fixture_summary(as_of, local), "snapshot_counts": {"recovery_confirmed": 2, "recovery_evaluable": 5},
                "snapshot_at_beijing": local.isoformat(timespec="seconds")}
    settings = SummarySettings.from_env(enabled)
    stored = store.read("ai-summary")
    prev = stored if _valid_cache(stored, settings.api_key) else None
    snapshot = build_summary_snapshot(view_model)
    digest = summary_snapshot_hash(snapshot)
    baseline = extract_trigger_baseline(snapshot)
    chain_severity, fsi_severity = (SEVERITY.get(snapshot[key].get("state"), -1) for key in ("fragility_chain", "fsi"))
    decision = decide_refresh(enabled=settings.enabled, api_key_present=bool(settings.api_key), dt_bj=local,
                              snapshot_hash=digest, chain_severity=chain_severity, fsi_severity=fsi_severity,
                              prev=prev, force=force, baseline=baseline)
    trigger = decision.trigger
    LOGGER.info("AI 研报调度决策：refresh=%s trigger=%s (%s) off_peak=%s",
                decision.refresh, trigger, TRIGGER_LABELS.get(trigger, trigger), is_off_peak_beijing(local))
    model = DEFAULT_MODEL if contains_private_text(settings.model, settings.api_key) else settings.model
    if decision.refresh:
        try:
            previous_report = _pick(prev, *PREVIOUS_FIELDS) if prev is not None else None
            report = _request_summary(snapshot, settings, previous_report=previous_report)
        except (requests.RequestException, OSError, ValueError, KeyError, IndexError, TypeError, RecursionError) as exc:
            LOGGER.warning("DeepSeek 总结生成失败（%s），继续检查本地缓存。", type(exc).__name__)
            trigger = "request_failed"
        else:
            generated = _beijing(now or utc_now())
            record = {**_metadata(as_of, model, generated, trigger, ready=True), **report,
                      "snapshot_counts": summary_counts(view_model),
                      "snapshot_at_beijing": view_model.get("built_at", {}).get("beijing") or local.isoformat(timespec="seconds"),
                      "off_peak": is_off_peak_beijing(local), "snapshot_hash": digest, "slot_key": decision.slot_key,
                      "chain_severity": chain_severity, "fsi_severity": fsi_severity,
                      "trigger_baseline": baseline,
                      "generation_history_bj": _update_generation_history(prev, generated)}
            if save_state:
                try:
                    store.write("ai-summary", record)
                except OSError:
                    LOGGER.warning("DeepSeek 总结缓存无法写入。")
            return record
    if prev is not None:
        return {**prev, "status": "cached", "status_zh": "沿用缓存",
                "stale_report": local - _generated_at(prev) > timedelta(hours=36)}
    return {**_metadata(as_of, model, local, trigger, ready=False), **_empty_report()}
