"""静态中文浅色金融研报看板渲染器。读取 Phase 3A 的 view_model 输出独立 HTML。"""
from html import escape
from json import dumps
from math import isfinite
from typing import Any, Mapping

from mfc.ai_summary import snapshot_notice
from mfc.content.explainers import explain_yield_curve_card
from mfc.content.formatting import (
    USD_DISPLAY_UNITS, USD_UNIT_MULTIPLIERS, format_bn_usd_cn, format_usd_cn,
)

from .assets import CSS, JS, PLOTLY_CDN_URL

_STATE_ZH = {
    "normal": "正常", "watch": "观察", "elevated": "升高", "stress": "压力",
    "context": "背景", "unavailable": "不可用",
    "quiet": "平静", "partial": "部分触发", "confirmed": "确认",
}
_STATE_TONE = {
    "normal": "green", "watch": "yellow", "elevated": "orange", "stress": "red",
    "context": "gray", "unavailable": "gray",
    "quiet": "green", "partial": "yellow", "confirmed": "red",
}
_STAGE_TONE = {"confirmed": "red", "partial": "yellow", "quiet": "green", "unavailable": "gray"}
_SIGNAL_TONE = {"on": "orange", "off": "green", "unavailable": "gray"}
_LOCUS_ZH = {"broad": "全局紧张", "secured": "抵押挤压", "unsecured": "无抵押异常", "calm": "平静"}
_FACTOR_ZH = {
    "short_rate": "短端利率", "duration_supply": "久期供给",
    "inverse_liquidity": "净流动性反向", "vix": "波动放大器",
}
_CHAIN_KEY_ZH = {
    "stage_0": "阶段 0（背景）", "stage_1": "阶段 1（回购承压）", "stage_2": "阶段 2（准备金稀缺）",
    "stage_3": "阶段 3（跨资产传导）", "stage_4": "阶段 4（放大器触发）",
    "level": "传导链综合等级", "fsi": "资金压力指数（FSI）",
}
_TENOR_ZH = {"UST2Y": "2 年美债", "UST5Y": "5 年美债", "UST10Y": "10 年美债"}
_SECTION_META = {
    "overview": ("核心研判", "AI 双层研报、全局研判结论、三线总览与五阶段传导链"),
    "backdrop": ("第一层", "慢变量宏观流动性背景与历史条件尾部收益"),
    "conditions": ("第二层", "美元融资三腿、准备金与回购、企业/非银信用压力及官方利差利率"),
    "crowding": ("第三层", "标普头部集中度、AI 基建融资敏感代理与龙头股广度"),
    "amplifiers": ("第四层", "盘面风格、做市商 Gamma、暗池承接与去杠杆恢复确认"),
    "calendar-health": ("日历与透明", "未来 120 天流动性压力日历与全量采集源鲜度状态"),
}
_SECTION_MODULE_ORDER = {
    "overview": ("ai-summary", "key-takeaway", "parallel-overview", "fragility-chain", "fsi", "recent-changes"),
    "crowding": ("cftc-positioning", "spy-concentration", "ai-capex-sensitivity", "ai-breadth"),
}
_PARALLEL_TRACK_IDS = frozenset(("corporate-private-credit", "ai-capex-sensitivity"))
_WATCHPOINT_META = {
    "up": ("↑", "is-up"),
    "down": ("↓", "is-down"),
    "watch": ("◎", "is-watch"),
}
_FUNDING_RATES = ("SOFR", "BGCR", "TGCRRATE", "OBFR", "EFFR")
_FUNDING_VOLUMES = ("SOFRVOL", "BGCRVOL", "TGCRVOLUME", "OBFRVOL", "EFFRVOL")
_BACKSTOP_IDS = ("RPONTSYD", "SWPT", "H41RESPPALGTRFNWW", "WLCFLPCL", "WLRRAFOIAL")
_RECOVERY_VOTE_KEYS = {
    "vix_inversion": "vix", "BTC_funding": "btc", "ETH_funding": "eth",
    "ndx_cover": "ndx", "sector_correlation": "sectors",
}
_DIX_REGIME_TAG_CLS = {
    "暗池强承接": "is-accent",
    "中性承接": "",
    "承接偏弱": "is-warn",
    "承接疲弱": "is-hard",
}
_AI_SECTION_TAG_ZH = {
    "funding": "资金面",
    "equity_dark_pool": "股市与暗池",
    "credit_calendar": "信用与日历",
}
_DISPLAY_EN_OVERRIDES = {
    "WTREGEN": "Treasury General Account (Weekly Avg)",
    "WRESBAL": "Bank Reserves with Fed (Weekly Avg)",
    "WALCL": "Fed Total Assets (Wed Level)",
    "RPONTSYD": "Fed Overnight Repo (SRF / TOMO)",
    "RRPONTSYD": "Fed Overnight Reverse Repo (ON RRP)",
    "WLCFLPCL": "Discount Window Primary Credit",
    "SWPT": "Central Bank Liquidity Swaps",
    "H41RESPPALGTRFNWW": "Foreign Official Repo (FIMA)",
    "WLRRAFOIAL": "Foreign Official Reverse Repo",
    "WSHOBL": "Fed Treasury Bills Held Outright",
    "WSHOSHO": "Fed Securities Held Outright",
    "WSHONBNL": "Fed Nominal Treasury Notes & Bonds",
    "WSHOMCB": "Fed Agency MBS Held Outright",
    "WSEFINTL1": "Foreign Official Custody Holdings",
    "BAMLH0A0HYM2": "US High Yield OAS",
    "BAMLC0A0CM": "US Investment Grade Corporate OAS",
    "BAMLC0A4CBBB": "US BBB Corporate OAS",
    "BAMLH0A1HYBB": "US BB High Yield OAS",
    "BAMLH0A2HYB": "US Single-B High Yield OAS",
    "BAMLH0A3HYC": "US CCC & Lower High Yield OAS",
    "BAMLEMCBPIOAS": "EM Corporate Plus OAS",
    "DGS2": "2Y Treasury Constant Maturity Yield",
    "DGS5": "5Y Treasury Constant Maturity Yield",
    "DGS10": "10Y Treasury Constant Maturity Yield",
    "DGS30": "30Y Treasury Constant Maturity Yield",
    "T10Y2Y": "10Y − 2Y Treasury Spread",
    "T10Y3M": "10Y − 3M Treasury Spread",
    "DFII10": "10Y TIPS Real Yield",
    "THREEFYTP10": "10Y Zero-Coupon Term Premium",
    "TASACBW027SBOG": "Commercial Bank Treasury & Agency Holdings",
    "ANFCI": "Chicago Fed Adjusted NFCI",
}


def _short_en(item_id: str, full_en: str) -> tuple[str, str]:
    cleaned = str(full_en or "").strip()
    override = _DISPLAY_EN_OVERRIDES.get(str(item_id or ""))
    if override:
        return override, cleaned
    return cleaned, cleaned


def _td(label: str, inner_html: str, *, cls: str = "") -> str:
    cls_attr = f' class="{_e(cls)}"' if cls else ""
    return f'<td data-label="{_e(label)}"{cls_attr}><div class="td-val">{inner_html}</div></td>'


def _e(value: Any) -> str:
    return escape("" if value is None else str(value), quote=True)


def _tone(color: str | None) -> str:
    return color if color in {"green", "yellow", "orange", "red", "gray"} else "gray"


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _signed(value: Any, unit: str = "", digits: int = 2) -> str:
    if not _is_num(value):
        return "—"
    num = 0.0 if abs(float(value)) < 1e-12 else float(value)
    formatted = f"{num:+,.{digits}f}".rstrip("0").rstrip(".")
    if formatted in {"+0", "-0"}:
        formatted = "0"
    return f"{formatted}{unit}"


def _pct(value: Any, digits: int = 1) -> str:
    if not _is_num(value):
        return "—"
    return f"{float(value) * 100:.{digits}f}%"


def _fmt_iso_time(raw: str | None, suffix: str) -> str:
    if not raw or not isinstance(raw, str):
        return "—"
    cleaned = raw.replace("T", " ")
    for sep in ("+", "Z"):
        if sep in cleaned[10:]:
            cleaned = cleaned[:10] + cleaned[10:].split(sep, 1)[0]
            break
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    return f"{cleaned} {suffix}"


def _fmt_iso_minute(raw: str | None, suffix: str) -> str:
    if not raw or not isinstance(raw, str):
        return "—"
    cleaned = raw.replace("T", " ")
    for sep in ("+", "Z"):
        if sep in cleaned[10:]:
            cleaned = cleaned[:10] + cleaned[10:].split(sep, 1)[0]
            break
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    if len(cleaned) >= 16 and cleaned[13:14] == ":":
        cleaned = cleaned[:16]
    return f"{cleaned} {suffix}"


def _fmt_amount_usd(value: Any) -> str:
    return format_usd_cn(value)


def _badge(label: str, color: str) -> str:
    return f'<span class="badge tone-{_tone(color)}">{_e(label)}</span>'


def _lag_badge(row: Mapping) -> str:
    tier = row.get("freshness_tier")
    if tier is None:
        if not row.get("lagging_market_close"):
            return ""
        tier = "warn"
    if tier == "normal":
        return ""
    obs = row.get("observation_date")
    obs_prefix = f"观测日 {obs}，" if obs else ""
    cal_days = row.get("lag_calendar_days")
    biz_days = row.get("lag_business_days")
    cadence = row.get("freshness_cadence")
    if tier == "pending":
        if row.get("lag_calendar_noise_skipped"):
            label = "避日历日·T-1"
            tip = (f"{obs_prefix}已按口径剔除日历噪点日（税期/月末等），"
                   f"相对美股收盘仅差 {biz_days} 个常规交易日，属官方 T+1 常规发布窗口")
        elif biz_days == 0:
            label = "T-1 口径·待官源"
            tip = f"{obs_prefix}美股基准收盘日适逢美国联邦假日，属官方常规发布窗口"
        else:
            label = "T-1 口径·待官源"
            days_txt = biz_days if biz_days is not None else 1
            tip = f"{obs_prefix}落后美股收盘 {days_txt} 个交易日，属官方 T+1 常规发布窗口"
        return f'<span class="micro-tag is-pending" title="{_e(tip)}">{label}</span>'
    if cadence == "same_day" and biz_days is not None:
        tip = f"{obs_prefix}落后美股基准收盘日 {cal_days} 个日历日（{biz_days} 个交易日），行情源应同日更新，请留意补验"
    elif cadence == "t_plus_1" and biz_days is not None:
        tip = f"{obs_prefix}落后美股基准收盘日 {biz_days} 个交易日（{cal_days} 个日历日），超出官方 T+1 常规发布窗口，请留意补验"
    else:
        tip = f"观测日落后美股基准收盘日 {cal_days} 个日历日"
    return f'<span class="micro-tag is-warn" title="{_e(tip)}">前日读数·待补验</span>'


def _explainer_block(what: str, current: str, color: str) -> str:
    what_txt = what.strip() if isinstance(what, str) and what.strip() else "观察该指标相对历史区间的变化。"
    cur_txt = current.strip() if isinstance(current, str) and current.strip() else "当前暂缺进一步研判说明。"
    return (
        f'<div class="explainer tone-{_tone(color)}">'
        f'<p data-line="what"><span class="exp-tag exp-tag-what">看什么</span>'
        f'<span class="exp-text">{_e(what_txt)}</span></p>'
        f'<p data-line="current"><span class="exp-tag exp-tag-current">当前</span>'
        f'<span class="exp-text">{_e(cur_txt)}</span></p>'
        "</div>"
    )


def _card_facts(card: Mapping) -> list[str]:
    cid = card.get("id", "")
    details = card.get("details") or {}
    facts: list[str] = []
    if "active" in details and "symbols" in details:
        if cid == "AI_CAPEX_VS_HYPERSCALER":
            facts.append("等权基建篮子 " + "、".join(details["heavy_capex"]))
            facts.append("等权大厂篮子 " + "、".join(details["hyperscalers"]))
        elif cid != "AI_BREADTH_STRESS":
            facts.append("观测标的 " + "、".join(details["symbols"]))
        for key, label in (("change_20_pct", "20 日相对收益"), ("change_60_pct", "60 日相对收益"),
                           ("above_50_pct", "站上 50 日线"), ("above_200_pct", "站上 200 日线"),
                           ("KBE_drawdown_20_pct", "商业银行回撤"), ("KRE_drawdown_20_pct", "区域银行回撤")):
            if _is_num(details.get(key)):
                facts.append(f"{label} {details[key]:.1f}%")
        facts.append(str(card.get("reason") or ""))
    if details.get("source") and cid == "vix_inversion":
        facts.append(f"期限结构来源：{details['source']}")
    if details.get("lagging_symbols"):
        facts.append("待补齐板块 ETF：" + "、".join(details["lagging_symbols"]))

    if cid == "funding_price":
        if _is_num(details.get("raw_bp")):
            facts.append(f"最新原始利差 {_signed(details['raw_bp'], ' bp', 2)}")
        last3 = details.get("last_three_bp")
        if isinstance(last3, list) and last3:
            seq = " / ".join(f"{float(x):.1f}" for x in last3 if _is_num(x))
            if seq:
                facts.append(f"近 3 日：{seq} bp")
    elif cid in {"reserves_pressure", "tga_pressure"}:
        if _is_num(details.get("change_1w_bn")):
            facts.append(f"Δ1w {format_bn_usd_cn(details['change_1w_bn'], signed=True)}")
        if _is_num(details.get("change_4w_bn")):
            facts.append(f"Δ4w {format_bn_usd_cn(details['change_4w_bn'], signed=True)}")
        if _is_num(details.get("weekly_pace_bn")):
            facts.append(f"周均速率 {format_bn_usd_cn(details['weekly_pace_bn'], signed=True, suffix='/周')}")
    elif cid == "net_liquidity":
        if _is_num(details.get("change_1w_bn")):
            facts.append(f"Δ1w {format_bn_usd_cn(details['change_1w_bn'], signed=True)}")
        if _is_num(details.get("change_4w_bn")):
            facts.append(f"Δ4w {format_bn_usd_cn(details['change_4w_bn'], signed=True)}")
        contrib = details.get("contributions_bn")
        if isinstance(contrib, Mapping):
            parts = []
            for key, name in (("assets", "资产"), ("tga", "TGA"), ("on_rrp", "RRP")):
                if _is_num(contrib.get(key)):
                    parts.append(f"{name} {_signed(float(contrib[key]) * 10.0, '', 1)}")
            if parts:
                facts.append("周贡献（亿美元）：" + " · ".join(parts))
    elif cid == "RMP":
        if _is_num(details.get("change_1w_bn")):
            facts.append(f"本周变动 {format_bn_usd_cn(details['change_1w_bn'], signed=True)}")
        if _is_num(details.get("weekly_pace_bn")):
            facts.append(f"前期周均 {format_bn_usd_cn(details['weekly_pace_bn'], signed=True, suffix='/周')}")
        if _is_num(details.get("pace_difference_bn")):
            facts.append(f"节奏差 {format_bn_usd_cn(details['pace_difference_bn'], signed=True, suffix='/周')}")
    elif cid == "NYFED_REPO":
        if _is_num(details.get("seven_day_bn")):
            facts.append(f"7 日累计 {format_bn_usd_cn(details['seven_day_bn'])}")
        if _is_num(details.get("nonzero_days")):
            facts.append(f"近 7 日非零 {int(details['nonzero_days'])} 天")
    elif cid in _FUNDING_RATES:
        if _is_num(details.get("median_5_bp")):
            facts.append(f"5 观测中位 {float(details['median_5_bp']):.2f} bp")
        if _is_num(details.get("change_20_bp")):
            facts.append(f"20 观测变动 {_signed(details['change_20_bp'], ' bp', 2)}")
    elif cid == "repo_tail":
        if _is_num(details.get("smoothed_bp")):
            facts.append(f"5 日平滑 {float(details['smoothed_bp']):.2f} bp")
    elif cid in _BACKSTOP_IDS:
        if _is_num(details.get("four_week_change_bn")):
            facts.append(f"4 周变动 {format_bn_usd_cn(details['four_week_change_bn'], signed=True)}")
        if _is_num(details.get("seven_day_bn")):
            facts.append(f"7 日累计 {format_bn_usd_cn(details['seven_day_bn'])}")
    elif cid == "basis_trade":
        tenors = details.get("tenors")
        if isinstance(tenors, list) and tenors:
            facts.append("覆盖期限：" + " / ".join(_TENOR_ZH.get(t, t) for t in tenors))
    elif cid in {"spy_top5", "spy_top10"}:
        if _is_num(details.get("sample_count")):
            cnt = int(details["sample_count"])
            facts.append(f"历史样本累积中（{cnt}/60 天）" if details.get("insufficient_60_days") else f"已累积 {cnt} 个持仓日")
    elif cid in {"ai_breadth_50", "ai_breadth_200"}:
        if _is_num(details.get("above")) and _is_num(details.get("evaluable")):
            facts.append(f"站上均线 {int(details['above'])} / {int(details['evaluable'])} 只")
    elif cid in {"SMH_SPY", "SOXX_SPY"}:
        if _is_num(details.get("return_60_pct")):
            facts.append(f"60 日相对收益 {_signed(details['return_60_pct'], '%', 2)}")
        if _is_num(details.get("ma_50")) and _is_num(details.get("ma_200")):
            facts.append(f"50/200 日均线 {float(details['ma_50']):.3f} / {float(details['ma_200']):.3f}")
    elif cid in {"RSP_SPY", "IWM_SPY", "QQQ_SPY"}:
        if _is_num(details.get("return_20_pct")):
            facts.append(f"20 日相对收益 {_signed(details['return_20_pct'], '%', 2)}")
        if _is_num(details.get("return_20_percentile")):
            facts.append(f"收益第 {float(details['return_20_percentile']):.1f} 分位")
    elif cid == "SPY_VOLUME":
        if "down_day" in details:
            facts.append("当日下跌" if details["down_day"] else "当日未下跌")
        if "down_on_high_volume" in details:
            facts.append("下跌放量触发" if details["down_on_high_volume"] else "未触发下跌放量")
    elif cid in {"GLD", "USO"}:
        rets = details.get("returns_pct")
        if isinstance(rets, Mapping):
            items = [f"{k} 日 {_signed(rets.get(k), '%', 2)}" for k in ("1", "5", "20") if _is_num(rets.get(k))]
            if items:
                facts.append("区间收益：" + " · ".join(items))
    elif cid in {"SPY_GEX", "QQQ_GEX"}:
        if _is_num(details.get("contract_count")):
            facts.append(f"合约数 {int(details['contract_count'])}")
        if _is_num(details.get("expiry_count")):
            facts.append(f"覆盖 {int(details['expiry_count'])} 个到期日")
    elif cid == "DIX":
        if _is_num(details.get("ma_5")):
            facts.append(f"5 日均值 {float(details['ma_5']):.1f}%")
        if _is_num(details.get("ma_20")):
            facts.append(f"20 日均值 {float(details['ma_20']):.1f}%")
        if _is_num(details.get("change_5d_pp")):
            delta = 0.0 if abs(float(details["change_5d_pp"])) < 1e-12 else float(details["change_5d_pp"])
            facts.append(f"5 日变动 {delta:+.1f} 百分点")
        if _is_num(details.get("spx_close")):
            facts.append(f"同期标普 {float(details['spx_close']):,.1f}")
    elif cid == "SM_GEX":
        if _is_num(details.get("ma_5_bn")):
            facts.append(f"5 日均值 {format_bn_usd_cn(details['ma_5_bn'], signed=True)}")
    elif cid == "ndx_cover":
        if "turning" in details:
            facts.append("仓位回补拐点已现" if details["turning"] else "仓位尚未拐头")
    elif cid == "sector_correlation":
        if _is_num(details.get("two_week")) and _is_num(details.get("one_month")):
            facts.append(f"两周 {float(details['two_week']):.3f} · 一月 {float(details['one_month']):.3f}")
    elif cid == "FSI":
        if _is_num(details.get("usable_components")):
            facts.append(f"有效分项 {int(details['usable_components'])} 项")
        facts.append("警戒线：60 观察 · 80 升高 · 95 压力")
    elif cid == "active_backstops":
        if _is_num(details.get("evaluable")):
            facts.append(f"可评估工具 {int(details['evaluable'])} 项")
    elif _is_num(details.get("weekly_change")):
        unit = str(card.get("unit") or "")
        if unit in USD_UNIT_MULTIPLIERS:
            delta_txt = format_usd_cn(float(details["weekly_change"]) * USD_UNIT_MULTIPLIERS[unit], signed=True)
            facts.append(f"一周变动 {delta_txt}")
        else:
            unit_txt = f" {unit}" if unit else ""
            facts.append(f"一周变动 {_signed(details['weekly_change'], unit_txt, 2)}")

    if _is_num(card.get("zscore")):
        facts.append(f"标准分 z = {_signed(card['zscore'], '', 2)}")
    return facts


def _card_en_html(card: Mapping) -> str:
    full_en = str(card.get("name_en") or "").strip()
    code_ref = str(card.get("code_ref") or "").strip()
    if not full_en and not code_ref:
        return ""
    cid = str(card.get("id") or "")
    display_en, raw_en = _short_en(cid, full_en)
    title_attr = f' title="{_e(raw_en)}"' if raw_en and display_en != raw_en else ""
    show_code = bool(code_ref) and code_ref.lower() not in display_en.lower()
    if display_en and show_code:
        inner = f'{_e(display_en)}<span class="card-code"> · {_e(code_ref)}</span>'
    elif display_en:
        inner = _e(display_en)
    else:
        inner = f'<span class="card-code">{_e(code_ref)}</span>'
    return f'<div class="card-en"{title_attr}>{inner}</div>'


def _fmt_inspector_x(raw: Any, axis_type: str) -> str:
    if axis_type == "date":
        text = str(raw)
        if len(text) > 10 and "T" in text and not text[11:19].startswith("00:00:00"):
            return f"{text[:10]} {text[11:16]} UTC"
        return text[:10]
    if axis_type == "linear" and _is_num(raw):
        num = float(raw)
        return str(int(round(num))) if abs(num - round(num)) < 1e-9 else f"{num:.2f}".rstrip("0").rstrip(".")
    return str(raw)


def _fmt_inspector_num(value: float, unit: str) -> str:
    if not _is_num(value):
        return "—"
    if unit in USD_DISPLAY_UNITS:
        return format_usd_cn(float(value) * USD_DISPLAY_UNITS[unit])
    num = float(value)
    abs_val = abs(num)
    if unit in {"张", "项"} and abs(num - round(num)) < 1e-6:
        text = f"{int(round(num)):,}"
    elif unit in {"比值", "相关系数"} or (not unit and abs_val < 10):
        text = f"{num:,.3f}".rstrip("0")
        if text.endswith("."):
            text += "00"
        elif len(text.split(".")[-1]) == 1:
            text += "0"
    elif unit == "%" and 0 < abs_val < 0.1:
        text = f"{num:,.4f}"
    else:
        text = f"{num:,.2f}"
    if not unit:
        return text
    if unit == "%":
        return f"{text}%"
    return f"{text} {unit}"


def _heat_dot_color(pct: float) -> str:
    if pct <= 25:
        return "#0284c7"
    if pct <= 50:
        return "#38bdf8"
    if pct <= 75:
        return "#f59e0b"
    return "#dc2626"


def _initial_chart_readout(spec: Mapping) -> tuple[str, int, list[tuple[str, str, str, str | None]]] | None:
    traces = spec.get("data") or ()
    if not traces:
        return None
    layout = spec.get("layout") or {}
    mfc_meta = spec.get("mfc_meta") if isinstance(spec.get("mfc_meta"), Mapping) else {}
    is_rebased = bool(mfc_meta.get("rebase"))
    axis_type = str(((layout.get("xaxis") or {}).get("type")) or "date")
    fallback_unit = str((((layout.get("yaxis") or {}).get("title") or {}).get("text")) or "")
    fallback_unit2 = str((((layout.get("yaxis2") or {}).get("title") or {}).get("text")) or "")

    if len(traces) == 1 and traces[0].get("type") == "heatmap":
        tr = traces[0]
        xs = tr.get("x") or ()
        z_rows = tr.get("z") or ()
        zs = z_rows[0] if z_rows and isinstance(z_rows[0], (list, tuple)) else ()
        valid = [(xv, float(zv)) for xv, zv in zip(xs, zs) if _is_num(zv)]
        if not valid:
            return None
        last_x, last_z = valid[-1]
        meta = tr.get("meta") if isinstance(tr.get("meta"), Mapping) else {}
        tr_yaxis = str(tr.get("yaxis") or "y")
        unit = str(meta["unit"]) if "unit" in meta else (fallback_unit2 if tr_yaxis == "y2" else fallback_unit)
        name = str(tr.get("name") or "净持仓分位")
        return str(last_x), len(valid), [(_heat_dot_color(last_z), name, _fmt_inspector_num(last_z, unit), None)]

    active_traces = [tr for tr in traces if tr.get("visible") not in ("legendonly", False)]
    read_traces = active_traces if active_traces else traces

    seen: dict[Any, Any] = {}
    for tr in traces:
        for xv, yv in zip(tr.get("x") or (), tr.get("y") or ()):
            if _is_num(yv):
                key = float(xv) if axis_type == "linear" and _is_num(xv) else str(xv)
                if key not in seen:
                    seen[key] = xv
    if not seen:
        return None
    if axis_type == "linear":
        ordered_keys = sorted(seen.keys())
    elif axis_type == "date":
        ordered_keys = sorted(seen.keys())
    else:
        ordered_keys = list(seen.keys())
    last_key = ordered_keys[-1]
    last_raw = seen[last_key]

    items: list[tuple[str, str, str, str | None]] = []
    for tr in read_traces:
        xs = tr.get("x") or ()
        ys = tr.get("y") or ()
        custom = tr.get("customdata") if isinstance(tr.get("customdata"), (list, tuple)) else ()
        meta = tr.get("meta") if isinstance(tr.get("meta"), Mapping) else {}
        tr_yaxis = str(tr.get("yaxis") or "y")
        unit = str(meta["unit"]) if "unit" in meta else (fallback_unit2 if tr_yaxis == "y2" else fallback_unit)
        marker_color = (tr.get("marker") or {}).get("color")
        line_color = (tr.get("line") or {}).get("color")
        for idx, (xv, yv) in enumerate(zip(xs, ys)):
            if not _is_num(yv):
                continue
            key = float(xv) if axis_type == "linear" and _is_num(xv) else str(xv)
            if key != last_key:
                continue
            if isinstance(marker_color, (list, tuple)) and idx < len(marker_color):
                color = str(marker_color[idx])
            elif isinstance(marker_color, str):
                color = marker_color
            elif isinstance(line_color, str):
                color = line_color
            else:
                color = "#0f766e"
            if is_rebased:
                val_text = f"{float(yv):,.2f} 点（{float(yv) - 100.0:+.1f}%）"
                note = None
            else:
                val_text = _fmt_inspector_num(float(yv), unit)
                note = str(custom[idx]) if idx < len(custom) and custom[idx] else None
            items.append((color, str(tr.get("name") or ""), val_text, note))
            break
    return _fmt_inspector_x(last_raw, axis_type), len(ordered_keys), items


def _render_card(
    card: Mapping, *, wide: bool = False, extra_class: str = "", display_override: str | None = None,
    extra_tags: tuple[tuple[str, str], ...] = (), extra_facts: tuple[str, ...] = (),
    current_override: str | None = None, stale_override: bool = False,
    summary_style: bool = False,
) -> str:
    source_status = str(card.get("source_status") or "live")
    is_stale = stale_override or source_status == "stale"
    color = "gray" if is_stale or source_status == "cached" else _tone(card.get("color"))
    state = str(card.get("state") or "context")
    state_zh = "过期" if is_stale else str(card.get("state_zh") or _STATE_ZH.get(state, "背景"))
    display_val = display_override if display_override is not None else str(card.get("display_value") or "—")

    tags_html = [_lag_badge(card)]
    if card.get("mixed_cadence"):
        tags_html.append('<span class="micro-tag is-warn">混频日度补充</span>')
    for label, cls in extra_tags:
        cls_attr = f"micro-tag {cls}".strip()
        tags_html.append(f'<span class="{cls_attr}">{_e(label)}</span>')
    tags_html.append(f'<span class="badge">{_e(state_zh)}</span>')

    facts = [*extra_facts, *_card_facts(card)]
    facts_html = (
        '<div class="card-facts">' + "".join(f"<span>{_e(item)}</span>" for item in facts) + "</div>"
        if facts else ""
    )

    pct_html = ""
    if _is_num(card.get("percentile")):
        pct_val = max(0.0, min(100.0, float(card["percentile"])))
        pct_html = (
            '<div class="pct-meter">'
            f'<span>历史第 {pct_val:.1f} 分位</span>'
            f'<div class="pct-track"><div class="pct-fill" style="width:{pct_val:.1f}%"></div></div>'
            "</div>"
        )

    meta_parts = []
    if card.get("observation_date"):
        meta_parts.append(f"观测日 {card['observation_date']}")
    if source_status == "cached":
        meta_parts.append("来源：本地缓存回退")
    elif is_stale:
        meta_parts.append("鲜度不足，已灰显")
    elif source_status == "unavailable":
        meta_parts.append("数据暂不可用")
    meta_html = (
        '<div class="card-meta">' + "".join(f"<span>{_e(item)}</span>" for item in meta_parts) + "</div>"
        if meta_parts else ""
    )

    exp = card.get("explanation") or {}
    current_txt = current_override if current_override is not None else exp.get("current", "")
    explainer_html = _explainer_block(exp.get("what", ""), current_txt, color)
    classes = ["metric-card", f"tone-{color}"]
    if wide:
        classes.append("wide")
    if extra_class:
        classes.append(extra_class)
    val_cls = "card-value is-summary" if summary_style else "card-value"
    stale_attr = ' data-stale="true"' if is_stale else ""
    en_html = _card_en_html(card)
    return (
        f'<article class="{" ".join(classes)}" data-card-id="{_e(card.get("id", ""))}" '
        f'data-source="{_e(source_status)}" data-state="{_e(state)}"{stale_attr}>'
        '<div class="card-body">'
        '<div class="card-heading">'
        f'<div class="card-title-group"><h4>{_e(card.get("name_zh", ""))}</h4>{en_html}</div>'
        f'<div class="card-badges">{"".join(tags_html)}</div></div>'
        f'<div class="{val_cls}">{_e(display_val)}</div>'
        f"{facts_html}{pct_html}{meta_html}"
        "</div>"
        f"{explainer_html}"
        "</article>"
    )


def _render_chart_panel(chart_id: str, charts: Mapping) -> str:
    spec = charts.get(chart_id) or {}
    title = spec.get("title") or chart_id
    initial = _initial_chart_readout(spec)
    if initial is None:
        return (
            f'<figure class="chart-panel" data-chart-panel="{_e(chart_id)}">'
            f'<figcaption class="chart-title"><span>{_e(title)}</span></figcaption>'
            f'<div id="{_e(chart_id)}" class="plot plot-empty" data-chart-id="{_e(chart_id)}">暂无可绘制观测</div>'
            "</figure>"
        )
    layout = spec.get("layout") if isinstance(spec.get("layout"), Mapping) else {}
    mfc_meta = spec.get("mfc_meta") if isinstance(spec.get("mfc_meta"), Mapping) else {}
    raw_height = layout.get("height")
    chart_height = int(round(float(raw_height))) if _is_num(raw_height) and float(raw_height) > 0 else 310
    views = mfc_meta.get("views") if isinstance(mfc_meta.get("views"), (list, tuple)) else ()
    default_view = str(mfc_meta.get("default_view") or "")
    time_windows = mfc_meta.get("time_windows") if isinstance(mfc_meta.get("time_windows"), (list, tuple)) else ()
    default_window = str(mfc_meta.get("default_window") or "")
    controls_parts: list[str] = []
    if views:
        view_btns = "".join(
            f'<button type="button" data-chart-view="{_e(v.get("id", ""))}" '
            f'aria-pressed="{"true" if str(v.get("id", "")) == default_view else "false"}">'
            f'{_e(v.get("label", ""))}</button>'
            for v in views if isinstance(v, Mapping)
        )
        controls_parts.append(
            f'<div class="chart-segmented chart-views" role="group" aria-label="图表视图切换">{view_btns}</div>'
        )
    if time_windows:
        win_btns = "".join(
            f'<button type="button" data-chart-window="{_e(w.get("key", ""))}" '
            f'aria-pressed="{"true" if str(w.get("key", "")) == default_window else "false"}">'
            f'{_e(w.get("label", w.get("key", "")))}</button>'
            for w in time_windows if isinstance(w, Mapping)
        )
        controls_parts.append(
            f'<div class="chart-segmented chart-windows" role="group" aria-label="图表时间范围">{win_btns}</div>'
        )
    controls_html = (
        f'<div class="chart-controls" data-chart-controls="{_e(chart_id)}">{"".join(controls_parts)}</div>'
        if controls_parts else ""
    )
    panel_attrs = ""
    if views and default_view:
        panel_attrs += f' data-active-view="{_e(default_view)}"'
    if time_windows and default_window:
        panel_attrs += f' data-active-window="{_e(default_window)}"'
    x_label, total_pts, items = initial
    item_parts = []
    for color, name, val_text, note in items:
        name_html = f'<span class="inspector-name">{_e(name)}</span>' if name else ""
        note_html = f'<span class="inspector-note">{_e(note)}</span>' if note else ""
        item_parts.append(
            '<span class="inspector-item">'
            f'<span class="inspector-dot" style="background:{_e(color)}"></span>'
            f'{name_html}<span class="inspector-val">{_e(val_text)}</span>{note_html}'
            "</span>"
        )
    prev_disabled = " disabled" if total_pts <= 1 else ""
    return (
        f'<figure class="chart-panel" data-chart-panel="{_e(chart_id)}"{panel_attrs} tabindex="0">'
        f'<figcaption class="chart-title"><span>{_e(title)}</span></figcaption>'
        f'{controls_html}'
        f'<div class="chart-inspector" data-inspector-for="{_e(chart_id)}" '
        f'data-pinned-x="{_e(x_label)}" data-pinned-index="{total_pts - 1}" role="region" aria-label="图表精确读数与步进">'
        '<div class="inspector-readout" data-inspector-readout aria-live="polite">'
        f'<span class="inspector-x">{_e(x_label)}</span>'
        f'<span class="inspector-items">{"".join(item_parts)}</span>'
        "</div>"
        '<div class="inspector-controls">'
        f'<button type="button" class="inspector-btn" data-step="-1" aria-label="上一个观测点" title="上一个观测点（键盘 ←）"{prev_disabled}>◀</button>'
        '<button type="button" class="inspector-btn" data-step="1" aria-label="下一个观测点" title="下一个观测点（键盘 →）" disabled>▶</button>'
        '<button type="button" class="inspector-btn inspector-latest" data-step="latest" data-at-latest="true" aria-label="跳回最新观测点" title="跳回最新观测点" disabled>最新</button>'
        "</div>"
        "</div>"
        f'<div id="{_e(chart_id)}" class="plot" data-chart-id="{_e(chart_id)}" '
        f'data-chart-height="{chart_height}" style="height:{chart_height}px;"></div>'
        "</figure>"
    )


def _render_charts_grid(chart_ids: list[str] | tuple[str, ...], charts: Mapping, *, single: bool = False) -> str:
    if not chart_ids:
        return ""
    cls = "chart-grid is-single" if single or len(chart_ids) == 1 else "chart-grid"
    return f'<div class="{cls}">' + "".join(_render_chart_panel(cid, charts) for cid in chart_ids) + "</div>"


def _module_shell(
    mod_id: str, title: str, body: str, *, title_en: str = "", subtitle: str = "", extra_attrs: str = "",
    module_id: str | None = None, extra_class: str = "", head_badge_html: str = "",
) -> str:
    en_html = f'<span class="module-en">{_e(title_en)}</span>' if title_en else ""
    sub_html = f'<p class="module-subtitle">{_e(subtitle)}</p>' if subtitle else ""
    data_mid = module_id or mod_id
    cls = f"module {extra_class}".strip()
    badge_wrap = f'<div class="module-head-badges">{head_badge_html}</div>' if head_badge_html else ""
    return (
        f'<section class="{_e(cls)}" id="{_e(mod_id)}" data-module-id="{_e(data_mid)}" '
        f'data-module-title="{_e(title)}"{extra_attrs}>'
        f'<div class="module-head"><div class="module-head-main">'
        f'<div class="module-title-row"><h3>{_e(title)}</h3>{en_html}</div>'
        f"{sub_html}</div>{badge_wrap}</div>"
        f"{body}"
        "</section>"
    )


def _render_key_takeaway(module: Mapping) -> str:
    cards = module.get("cards") or ()
    summary = (module.get("data") or {}).get("summary_zh") or ""
    body_parts = []
    for card in cards:
        text = summary or card.get("explanation", {}).get("current") or card.get("display_value") or "—"
        body_parts.append(
            _render_card(
                card, wide=True, extra_class="takeaway-card",
                display_override=text, summary_style=True,
            )
        )
    return _module_shell(module["id"], module["title_zh"], "".join(body_parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="汇集宏观背景、美元融资三腿、五阶段传导链与去杠杆恢复证据的核心摘要")


def _render_fragility_chain(module: Mapping) -> str:
    cards = module.get("cards") or ()
    data = module.get("data") or {}
    stages = data.get("stages") or ()
    events = data.get("events") or ()
    state_known = data.get("state_known", True)

    parts = []
    if not state_known:
        parts.append('<div class="info-strip is-warn">部分关键阶段观测不足，当前传导链等级为在可评估信号范围内的阶段性读数。</div>')
    for card in cards:
        confirmed = (card.get("details") or {}).get("confirmed_stages") or ()
        disp = (f"{card.get('state_zh', '—')} · {len(confirmed)}/5 阶段确认"
                if card.get("state") != "unavailable" else "暂不可用")
        extra = () if state_known else (("存在未评估项", "is-warn"),)
        parts.append(_render_card(card, wide=True, display_override=disp, extra_tags=extra))

    stage_items = []
    panel_groups = []
    total_signal_count = 0
    for st in stages:
        st_idx = int(st.get("index", 0))
        status = str(st.get("status") or "unavailable")
        status_zh = str(st.get("status_zh") or _STATE_ZH.get(status, "—"))
        tone = _STAGE_TONE.get(status, "gray")
        hard_list = st.get("hard_triggers") or ()
        hard_on = [h for h in hard_list if h.get("state") == "on"]
        hard_tag = '<span class="micro-tag is-hard">硬触发</span>' if hard_on else ""
        exp = st.get("explanation") or {}
        all_signals = (*hard_list, *(st.get("signals") or ()))
        sig_count = len(all_signals)
        total_signal_count += sig_count
        on_count = int(st.get("on_count", 0))
        eval_count = int(st.get("evaluable_count", 0))
        count_text = f"{on_count}/{eval_count} 项触发"

        signals_li = []
        wide_cards_li = []
        for idx_sig, sig in enumerate(all_signals):
            is_hard = idx_sig < len(hard_list)
            s_state = str(sig.get("state") or "unavailable")
            s_tone = _SIGNAL_TONE.get(s_state, "gray")
            s_state_zh = str(sig.get("state_zh") or _STATE_ZH.get(s_state, "—"))
            prefix = "【硬触发】" if is_hard else ""
            obs_date = sig.get("observation_date")
            obs_str = f" · 观测日 {obs_date}" if obs_date else ""
            sig_en = str(sig.get("name_en") or "").strip()
            sig_en_html = f'<span class="sig-en"> · {_e(sig_en)}</span>' if sig_en else ""
            lag_html = _lag_badge(sig)
            signals_li.append(
                f'<li class="tone-{s_tone}">'
                f'<div class="sig-row"><span class="sig-name">{_e(prefix + str(sig.get("name_zh", "")))}{sig_en_html}</span>'
                f'<span class="sig-state">{_e(s_state_zh)}</span></div>'
                f'<div class="sig-reason">{_e(sig.get("reason", ""))}{_e(obs_str)} {lag_html}</div>'
                "</li>"
            )

            hard_pill = '<span class="micro-tag is-hard">硬触发</span>' if is_hard else ""
            wide_en_html = f'<div class="chain-sig-en">{_e(sig_en)}</div>' if sig_en else ""
            meta_left = f'<span class="chain-sig-date">观测日 {_e(obs_date)}</span>' if obs_date else '<span class="chain-sig-date">观测日 —</span>'
            wide_cls = ["chain-signal-card", f"tone-{s_tone}"]
            if s_state == "on":
                wide_cls.append("is-on")
            if is_hard:
                wide_cls.append("is-hard")
            wide_cards_li.append(
                f'<li class="{" ".join(wide_cls)}">'
                '<div class="chain-sig-head">'
                '<div class="chain-sig-titles">'
                f'<div class="chain-sig-name-row">{hard_pill}<span class="chain-sig-name">{_e(sig.get("name_zh", ""))}</span></div>'
                f"{wide_en_html}"
                "</div>"
                f'<span class="badge chain-sig-badge">{_e(s_state_zh)}</span>'
                "</div>"
                f'<div class="chain-sig-reason">{_e(sig.get("reason", ""))}</div>'
                f'<div class="chain-sig-meta">{meta_left}{lag_html}</div>'
                "</li>"
            )

        detail_html = (
            '<details class="stage-detail"><summary>子信号明细</summary>'
            f'<ul class="stage-signals">{"".join(signals_li)}</ul></details>'
            if signals_li else ""
        )
        st_name_zh = str(st.get("name_zh") or "")
        st_en = str(st.get("name_en") or "").strip()
        st_en_html = f'<div class="stage-en">{_e(st_en)}</div>' if st_en else ""
        cue_default = f"查看明细（{sig_count} 项）" if sig_count else "暂无明细"
        foot_html = (
            f'<div class="stage-card-foot chain-desktop-only" aria-hidden="true">'
            f'<span class="stage-foot-text" data-stage-cue data-cue-default="{_e(cue_default)}">{_e(cue_default)}</span>'
            '<span class="stage-foot-caret">▾</span>'
            "</div>"
        )
        stage_items.append(
            f'<li class="stage-card tone-{tone}" data-stage-index="{st_idx}" data-stage-tone="{tone}">'
            '<div class="stage-main">'
            f'<div class="stage-top"><span class="stage-idx">阶段 {st_idx}</span>'
            f'<span class="badge">{_e(status_zh)}</span></div>'
            f'<div class="stage-name">{_e(st_name_zh)}</div>'
            f"{st_en_html}"
            f'<div class="stage-counts"><span>{_e(count_text)}</span>{hard_tag}</div>'
            "</div>"
            f'{_explainer_block(exp.get("what", ""), exp.get("current", ""), tone)}'
            f"{foot_html}"
            f"{detail_html}"
            "</li>"
        )

        if sig_count <= 2:
            grid_cols = max(1, sig_count)
        elif sig_count == 4:
            grid_cols = 4
        else:
            grid_cols = 3
        grid_html = (
            f'<ul class="chain-signal-grid" data-cols="{grid_cols}">{"".join(wide_cards_li)}</ul>'
            if wide_cards_li else '<p class="chain-sig-empty">该阶段暂无可展示子信号明细。</p>'
        )
        group_en_html = f'<span class="chain-group-en">{_e(st_en)}</span>' if st_en else ""
        panel_groups.append(
            f'<div class="chain-stage-group tone-{tone}" data-chain-pane="{st_idx}" '
            f'data-stage-tone="{tone}" data-stage-name="{_e(st_name_zh)}" data-stage-en="{_e(st_en)}" '
            f'data-stage-status-zh="{_e(status_zh)}" data-stage-count="{_e(count_text)}" '
            f'data-stage-hard-on="{"true" if hard_on else "false"}">'
            '<div class="chain-group-head">'
            '<div class="chain-group-title">'
            '<span class="chain-group-dot" aria-hidden="true"></span>'
            f'<span class="chain-group-idx">阶段 {st_idx}</span>'
            '<span class="chain-group-sep" aria-hidden="true">·</span>'
            f'<strong class="chain-group-name">{_e(st_name_zh)}</strong>'
            f"{group_en_html}"
            "</div>"
            '<div class="chain-group-meta">'
            f'<span class="badge">{_e(status_zh)}</span>'
            f'<span class="chain-group-count">{_e(count_text)}</span>'
            f"{hard_tag}"
            "</div>"
            "</div>"
            f"{grid_html}"
            "</div>"
        )

    head_toggle_html = ""
    if stage_items:
        parts.append(f'<ol class="chain-steps">{"".join(stage_items)}</ol>')
        parts.append(
            '<div id="chain-detail-panel" class="chain-detail-panel chain-desktop-only" '
            'data-panel-mode="closed" role="region" aria-label="传导链阶段子信号明细" hidden>'
            '<div class="chain-panel-head">'
            '<div class="chain-panel-title-wrap" data-chain-head-single>'
            '<span class="chain-panel-idx" data-panel-idx></span>'
            '<span class="chain-panel-sep" aria-hidden="true">·</span>'
            '<strong class="chain-panel-name" data-panel-name></strong>'
            '<span class="chain-panel-en" data-panel-en></span>'
            '<span class="badge" data-panel-badge></span>'
            '<span class="chain-panel-count" data-panel-count></span>'
            '<span class="micro-tag is-hard" data-panel-hard hidden>硬触发</span>'
            "</div>"
            '<div class="chain-panel-title-wrap" data-chain-head-all hidden>'
            '<strong class="chain-panel-name">全部 5 阶段子信号明细</strong>'
            '<span class="chain-panel-en">All 5 Stages · Signal Breakdown</span>'
            f'<span class="chain-panel-count">共 {len(stage_items)} 个阶段 · {total_signal_count} 项观测信号</span>'
            "</div>"
            '<div class="chain-panel-actions">'
            '<button type="button" class="chain-panel-btn" data-chain-action="expand-all">展开全部</button>'
            '<button type="button" class="chain-panel-btn is-close" data-chain-action="close">收起 ×</button>'
            "</div>"
            "</div>"
            f'<div class="chain-panel-body">{"".join(panel_groups)}</div>'
            "</div>"
        )
        head_toggle_html = (
            '<button type="button" id="chain-expand-all" class="chain-toggle-btn chain-desktop-only" '
            'data-chain-expand-all aria-expanded="false" aria-controls="chain-detail-panel">'
            '<span class="chain-toggle-label" data-chain-expand-label>展开全部明细</span>'
            '<span class="chain-toggle-caret" aria-hidden="true">▾</span>'
            "</button>"
        )

    if events:
        rows = []
        for ev in reversed(events):
            changes = ev.get("changes") or {}
            desc = "；".join(
                f"{_CHAIN_KEY_ZH.get(k, k)}：{_STATE_ZH.get(v.get('from'), v.get('from', '—'))} → {_STATE_ZH.get(v.get('to'), v.get('to', '—'))}"
                for k, v in changes.items() if isinstance(v, Mapping)
            )
            rows.append(
                "<tr>"
                + _td("记录日期", _e(ev.get("date", "—")))
                + _td("变更内容", _e(desc or "无变更记录"))
                + "</tr>"
            )
        log_body = (
            '<div class="table-wrap"><table class="table"><thead><tr><th>记录日期</th><th>阶段与等级迁移</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        log_body = '<p class="module-subtitle">暂无已记录的传导链历史阶段变更日志（持续运行生产构建后自动累积）。</p>'
    parts.append(f'<details class="disclosure"><summary>传导链阶段变更日志（{len(events)} 条）</summary>{log_body}</details>')

    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="按「背景 → 回购承压 → 准备金稀缺 → 跨资产传导 → 放大器触发」五步追踪压力演进",
                         head_badge_html=head_toggle_html)


def _render_fsi(module: Mapping, charts: Mapping) -> str:
    cards = module.get("cards") or ()
    body = "".join(_render_card(c, wide=True) for c in cards) + _render_charts_grid(module.get("chart_ids") or (), charts)
    return _module_shell(module["id"], module["title_zh"], body,
                         title_en=str(module.get("title_en") or ""),
                         subtitle="综合衡量回购利差、银行间融资与成交尾端离散程度，警戒阈值分别为 60 / 80 / 95")


def _render_recent_changes(module: Mapping) -> str:
    cards = list(module.get("cards") or ())
    recent = (module.get("data") or {}).get("recent") or {}
    transitions = recent.get("transitions") or ()
    chain_msg = recent.get("chain_message") or "正在累积历史对比样本"
    chain_snap = recent.get("chain_snapshot_date")
    chain_changes = recent.get("chain_changes") or {}
    comp_date = recent.get("comparison_date")

    parts = []
    if cards:
        summary_card, unusual_cards = cards[0], cards[1:]
        parts.append(_render_card(summary_card, wide=True))
    else:
        unusual_cards = []

    # 5-10 天链条阶段对比提示
    snap_label = f"（对比基准日：{chain_snap}）" if chain_snap else ""
    change_tags = ""
    if isinstance(chain_changes, Mapping) and chain_changes:
        change_tags = " " + " ".join(
            f'<span class="micro-tag is-warn">{_e(_CHAIN_KEY_ZH.get(k, k))}：'
            f'{_e(_STATE_ZH.get(v[0], v[0]))} → {_e(_STATE_ZH.get(v[1], v[1]))}</span>'
            for k, v in chain_changes.items() if isinstance(v, (list, tuple)) and len(v) == 2
        )
    parts.append(
        f'<div class="info-strip" style="margin-top:12px">'
        f'<span><strong>5–10 天传导链阶段对比：</strong>{_e(chain_msg)}{_e(snap_label)}</span>'
        f'<div>{change_tags}</div></div>'
    )

    # 7 天前状态迁移表
    comp_txt = f"（对比 {comp_date}）" if comp_date else ""
    parts.append(f'<h4 class="sub-group-title">7 天前状态等级迁移{_e(comp_txt)}</h4>')
    if transitions:
        rows = []
        for tr in transitions:
            frm = str(tr.get("from_state") or "unavailable")
            to = str(tr.get("to_state") or "unavailable")
            prev_d = tr.get("previous_observation_date") or "—"
            curr_d = tr.get("observation_date") or "—"
            tr_en = str(tr.get("name_en") or "").strip()
            tr_id = str(tr.get("id") or "")
            display_en, full_en = _short_en(tr_id, tr_en)
            ident = (
                f"{display_en} · {tr_id}"
                if display_en and tr_id and tr_id.lower() not in display_en.lower()
                else (display_en or tr_id)
            )
            title_attr = f' title="{_e(full_en)}"' if full_en and display_en != full_en else ""
            rows.append(
                "<tr>"
                + _td("指标", f'<span class="td-title">{_e(tr.get("name_zh", tr_id))}</span><span class="identity"{title_attr}>{_e(ident)}</span>')
                + _td("7 天前", _badge(_STATE_ZH.get(frm, frm), _STATE_TONE.get(frm, "gray")))
                + _td("当前", _badge(_STATE_ZH.get(to, to), _STATE_TONE.get(to, "gray")))
                + _td("观测日变化", f"{_e(prev_d)} → {_e(curr_d)}")
                + _td("依据", _e(tr.get("reason", "—")))
                + "</tr>"
            )
        parts.append(
            '<div class="table-wrap"><table class="table">'
            '<thead><tr><th>指标名称</th><th>7 天前状态</th><th>当前状态</th><th>观测日变化</th><th>判断依据</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        parts.append('<p class="module-subtitle">过去 7 天内未监测到核心指标状态等级迁移。</p>')

    # 1 周显著异动卡
    if unusual_cards:
        parts.append(f'<h4 class="sub-group-title">1 周显著异动指标（|z| ≥ 1.5，共 {len(unusual_cards)} 项）</h4>')
        cols = "grid grid-2" if len(unusual_cards) == 2 else "grid grid-3" if len(unusual_cards) == 3 else "grid"
        parts.append(f'<div class="{cols}">' + "".join(_render_card(c) for c in unusual_cards) + "</div>")

    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="自动对照 7 天前状态快照，捕捉状态跃迁与 1 周标准分绝对值超过 1.5 的显著波动")


def _render_lpi(module: Mapping, charts: Mapping) -> str:
    cards = module.get("cards") or ()
    data = module.get("data") or {}
    stale = bool(data.get("stale"))
    common_week = data.get("common_as_of_week") or "—"
    factor_dates = data.get("factor_observation_dates") or {}
    band_zh = data.get("band_zh") or "不可用"

    parts = []
    if stale:
        parts.append('<div class="info-strip is-warn">流动性压力指数（LPI）底层共同观测周已超过鲜度门槛，整卡已灰显，暂不作宏观背景研判。</div>')
    for card in cards:
        tags = (("过期 · 暂不研判", "is-warn"),) if stale else ((f"共同观测周 {common_week}", "is-accent"), (f"分档：{band_zh}", ""))
        parts.append(_render_card(card, wide=True, extra_tags=tags, stale_override=stale))

    if isinstance(factor_dates, Mapping) and factor_dates:
        f_items = [
            f'<div class="factor-date-item"><span>{_e(_FACTOR_ZH.get(k, k))}</span>'
            f'<strong>{_e(v or "暂无观测")}</strong></div>'
            for k, v in factor_dates.items()
        ]
        parts.append(f'<div class="factor-dates">{"".join(f_items)}</div>')

    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle=f"四因子周频合成宏观背景指数（当前共同观测周：{common_week}）")


def _render_tail_returns(module: Mapping) -> str:
    cards = module.get("cards") or ()
    data = module.get("data") or {}
    table = data.get("table") or ()
    open_attr = "" if data.get("collapsed", True) else " open"

    parts = ["".join(_render_card(c, wide=True) for c in cards)]
    if table:
        rows = []
        for row in table:
            med = _signed(row.get("median_return_percent"), "%", 2) if _is_num(row.get("median_return_percent")) else "—"
            dd5 = _pct(row.get("drawdown_over_5_percent_frequency"))
            dd10 = _pct(row.get("drawdown_over_10_percent_frequency"))
            rows.append(
                "<tr>"
                + _td("LPI 分档", f'<strong>{_e(row.get("band_zh", "—"))}</strong>')
                + _td("持有窗口", f'{int(row.get("horizon_weeks", 0))} 周', cls="num")
                + _td("历史样本数", str(int(row.get("sample_count", 0))), cls="num")
                + _td("标普中位收益", _e(med), cls="num")
                + _td("回撤超 5% 频率", _e(dd5), cls="num")
                + _td("回撤超 10% 频率", _e(dd10), cls="num")
                + "</tr>"
            )
        tbl = (
            '<div class="table-wrap"><table class="table">'
            '<thead><tr><th>LPI 压力分档</th><th class="num">观察窗口</th><th class="num">历史样本</th>'
            '<th class="num">标普中位收益</th><th class="num">回撤超 5% 频率</th><th class="num">回撤超 10% 频率</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        tbl = '<p class="module-subtitle">暂无可展示的历史条件收益统计样本。</p>'
    parts.append(f'<details class="disclosure"{open_attr}><summary>查看历史条件尾部收益统计表（按 LPI 压力分档）</summary>{tbl}</details>')
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="仅作历史统计分布参考，用于理解不同宏观流动性压力分档下美股随后收益与回撤特征")


def _render_funding_pressure(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    data = module.get("data") or {}
    active_count = int(data.get("active_count", 0))
    incomplete = bool(data.get("incomplete_data"))
    tx_zh = data.get("transmission_zh") or "财政部账户吸收资金，可能使银行准备金减少，并推高隔夜融资相对准备金的成本。"
    by_id = {c.get("id"): c for c in cards}

    parts = []
    if incomplete:
        parts.append('<div class="info-strip is-warn">检测到部分融资腿上游观测缺失，其余两条腿及整页保持独立运行与有效展示。</div>')

    headline = by_id.get("funding_resonance")
    if headline:
        extra = (("部分腿缺失", "is-warn"),) if incomplete else (("三腿共振监测", "is-accent"),)
        parts.append(_render_card(headline, wide=True, display_override=f"{active_count}/3 条腿触发", extra_tags=extra))

    # 3 节点因果传导链视觉条
    tx_nodes = (
        ("tga_pressure", "财政部 TGA 抽水", "发债与缴税推高 TGA"),
        ("reserves_pressure", "银行准备金变薄", "准备金跌向稀缺边界"),
        ("funding_price", "隔夜融资升破 IORB", "剔除日历噪声后持续偏紧"),
    )
    tx_parts = []
    for idx, (cid, label, sub) in enumerate(tx_nodes):
        card = by_id.get(cid) or {}
        tone = "gray" if card.get("source_status") in {"cached", "stale", "unavailable"} else _tone(card.get("color"))
        st_lbl = card.get("leg_status_zh") or card.get("state_zh") or "—"
        tx_parts.append(
            f'<div class="tx-node tone-{tone}">'
            '<span class="tx-dot"></span>'
            f'<div style="min-width:0;flex:1"><div class="tx-title">{_e(label)}</div>'
            f'<div class="tx-sub">{_e(sub)} · {_e(st_lbl)}</div></div>'
            "</div>"
        )
        if idx < 2:
            tx_parts.append('<div class="tx-arrow" aria-hidden="true">→</div>')
    parts.append(f'<div class="transmission-bar" aria-label="美元融资压力因果传导链">{"".join(tx_parts)}</div>')

    # 3 张策略腿卡片
    legs = [by_id[cid] for cid in ("funding_price", "reserves_pressure", "tga_pressure") if cid in by_id]
    other = [c for c in cards if c.get("id") not in {"funding_resonance", "funding_price", "reserves_pressure", "tga_pressure"}]
    if legs:
        parts.append('<div class="grid grid-3">' + "".join(_render_card(c) for c in legs) + "</div>")
    if other:
        parts.append('<div class="grid" style="margin-top:12px">' + "".join(_render_card(c) for c in other) + "</div>")

    # 共享 3M / 6M / 1Y / 3Y / 全量 分段切换按钮 + 3 张垂直对齐联动 Plotly 图
    range_buttons = "".join(
        f'<button type="button" data-range="{key}" aria-pressed="{"true" if key == "6M" else "false"}">{label}</button>'
        for key, label in (("3M", "3M"), ("6M", "6M"), ("1Y", "1Y"), ("3Y", "3Y"), ("ALL", "全量"))
    )
    parts.append(
        '<div class="toolbar">'
        '<div><span class="toolbar-label">三腿共享时间轴联动视图</span>'
        '<span class="toolbar-hint">切换窗口、点击图表或按 ◀/▶ 步进，三张图表自动同步对齐（周频图自动吸附不晚于目标日的真实观测日）</span></div>'
        f'<div class="segmented" role="group" aria-label="三腿图表时间范围">{range_buttons}</div>'
        "</div>"
    )
    chart_ids = module.get("chart_ids") or ()
    parts.append('<div class="funding-stack">' + "".join(_render_chart_panel(cid, charts) for cid in chart_ids) + "</div>")
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle=tx_zh, extra_attrs=' data-funding-range="6M"')


def _render_split_single(module: Mapping, charts: Mapping, subtitle: str) -> str:
    cards = module.get("cards") or ()
    chart_ids = module.get("chart_ids") or ()
    left = "".join(_render_card(c, wide=True) for c in cards)
    right = "".join(_render_chart_panel(cid, charts) for cid in chart_ids)
    body = f'<div class="split-layout"><div>{left}</div><div>{right}</div></div>'
    return _module_shell(module["id"], module["title_zh"], body,
                         title_en=str(module.get("title_en") or ""), subtitle=subtitle)


def _render_funding_locus(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    by_id = {c.get("id"): c for c in cards}
    locus = (module.get("data") or {}).get("locus")

    # 1. 核心研判置顶（4 卡）
    core_html = []
    if "funding_locus" in by_id:
        c = by_id["funding_locus"]
        disp = _LOCUS_ZH.get(locus, c.get("reason") or c.get("display_value") or "—")
        core_html.append(_render_card(c, display_override=disp))
    for cid in ("secured_median", "repo_tail", "active_backstops"):
        if cid in by_id:
            core_html.append(_render_card(by_id[cid]))

    parts = ['<div class="grid">' + "".join(core_html) + "</div>"]
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))

    # 2. 分组明细
    used = {"funding_locus", "secured_median", "repo_tail", "active_backstops"}
    for title, ids, secondary in (
        ("五类隔夜融资利率减准备金利率（IORB）", _FUNDING_RATES, False),
        ("五类隔夜融资市场成交量", _FUNDING_VOLUMES, True),
        ("官方流动性兜底工具明细", _BACKSTOP_IDS, False),
    ):
        group = [by_id[cid] for cid in ids if cid in by_id]
        used.update(ids)
        if group:
            cls = "sub-group-title is-secondary" if secondary else "sub-group-title"
            parts.append(f'<h4 class="{cls}">{_e(title)}</h4>')
            parts.append('<div class="grid grid-5">' + "".join(_render_card(c) for c in group) + "</div>")

    remaining = [c for c in cards if c.get("id") not in used]
    if remaining:
        parts.append('<div class="grid" style="margin-top:12px">' + "".join(_render_card(c) for c in remaining) + "</div>")

    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="区分有担保回购挤压与无抵押银行间融资紧张，并跟踪联储常备兜底工具使用强度")


def _render_balance_sheet(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    by_id = {c.get("id"): c for c in cards}
    top = [by_id[cid] for cid in ("net_liquidity", "RMP") if cid in by_id]
    rest = [c for c in cards if c.get("id") not in {"net_liquidity", "RMP"}]
    chart_ids = list(module.get("chart_ids") or ())

    parts = []
    if top:
        parts.append('<div class="grid grid-2">' + "".join(_render_card(c, wide=True) for c in top) + "</div>")
    if len(chart_ids) >= 2:
        parts.append(_render_charts_grid(chart_ids[:2], charts))
        if len(chart_ids) > 2:
            parts.append(_render_charts_grid(chart_ids[2:], charts, single=len(chart_ids) == 3))
    else:
        parts.append(_render_charts_grid(chart_ids, charts))
    if rest:
        parts.append('<h4 class="sub-group-title is-secondary">联储资产与负债分项余额</h4>')
        parts.append('<div class="grid grid-3">' + "".join(_render_card(c) for c in rest) + "</div>")
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="跟踪联储总资产、TGA 与 ON RRP 共同决定的净流动性及短期国库券持有节奏")


def _render_credit(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    oas_set = set((module.get("data") or {}).get("oas_ids") or ())
    yield_ids = set((module.get("data") or {}).get("effective_yield_ids") or ())
    core = [c for c in cards if c.get("id") not in oas_set | yield_ids]
    oas = [c for c in cards if c.get("id") in oas_set]
    chart_ids = [id for id in module.get("chart_ids", ()) if id != "credit-effective-yields"]

    parts = []
    if core:
        parts.append('<h4 class="sub-group-title">信用分化与金融条件指数</h4>')
        parts.append('<div class="grid">' + "".join(_render_card(c) for c in core) + "</div>")
    if len(chart_ids) >= 2:
        parts.append(_render_charts_grid(chart_ids[:2], charts))
        if len(chart_ids) > 2:
            parts.append(_render_charts_grid(chart_ids[2:], charts, single=len(chart_ids) == 3))
    else:
        parts.append(_render_charts_grid(chart_ids, charts))
    if oas:
        parts.append('<h4 class="sub-group-title is-secondary">各信用评级期权调整利差（OAS）明细</h4>')
        parts.append('<div class="grid">' + "".join(_render_card(c) for c in oas) + "</div>")
    if yield_ids:
        parts.append('<h4 class="sub-group-title">企业绝对融资成本（有效收益率）</h4>')
        parts.append('<div class="grid grid-3">' + "".join(_render_card(c) for c in cards if c["id"] in yield_ids) + "</div>")
        parts.append(_render_charts_grid(["credit-effective-yields"], charts, single=True))
        parts.append('<p class="info-strip">信用利差衡量企业比基准利率多付多少。即使利差还在观察线内，'
                     '较高的基准利率仍会推高融资成本。有效收益率反映按当前市场价格再融资的大致年利息负担。</p>')
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="监测信用债利差分层扩张、短端商业票据压力及联储综合金融条件")


def _yc_bp(value: Any) -> str:
    if not _is_num(value):
        return "—"
    return _signed(value, " bp", 2)


def _yc_anchor_href(alert: Mapping) -> str:
    raw = str(alert.get("anchor_href") or "#rates").strip()
    if raw.startswith("#") and len(raw) > 1 and all(ch.isalnum() or ch in "-_" for ch in raw[1:]):
        return raw
    return "#rates"


def _yc_tag_spec(alert: Mapping) -> tuple[str, str] | None:
    status = str(alert.get("status") or "").strip()
    if not status or status == "unavailable":
        return None
    label = str(alert.get("status_label_zh") or "").strip()
    tone = _tone(alert.get("tone"))
    if status == "normal":
        return (label or "正斜率正常", "is-accent")
    if status == "near_inversion":
        return (label or "贴近倒挂", "is-warn")
    if status == "post_inversion_watch":
        return (label or "刚解倒挂观察期", "is-orange")
    if status == "inverted":
        return (label or "倒挂中", "is-hard" if tone == "red" else "is-orange")
    return None


def _yc_card_facts(alert: Mapping) -> tuple[str, ...]:
    status = str(alert.get("status") or "").strip()
    if not status or status == "unavailable":
        return ()
    facts: list[str] = []
    if status == "inverted":
        days = int(alert.get("consecutive_inverted_days") or 0)
        facts.append(f"已连续倒挂 {days} 个交易日")
        if _is_num(alert.get("trough_bp")):
            facts.append(f"本轮最低 {_yc_bp(alert['trough_bp'])}")
    elif status == "post_inversion_watch":
        since = alert.get("days_since_uninversion")
        window = int(alert.get("post_inversion_window_days") or 60)
        dur = int(alert.get("last_inversion_duration_days") or 0)
        if _is_num(since):
            facts.append(f"解倒挂已过 {int(since)}/{window} 个交易日")
        if dur > 0:
            facts.append(f"上轮倒挂 {dur} 个交易日")
    elif status == "near_inversion":
        near_bp = alert.get("near_threshold_bp")
        near_txt = f"{float(near_bp):g}" if _is_num(near_bp) else "15"
        facts.append(f"距 0 bp 倒挂线不足 {near_txt} bp")
    confirm = str(alert.get("t10y3m_confirm_label_zh") or "").strip()
    if confirm:
        facts.append(confirm)
    if _is_num(alert.get("dgs10_pct")) and _is_num(alert.get("dgs2_pct")):
        facts.append(f"10Y {float(alert['dgs10_pct']):.2f}% / 2Y {float(alert['dgs2_pct']):.2f}%")
    return tuple(facts)


def _render_yield_curve_overview_banner(alert: Mapping | None) -> str:
    if not isinstance(alert, Mapping) or not alert.get("show_overview_banner"):
        return ""
    status = str(alert.get("status") or "").strip()
    if not status or status in {"normal", "unavailable"}:
        return ""
    tone = _tone(alert.get("tone"))
    label = str(alert.get("status_label_zh") or "曲线提醒").strip()
    spread_txt = _yc_bp(alert.get("spread_bp"))
    confirm = str(alert.get("t10y3m_confirm_label_zh") or "").strip()
    href = _yc_anchor_href(alert)

    if status == "inverted":
        days = int(alert.get("consecutive_inverted_days") or 0)
        summary = f"已连续倒挂 {days} 个交易日"
        if _is_num(alert.get("trough_bp")):
            summary += f" · 本轮最低 {_yc_bp(alert['trough_bp'])}"
    elif status == "post_inversion_watch":
        since = int(alert.get("days_since_uninversion") or 0)
        dur = int(alert.get("last_inversion_duration_days") or 0)
        summary = f"解倒挂第 {since} 个交易日（上轮倒挂 {dur} 日，留意牛陡滞后风险）"
    elif status == "near_inversion":
        near_bp = alert.get("near_threshold_bp")
        near_txt = f"{float(near_bp):g}" if _is_num(near_bp) else "15"
        summary = f"距 0 bp 倒挂线不足 {near_txt} bp，尚未倒挂"
    else:
        summary = str(alert.get("detail_zh") or "").strip()

    confirm_html = f'<span class="yc-banner-confirm">{_e(confirm)}</span>' if confirm else ""
    return (
        f'<aside class="yc-overview-banner tone-{tone}" id="yield-curve-overview-banner" '
        f'data-yc-surface="overview" data-yc-status="{_e(status)}" role="note" '
        'aria-label="2Y-10Y 收益率曲线宏观背景提醒">'
        '<div class="yc-banner-main">'
        f'<span class="badge tone-{tone}">{_e(label)}</span>'
        '<span class="yc-banner-title">2Y-10Y 收益率曲线</span>'
        f'<strong class="yc-banner-num tabular">{_e(spread_txt)}</strong>'
        f'<span class="yc-banner-summary">{_e(summary)}</span>'
        f'{confirm_html}'
        '<span class="micro-tag">慢变量背景 · 不计分</span>'
        '</div>'
        f'<a class="yc-jump-link" href="{_e(href)}" data-smooth-jump>查看利率曲线 →</a>'
        '</aside>'
    )


def _render_yield_curve_backdrop(alert: Mapping | None) -> str:
    if not isinstance(alert, Mapping) or not alert.get("status"):
        return ""
    status = str(alert.get("status") or "unavailable").strip()
    tone = _tone(alert.get("tone"))
    label = str(alert.get("status_label_zh") or "数据不可用").strip()
    is_alert = status in {"near_inversion", "post_inversion_watch", "inverted"}
    is_stale = bool(alert.get("is_stale"))
    href = _yc_anchor_href(alert)

    spread_raw = alert.get("spread_bp")
    if _is_num(spread_raw):
        spread_txt = f"{_yc_bp(spread_raw)}（已过期）" if is_stale else _yc_bp(spread_raw)
    else:
        spread_txt = "—"

    confirm = str(alert.get("t10y3m_confirm_label_zh") or "").strip()
    t10y3m_bp = alert.get("t10y3m_bp")
    if confirm and _is_num(t10y3m_bp):
        confirm_full = f"{confirm}（{_yc_bp(t10y3m_bp)}）"
    else:
        confirm_full = confirm

    detail = str(alert.get("detail_zh") or "").strip()
    as_of = str(alert.get("as_of") or "").strip()

    if not is_alert:
        confirm_chip = f'<span class="yc-fact-chip">{_e(confirm_full)}</span>' if confirm_full else ""
        as_of_chip = f'<span class="yc-asof tabular">观测日 {_e(as_of)}</span>' if as_of else ""
        detail_html = f'<p class="yc-detail">{_e(detail)}</p>' if detail else ""
        return (
            f'<aside class="yc-backdrop is-calm tone-{tone}" id="yield-curve-backdrop" '
            f'data-yc-surface="backdrop" data-yc-status="{_e(status)}" '
            'aria-label="2Y-10Y 收益率曲线背景监测">'
            '<div class="yc-backdrop-main">'
            '<div class="yc-backdrop-top">'
            '<span class="yc-title-wrap">'
            '<span class="yc-dot" aria-hidden="true"></span>'
            '<strong class="yc-title">2Y-10Y 收益率曲线背景监测</strong>'
            '<span class="yc-en">2Y–10Y Yield Curve</span>'
            '</span>'
            '<span class="yc-inline-chips">'
            f'<span class="yc-metric-pill tabular">{_e(spread_txt)}</span>'
            f'<span class="badge tone-{tone}">{_e(label)}</span>'
            f'{confirm_chip}'
            f'{as_of_chip}'
            '<span class="micro-tag">慢变量背景 · 不计分</span>'
            '</span>'
            '</div>'
            f'{detail_html}'
            '</div>'
            f'<a class="yc-jump-link" href="{_e(href)}" data-smooth-jump>查看利率曲线 →</a>'
            '</aside>'
        )

    fact_chips: list[str] = [f'<span class="yc-fact-chip is-primary tabular">2Y-10Y {_e(spread_txt)}</span>']
    if status == "inverted":
        days = int(alert.get("consecutive_inverted_days") or 0)
        fact_chips.append(f'<span class="yc-fact-chip tabular">已连续倒挂 {days} 个交易日</span>')
        if _is_num(alert.get("trough_bp")):
            trough_d = str(alert.get("trough_date") or "").strip()
            trough_suffix = f"（{trough_d}）" if trough_d else ""
            fact_chips.append(f'<span class="yc-fact-chip tabular">本轮最低 {_e(_yc_bp(alert["trough_bp"]))}{_e(trough_suffix)}</span>')
    elif status == "post_inversion_watch":
        since = alert.get("days_since_uninversion")
        window = int(alert.get("post_inversion_window_days") or 60)
        dur = int(alert.get("last_inversion_duration_days") or 0)
        if _is_num(since):
            fact_chips.append(f'<span class="yc-fact-chip tabular">解倒挂已过 {int(since)} / {window} 个交易日</span>')
        if dur > 0:
            fact_chips.append(f'<span class="yc-fact-chip tabular">上轮倒挂 {dur} 个交易日</span>')
        fact_chips.append('<span class="yc-fact-chip">历史牛陡滞后风险提示</span>')
    elif status == "near_inversion":
        near_bp = alert.get("near_threshold_bp")
        near_txt = f"{float(near_bp):g}" if _is_num(near_bp) else "15"
        fact_chips.append(f'<span class="yc-fact-chip tabular">距 0 bp 倒挂线不足 {near_txt} bp</span>')

    if confirm_full:
        fact_chips.append(f'<span class="yc-fact-chip">{_e(confirm_full)}</span>')
    if _is_num(alert.get("dgs10_pct")) and _is_num(alert.get("dgs2_pct")):
        fact_chips.append(
            f'<span class="yc-fact-chip tabular">10Y {float(alert["dgs10_pct"]):.2f}% / 2Y {float(alert["dgs2_pct"]):.2f}%</span>'
        )
    if as_of:
        fact_chips.append(f'<span class="yc-asof tabular">观测日 {_e(as_of)}</span>')

    detail_html = f'<p class="yc-detail">{_e(detail)}</p>' if detail else ""
    return (
        f'<aside class="yc-backdrop is-alert tone-{tone}" id="yield-curve-backdrop" '
        f'data-yc-surface="backdrop" data-yc-status="{_e(status)}" '
        'aria-label="2Y-10Y 收益率曲线背景监测">'
        '<div class="yc-backdrop-head">'
        '<div class="yc-title-wrap">'
        '<span class="yc-dot" aria-hidden="true"></span>'
        '<strong class="yc-title">2Y-10Y 收益率曲线背景监测</strong>'
        '<span class="yc-en">2Y–10Y Yield Curve</span>'
        f'<span class="badge tone-{tone}">{_e(label)}</span>'
        '<span class="micro-tag">慢变量背景 · 不计分</span>'
        '</div>'
        f'<a class="yc-jump-link" href="{_e(href)}" data-smooth-jump>查看利率曲线 →</a>'
        '</div>'
        f'<div class="yc-facts">{"".join(fact_chips)}</div>'
        f'{detail_html}'
        '</aside>'
    )


def _render_rates(module: Mapping, charts: Mapping, yield_curve_alert: Mapping | None = None) -> str:
    cards = list(module.get("cards") or ())
    ref_ids = {"DGS10_VOL", "DGS2_VOL", "DTWEXBGS", "TASACBW027SBOG"}
    primary = [c for c in cards if c.get("id") not in ref_ids]
    secondary = [c for c in cards if c.get("id") in ref_ids]
    parts = []
    if primary:
        parts.append('<h4 class="sub-group-title">美债曲线、实际利率与期限溢价</h4>')
        rendered_primary = []
        for c in primary:
            extra_tags: tuple[tuple[str, str], ...] = ()
            extra_facts: tuple[str, ...] = ()
            current_override: str | None = None
            if c.get("id") == "T10Y2Y" and isinstance(yield_curve_alert, Mapping) and yield_curve_alert.get("status"):
                src_status = str(c.get("source_status") or "live")
                if src_status not in {"stale", "unavailable"} and yield_curve_alert.get("status") != "unavailable":
                    tag = _yc_tag_spec(yield_curve_alert)
                    if tag:
                        extra_tags = (tag,)
                    extra_facts = _yc_card_facts(yield_curve_alert)
                    current_override = explain_yield_curve_card(
                        dict(yield_curve_alert), str((c.get("explanation") or {}).get("current") or ""),
                    )
                elif yield_curve_alert.get("status") == "unavailable" and yield_curve_alert.get("is_stale"):
                    current_override = explain_yield_curve_card(
                        dict(yield_curve_alert), str((c.get("explanation") or {}).get("current") or ""),
                    )
            rendered_primary.append(
                _render_card(c, extra_tags=extra_tags, extra_facts=extra_facts, current_override=current_override)
            )
        parts.append('<div class="grid">' + "".join(rendered_primary) + "</div>")
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))
    if secondary:
        parts.append('<h4 class="sub-group-title is-secondary">利率实现波动、广义美元与商行持债</h4>')
        parts.append('<div class="grid">' + "".join(_render_card(c) for c in secondary) + "</div>")
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="衡量收益率曲线斜率、实际利率压力、期限溢价及汇率/银行部门外部传导")


def _render_cftc(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    basis = [c for c in cards if c.get("id") == "basis_trade"]
    positions = [c for c in cards if c.get("id") != "basis_trade"]
    parts = []
    if basis:
        parts.append("".join(_render_card(c, wide=True) for c in basis))
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))
    if positions:
        parts.append('<h4 class="sub-group-title is-secondary">CFTC 期货分品种净持仓明细（14 组）</h4>')
        parts.append('<div class="grid">' + "".join(_render_card(c) for c in positions) + "</div>")
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="通过 CFTC 周度持仓识别美债基差交易与股指、商品的极端拥挤度")


def _render_spy_concentration(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    data = module.get("data") or {}
    label = data.get("sample_label_zh") or ""
    count = int(data.get("sample_count") or 0)
    pct = min(100.0, count / 60.0 * 100.0) if count >= 0 else 0.0
    parts = []
    if label:
        parts.append(
            '<div class="info-strip is-accent">'
            f'<span><strong>持仓历史样本进度：</strong>{_e(label)}</span>'
            f'<div class="pct-meter" style="min-width:160px"><div class="pct-track">'
            f'<div class="pct-fill" style="width:{pct:.1f}%;background:var(--accent)"></div></div>'
            f'<span>{min(count, 60)}/60</span></div></div>'
        )
    parts.append('<div class="grid grid-2">' + "".join(_render_card(c) for c in cards) + "</div>")
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts, single=True))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="基于 SSGA 标普 500 ETF（SPY）每日官方持仓追踪头部权重集中风险")


def _render_ai_breadth(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    note = (module.get("data") or {}).get("note_zh") or ""
    parts = []
    if note:
        parts.append(f'<div class="info-strip is-warn">方法提示：{_e(note)}</div>')
    parts.append('<div class="grid">' + "".join(_render_card(c) for c in cards) + "</div>")

    boards = []
    for cid, title in (("ai_breadth_50", "50 日均线成分股状态"), ("ai_breadth_200", "200 日均线成分股状态")):
        card = next((c for c in cards if c.get("id") == cid), None)
        members = (card.get("details") or {}).get("members") if card else None
        if isinstance(members, list) and members:
            above_n = sum(1 for item in members if isinstance(item, (list, tuple)) and len(item) >= 2 and item[1])
            chips = "".join(
                f'<span class="member-chip {"is-above" if ok else "is-below"}">'
                f'{"✓" if ok else "✕"} {_e(sym)}</span>'
                for sym, ok in members
            )
            boards.append(
                '<div class="member-board">'
                f'<div class="member-board-head"><span>{_e(title)}</span>'
                f'<span class="micro-tag is-accent">{above_n}/{len(members)} 站上</span></div>'
                f'<div class="member-list">{chips}</div></div>'
            )
    if boards:
        parts.append(f'<div class="member-boards">{"".join(boards)}</div>')
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts, single=True))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="监测 19 只核心 AI 产业链龙头股均线广度及半导体 ETF 相对标普强弱")


def _render_market_tape(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    parts = ['<div class="grid grid-3">' + "".join(_render_card(c) for c in cards) + "</div>"]
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts, single=True))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="等权/小盘/纳指相对强弱、SPY 下跌放量监测以及黄金、原油跨资产佐证")


def _render_dealer_gex(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    cached_map = (module.get("data") or {}).get("cached") or {}
    any_cached = any(bool(v) for v in cached_map.values()) if isinstance(cached_map, Mapping) else False
    parts = []
    if any_cached:
        parts.append('<div class="info-strip is-warn">部分期权链使用本地缓存回退估值，对应卡片与柱状图已呈灰态并标明「缓存」。</div>')
    card_html = []
    for c in cards:
        sym = str(c.get("id", "")).split("_", 1)[0]
        is_cached = c.get("source_status") == "cached" or bool(cached_map.get(sym))
        tags = (("缓存估值", "is-warn"),) if is_cached else ()
        card_html.append(_render_card(c, extra_tags=tags))
    parts.append('<div class="grid grid-2">' + "".join(card_html) + "</div>")
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="估算做市商净 Gamma 敞口（正值抑波、负值放大价格波动），仅作放大背景、不计入恢复计数")


def _render_dark_pool(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    card_html = []
    for c in cards:
        cid = str(c.get("id") or "")
        details = c.get("details") or {}
        tags: tuple[tuple[str, str], ...] = ()
        if cid == "DIX":
            regime_zh = str(details.get("regime_zh") or "").strip()
            if regime_zh:
                tags = ((regime_zh, _DIX_REGIME_TAG_CLS.get(regime_zh, "")),)
        elif cid == "SM_GEX":
            if "negative_regime" in details and c.get("value") is not None:
                tags = (
                    ("负 Gamma 放大波动", "is-warn")
                    if details.get("negative_regime")
                    else ("正 Gamma 抑波缓冲", "is-accent"),
                )
        card_html.append(_render_card(c, extra_tags=tags))
    parts = ['<div class="grid grid-2">' + "".join(card_html) + "</div>"]
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts, single=True))
    return _module_shell(
        module["id"], module["title_zh"], "".join(parts),
        title_en=str(module.get("title_en") or ""),
        subtitle="追踪标普 500 暗池机构买盘意愿（DIX）与 SqueezeMetrics 日频做市商 Gamma 敞口，不改动原五阶段传导链公式",
    )


def _render_ai_summary(ai: Mapping | None, notice: str = "") -> str:
    if not isinstance(ai, Mapping):
        return ""
    status = str(ai.get("status") or "unavailable").strip()
    trigger = str(ai.get("trigger") or "").strip()
    trigger_zh = str(ai.get("trigger_zh") or "").strip()
    status_zh = str(ai.get("status_zh") or "").strip()
    headline = str(ai.get("headline") or "").strip()
    plain_takeaway = str(ai.get("plain_takeaway") or "").strip()
    disclaimer = str(
        ai.get("disclaimer_zh")
        or "本总结基于公开市场脆弱性数据整理，衡量系统容错缓冲而非涨跌预测，仅供数据研究参考，不构成任何投资或买卖建议。"
    ).strip()

    raw_brief = ai.get("three_lines_brief")
    three_lines_brief: list[dict[str, str]] = []
    if isinstance(raw_brief, (list, tuple)):
        for item in raw_brief:
            if not isinstance(item, Mapping):
                continue
            label = str(item.get("label") or "").strip()
            one_liner = str(item.get("one_liner") or "").strip()
            if label or one_liner:
                three_lines_brief.append({
                    "id": str(item.get("id") or "").strip(),
                    "label": label or "监测主线",
                    "tone": _tone(item.get("tone")),
                    "status_short": str(item.get("status_short") or "").strip(),
                    "one_liner": one_liner,
                    "key_metric": str(item.get("key_metric") or "").strip(),
                })

    raw_watch = ai.get("watchpoints")
    watchpoints: list[dict[str, str]] = []
    if isinstance(raw_watch, (list, tuple)):
        for item in raw_watch:
            if not isinstance(item, Mapping):
                continue
            direction = str(item.get("direction") or "watch").strip()
            if direction not in _WATCHPOINT_META:
                direction = "watch"
            w_label = str(item.get("label") or "").strip()
            w_text = str(item.get("text") or "").strip()
            if w_text:
                watchpoints.append({
                    "direction": direction,
                    "label": w_label or ("升档红线" if direction == "up" else "转松信号" if direction == "down" else "关键补验"),
                    "text": w_text,
                })

    has_v3 = bool(plain_takeaway or three_lines_brief or watchpoints)
    schema_version = 3 if has_v3 else 2

    head_left = (
        '<div class="ai-head-main">'
        '<div class="ai-title-row">'
        '<span class="ai-mark" aria-hidden="true"></span>'
        '<h3>AI 每日深度研报</h3>'
        '<span class="ai-en">DeepSeek Reasoner Daily Brief</span>'
        '</div>'
        '</div>'
    )

    if status in {"ready", "cached"} and (headline or has_v3):
        notice_html = f'<p class="info-strip is-warn snapshot-notice">{_e(notice)}</p>' if notice else ""
        tone = _tone(ai.get("tone"))
        regime_label = str(ai.get("regime_label") or "").strip()
        regime_tilt = str(ai.get("regime_tilt") or "").strip()
        verdict_tag = str(ai.get("verdict_tag") or "").strip()
        stance_zh = str(ai.get("stance_zh") or "").strip()
        data_caveats = str(ai.get("data_caveats") or "").strip()
        as_of = str(ai.get("as_of") or "—").strip()
        model_name = str(ai.get("model") or "deepseek-reasoner").strip()
        gen_time = _fmt_iso_minute(ai.get("generated_at_beijing"), "北京时间")
        off_peak = bool(ai.get("off_peak"))
        stale_report = bool(ai.get("stale_report"))

        raw_down = ai.get("downgrade_conditions")
        downgrade_conditions = [
            item.strip() for item in (raw_down if isinstance(raw_down, (list, tuple)) else ())
            if isinstance(item, str) and item.strip()
        ]
        raw_up = ai.get("upgrade_conditions")
        upgrade_conditions = [
            item.strip() for item in (raw_up if isinstance(raw_up, (list, tuple)) else ())
            if isinstance(item, str) and item.strip()
        ]
        raw_sections = ai.get("sections")
        sections: list[tuple[str, str, str]] = []
        if isinstance(raw_sections, (list, tuple)):
            for item in raw_sections:
                if not isinstance(item, Mapping):
                    continue
                sec_id = str(item.get("id") or "").strip()
                sec_title = str(item.get("title") or "").strip()
                sec_body = str(item.get("body") or "").strip()
                if sec_title or sec_body:
                    sections.append((sec_id, sec_title or _AI_SECTION_TAG_ZH.get(sec_id, "深度分析"), sec_body))

        badge_parts = []
        if regime_label:
            badge_parts.append(f'<span class="badge tone-{tone} ai-regime-badge">{_e(regime_label)}</span>')
        if verdict_tag and verdict_tag != regime_label:
            badge_parts.append(f'<span class="micro-tag ai-verdict-tag">{_e(verdict_tag)}</span>')
        if trigger_zh:
            trig_cls = "is-warn" if trigger == "alert_upgrade" else "is-accent"
            badge_parts.append(f'<span class="micro-tag {trig_cls}">{_e(trigger_zh)}</span>')
        if status == "cached":
            badge_parts.append('<span class="micro-tag">沿用缓存</span>')
        if stale_report:
            badge_parts.append('<span class="micro-tag is-warn">报告已超 36 小时</span>')

        meta_parts = [
            f'<span>生成时间 <strong>{_e(gen_time)}</strong></span>',
            f'<span>对应数据基准日 <strong>{_e(as_of)}</strong></span>',
            f'<span>模型 <strong>{_e(model_name)}</strong></span>',
        ]
        if off_peak:
            meta_parts.append('<span class="ai-offpeak-chip">低谷时段生成</span>')

        tilt_html = (
            f'<span class="ai-regime-tilt" data-ai-part="regime-tilt">{_e(regime_tilt)}</span>'
            if regime_tilt else ""
        )
        stance_html = (
            '<div class="ai-stance-bar" data-ai-part="stance">'
            '<span class="ai-stance-tag">今日风控姿态</span>'
            f'<span class="ai-stance-text">{_e(stance_zh)}</span>'
            '</div>'
            if stance_zh else ""
        )

        down_body = (
            '<ul class="ai-cond-list">'
            + "".join(
                f'<li><span class="ai-cond-dot" aria-hidden="true"></span>'
                f'<span class="ai-item-text">{_e(text)}</span></li>'
                for text in downgrade_conditions
            )
            + '</ul>'
            if downgrade_conditions else '<p class="ai-empty-note">暂无补充降档条件。</p>'
        )
        up_body = (
            '<ul class="ai-cond-list">'
            + "".join(
                f'<li><span class="ai-cond-dot" aria-hidden="true"></span>'
                f'<span class="ai-item-text">{_e(text)}</span></li>'
                for text in upgrade_conditions
            )
            + '</ul>'
            if upgrade_conditions else '<p class="ai-empty-note">暂无补充升级条件。</p>'
        )
        conditions_html = (
            '<div class="ai-conditions-grid" data-ai-part="conditions">'
            '<div class="ai-cond-card ai-cond-down" data-ai-part="downgrade-conditions">'
            '<div class="ai-cond-head">'
            '<span class="ai-cond-badge">↓ 降档 / 转松条件</span>'
            '<span class="ai-cond-hint">满足门槛可转松</span>'
            '</div>'
            f'{down_body}'
            '</div>'
            '<div class="ai-cond-card ai-cond-up" data-ai-part="upgrade-conditions">'
            '<div class="ai-cond-head">'
            '<span class="ai-cond-badge">↑ 升级 / 转紧条件</span>'
            '<span class="ai-cond-hint">触发门槛应转紧</span>'
            '</div>'
            f'{up_body}'
            '</div>'
            '</div>'
        )

        sec_cards = []
        for idx, (sec_id, sec_title, sec_body) in enumerate(sections, start=1):
            domain_tag = _AI_SECTION_TAG_ZH.get(sec_id, "")
            domain_html = f'<span class="ai-sec-tag">{_e(domain_tag)}</span>' if domain_tag else ""
            sec_attr = f' data-ai-section="{_e(sec_id)}"' if sec_id else ""
            body_html = f'<p class="ai-sec-body">{_e(sec_body)}</p>' if sec_body else ""
            sec_cards.append(
                f'<article class="ai-section-card"{sec_attr}>'
                '<div class="ai-sec-head">'
                '<div class="ai-sec-title-wrap">'
                f'<span class="ai-sec-num">{idx:02d}</span>'
                f'<h4 class="ai-sec-title">{_e(sec_title)}</h4>'
                '</div>'
                f'{domain_html}'
                '</div>'
                f'{body_html}'
                '</article>'
            )
        sections_html = (
            f'<div class="ai-sections-stack" data-ai-part="sections">{"".join(sec_cards)}</div>'
            if sec_cards else '<div class="ai-sections-stack" data-ai-part="sections"><p class="ai-empty-note">当前周期暂无分节深度分析。</p></div>'
        )

        caveats_html = (
            '<div class="ai-caveats" data-ai-part="data-caveats">'
            f'<strong>数据时差与边界：</strong><span>{_e(data_caveats)}</span>'
            '</div>'
            if data_caveats else ""
        )
        foot_html = f'<div class="ai-foot" data-ai-part="disclaimer"><span>{_e(disclaimer)}</span></div>'

        if has_v3:
            quick_parts: list[str] = []
            if plain_takeaway:
                quick_parts.append(
                    '<div class="ai-takeaway-card" data-ai-part="plain-takeaway">'
                    f'<div class="ai-takeaway-top"><span class="ai-kicker">10 秒看懂今日局面</span>{tilt_html}</div>'
                    f'<p class="ai-takeaway-text">{_e(plain_takeaway)}</p>'
                    '</div>'
                )
            elif tilt_html:
                quick_parts.append(f'<div class="ai-takeaway-top">{tilt_html}</div>')

            if three_lines_brief:
                line_cards = []
                for item in three_lines_brief:
                    ltone = item["tone"]
                    lid = item["id"]
                    line_attr = f' data-ai-line="{_e(lid)}"' if lid else ""
                    status_badge = (
                        f'<span class="badge tone-{ltone} ai-line-status">{_e(item["status_short"])}</span>'
                        if item["status_short"] else ""
                    )
                    metric_html = (
                        f'<div class="ai-line-metric-row"><span class="ai-line-metric">{_e(item["key_metric"])}</span></div>'
                        if item["key_metric"] else ""
                    )
                    line_cards.append(
                        f'<article class="ai-line-card tone-{ltone}"{line_attr}>'
                        '<div class="ai-line-head">'
                        '<span class="ai-line-title-wrap">'
                        '<span class="ai-line-dot" aria-hidden="true"></span>'
                        f'<span class="ai-line-label">{_e(item["label"])}</span>'
                        '</span>'
                        f'{status_badge}'
                        '</div>'
                        f'{metric_html}'
                        f'<p class="ai-line-oneliner">{_e(item["one_liner"])}</p>'
                        '</article>'
                    )
                quick_parts.append(f'<div class="ai-lines-grid" data-ai-part="three-lines-brief">{"".join(line_cards)}</div>')

            if stance_html:
                quick_parts.append(stance_html)

            if watchpoints:
                watch_li = []
                for wp in watchpoints:
                    arrow, dir_cls = _WATCHPOINT_META[wp["direction"]]
                    watch_li.append(
                        f'<li class="ai-watch-item {dir_cls}" data-watch-direction="{_e(wp["direction"])}">'
                        f'<span class="ai-watch-badge">{arrow} {_e(wp["label"])}</span>'
                        f'<span class="ai-watch-text">{_e(wp["text"])}</span>'
                        '</li>'
                    )
                quick_parts.append(
                    '<div class="ai-watchpoints" data-ai-part="watchpoints">'
                    '<div class="ai-watch-head">近期只盯这几件事</div>'
                    f'<ul class="ai-watch-list">{"".join(watch_li)}</ul>'
                    '</div>'
                )

            headline_deep = (
                '<div class="ai-headline-box" data-ai-part="headline">'
                '<div class="ai-headline-top"><span class="ai-kicker">精炼专业摘要</span></div>'
                f'<p class="ai-headline-text">{_e(headline)}</p>'
                '</div>'
                if headline else ""
            )
            deep_meta_parts = []
            if sections:
                deep_meta_parts.append(f"{len(sections)} 节专业拆解")
            if downgrade_conditions or upgrade_conditions:
                deep_meta_parts.append("升降档门槛")
            if data_caveats:
                deep_meta_parts.append("口径说明")
            deep_meta_txt = " · ".join(deep_meta_parts) or "完整专业依据"

            deep_dive_html = (
                '<details class="ai-deep-dive" data-ai-part="deep-dive">'
                '<summary class="ai-deep-summary">'
                '<span class="ai-deep-summary-main">'
                '<span class="ai-deep-summary-title">展开完整数据拆解与全量升降档条件</span>'
                f'<span class="ai-deep-summary-meta">含 {_e(deep_meta_txt)}</span>'
                '</span>'
                '<span class="ai-deep-chevron" aria-hidden="true">▾</span>'
                '</summary>'
                '<div class="ai-deep-content">'
                f'{headline_deep}'
                f'{sections_html}'
                f'{conditions_html}'
                f'{caveats_html}'
                f'{foot_html}'
                '</div>'
                '</details>'
            )

            body_html = f'<div class="ai-quick-layer">{"".join(quick_parts)}</div>{deep_dive_html}'
            tail_foot_html = ""
        else:
            legacy_note = (
                '<p class="ai-legacy-note" data-ai-part="legacy-note">'
                '当前沿用旧版缓存，下次刷新后切换为新版双层解读'
                '</p>'
            )
            headline_v2 = (
                '<div class="ai-headline-box" data-ai-part="headline">'
                f'<div class="ai-headline-top"><span class="ai-kicker">开篇定性</span>{tilt_html}</div>'
                f'<p class="ai-headline-text">{_e(headline)}</p>'
                '</div>'
            )
            has_deep_v2 = bool(sections or downgrade_conditions or upgrade_conditions or data_caveats)
            if has_deep_v2:
                deep_v2 = (
                    '<details class="ai-deep-dive" data-ai-part="deep-dive">'
                    '<summary class="ai-deep-summary">'
                    '<span class="ai-deep-summary-main">'
                    '<span class="ai-deep-summary-title">展开完整数据拆解与全量升降档条件</span>'
                    '<span class="ai-deep-summary-meta">旧版研报结构 · 分节拆解与升降档条件</span>'
                    '</span>'
                    '<span class="ai-deep-chevron" aria-hidden="true">▾</span>'
                    '</summary>'
                    '<div class="ai-deep-content">'
                    f'{sections_html}'
                    f'{conditions_html}'
                    f'{caveats_html}'
                    f'{foot_html}'
                    '</div>'
                    '</details>'
                )
                body_html = f'<div class="ai-quick-layer">{legacy_note}{headline_v2}{stance_html}</div>{deep_v2}'
                tail_foot_html = ""
            else:
                body_html = f'<div class="ai-quick-layer">{legacy_note}{headline_v2}{stance_html}</div>'
                tail_foot_html = foot_html

        return (
            f'<section class="module ai-summary-panel tone-{tone}" id="ai-summary" '
            f'data-module-id="ai-summary" data-module-title="AI 每日深度研报" '
            f'data-ai-status="{_e(status)}" data-ai-schema="{schema_version}" aria-label="AI 每日深度研报">'
            f'{notice_html}'
            '<div class="ai-summary-head">'
            f'{head_left}'
            f'<div class="ai-badges">{"".join(badge_parts)}</div>'
            '</div>'
            f'<div class="ai-meta tabular">{"".join(meta_parts)}</div>'
            f'<div class="ai-body">{body_html}</div>'
            f'{tail_foot_html}'
            '</section>'
        )

    schedule_desc = ("DeepSeek 低谷时段（北京时间工作日 00:00–09:00、12:00–14:00、18:00–24:00 及周末全天）"
                     "检测到实质变化时自动更新（普通冷却 3 小时、风险升级冷却 30 分钟，单日上限 4 次）")
    if status == "unconfigured":
        return (
            '<section class="module ai-summary-panel is-placeholder tone-gray" id="ai-summary" '
            'data-module-id="ai-summary" data-module-title="AI 每日深度研报" '
            'data-ai-status="unconfigured" aria-label="AI 每日深度研报">'
            '<div class="ai-summary-head">'
            f'{head_left}'
            '<div class="ai-badges"><span class="micro-tag">待配置密钥</span></div>'
            '</div>'
            '<div class="ai-placeholder-body">'
            f'<p>配置 <code>DEEPSEEK_API_KEY</code> 后，系统将在{schedule_desc}。</p>'
            '<p>研报生成与页面每小时刷新完全解耦、零阻塞；未配置密钥时，全站量化指标与交互图表照常运行。</p>'
            '</div>'
            '</section>'
        )

    tag_label = trigger_zh or status_zh or "总结暂不可用"
    if trigger == "disabled":
        note = "当前构建已暂停 AI 深度研报调用且暂无可沿用的历史报告；重新启用后将在下一个低谷时段自动生成，全站量化数据不受影响。"
    elif trigger == "peak_hours":
        note = f"当前处于工作日高峰时段，已跳过生成。系统将在{schedule_desc}。"
    elif trigger == "daily_limit_reached":
        note = "今日自动生成次数已达上限（4 次/天），将在次日低谷时段恢复更新。"
    elif trigger == "cooldown_active":
        note = f"距离上次生成尚未超过冷却时间，本次跳过。系统将在{schedule_desc}。"
    elif trigger in {"no_material_change", "outside_schedule"}:
        note = f"当前暂无实质变化。系统将在{schedule_desc}。"
    else:
        note = f"当前 AI 深度研报暂不可用。系统将在符合条件时自动重试。{schedule_desc}。"

    return (
        '<section class="module ai-summary-panel is-placeholder tone-gray" id="ai-summary" '
        'data-module-id="ai-summary" data-module-title="AI 每日深度研报" '
        'data-ai-status="unavailable" aria-label="AI 每日深度研报">'
        '<div class="ai-summary-head">'
        f'{head_left}'
        f'<div class="ai-badges"><span class="micro-tag">{_e(tag_label)}</span></div>'
        '</div>'
        '<div class="ai-placeholder-body">'
        f'<p>{_e(note)}</p>'
        '</div>'
        '</section>'
    )


def _render_recovery(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    data = module.get("data") or {}
    confirmed = int(data.get("confirmed") or 0)
    evaluable = int(data.get("evaluable") or 0)
    votes = data.get("votes") or {}
    rule = data.get("counting_rule_zh") or "只计可评估的五项信号，做市商 Gamma 敞口仅作放大背景、不计入恢复计数。"

    headline = next((c for c in cards if c.get("id") == "recovery"), None)
    vote_cards = [c for c in cards if c.get("id") != "recovery"]
    parts = [
        '<div class="summary-band">'
        f'<div class="summary-count">去杠杆出清确认进度：{confirmed} / {evaluable} 项可评估信号</div>'
        f'<span class="micro-tag is-accent">{_e(rule)}</span>'
        "</div>"
    ]
    if headline:
        disp = f"{confirmed}/{evaluable} 项已确认" if evaluable else "暂无可评估项"
        parts.append(_render_card(headline, wide=True, display_override=disp))
    if vote_cards:
        rendered_votes = []
        for c in vote_cards:
            vkey = _RECOVERY_VOTE_KEYS.get(c.get("id", ""))
            voted = votes.get(vkey) if vkey else None
            tag = (("✓ 投票确认", "is-accent"),) if voted is True else (("○ 暂未确认", ""),) if voted is False else ()
            rendered_votes.append(_render_card(c, extra_tags=tag))
        parts.append('<div class="grid grid-5" style="margin-top:12px">' + "".join(rendered_votes) + "</div>")
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts))
    return _module_shell(module["id"], module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="评估 VIX 倒挂、主流加密永续负费率、纳指杠杆空头回补与跨板块相关性是否共振出清")


def _render_liquidity_calendar(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    data = module.get("data") or {}
    starts = data.get("starts") or "—"
    ends = data.get("ends") or "—"
    events = list(data.get("events") or ())

    counts = {
        "all": len(events),
        "announced": sum(1 for ev in events if ev.get("status") == "announced"),
        "scheduled": sum(1 for ev in events if ev.get("status") == "scheduled"),
        "estimated": sum(1 for ev in events if ev.get("status") == "estimated"),
    }
    parts = ["".join(_render_card(c, wide=True, extra_tags=((f"窗口 {starts} 至 {ends}", "is-accent"),)) for c in cards)]
    parts.append(_render_charts_grid(module.get("chart_ids") or (), charts, single=True))

    filter_buttons = "".join(
        f'<button type="button" data-calendar-filter="{key}" aria-pressed="{"true" if key == "all" else "false"}">'
        f'{label}（{counts[key]}）</button>'
        for key, label in (("all", "全部"), ("announced", "已公告"), ("scheduled", "已排期"), ("estimated", "估算"))
    )
    parts.append(
        '<div class="toolbar">'
        '<div><span class="toolbar-label">事件明细表</span>'
        '<span class="toolbar-hint">季末与季度再融资结算按双倍权重提示</span></div>'
        f'<div class="segmented" role="group" aria-label="按事件状态筛选">{filter_buttons}</div>'
        "</div>"
    )

    rows = []
    for ev in events:
        st = str(ev.get("status") or "estimated")
        st_zh = str(ev.get("status_zh") or {"announced": "已公告", "scheduled": "已排期", "estimated": "估算"}.get(st, st))
        st_tone = {"announced": "green", "scheduled": "yellow", "estimated": "gray"}.get(st, "gray")
        weight = int(ev.get("weight") or 1)
        weight_html = (
            '<span class="micro-tag is-warn">2× 双倍权重</span>' if weight >= 2
            else '<span class="micro-tag">1× 常规</span>'
        )
        amt = _fmt_amount_usd(ev.get("amount_usd"))
        rows.append(
            f'<tr data-event="{_e(st)}">'
            + _td("事件日期", f'<strong>{_e(ev.get("event_date", "—"))}</strong>')
            + _td("事件名称", _e(ev.get("name_zh", "—")))
            + _td("状态", _badge(st_zh, st_tone))
            + _td("权重", weight_html)
            + _td("发行规模", _e(amt), cls="num")
            + _td("来源与依据", _e(ev.get("reason", "—")))
            + "</tr>"
        )
    empty_hidden = " hidden" if rows else ""
    parts.append(
        '<div class="table-wrap"><table class="table" id="calendar-events">'
        '<thead><tr><th>事件日期</th><th>事件名称</th><th>状态</th><th>权重</th>'
        '<th class="num">规模</th><th>来源与依据</th></tr></thead>'
        f'<tbody>{"".join(rows)}'
        f'<tr id="calendar-empty-row"{empty_hidden}><td colspan="6" class="empty-row">当前筛选条件下暂无流动性事件</td></tr>'
        "</tbody></table></div>"
    )
    return _module_shell("liquidity-calendar", module["title_zh"], "".join(parts),
                         title_en=str(module.get("title_en") or ""),
                         subtitle="提前识别未来 120 天内财政发债结算、缴税、FOMC 决议与月末/季末的资金抽水密集周",
                         module_id=str(module["id"]))


def _render_generic_module(module: Mapping, charts: Mapping) -> str:
    cards = list(module.get("cards") or ())
    cols = "grid grid-2" if len(cards) == 2 else "grid grid-3" if len(cards) == 3 else "grid"
    body = (f'<div class="{cols}">' + "".join(_render_card(c) for c in cards) + "</div>" if cards else "")
    body += _render_charts_grid(module.get("chart_ids") or (), charts)
    return _module_shell(module["id"], module["title_zh"], body, title_en=str(module.get("title_en") or ""))


def _render_parallel_overview(module: Mapping) -> str:
    links = []
    for line in module["data"]["lines"]:
        note = " · 部分待补验" if line.get("partial") else ""
        links.append(
            f'<a class="hero-kpi tone-{_tone(line["color"])}" href="#{_e(line["target"])}">'
            f'<div class="hero-kpi-label">{_e(line["name_zh"])}</div><div class="hero-kpi-en">{_e(line["name_en"])}</div>'
            f'<div class="hero-kpi-value">{_e(line["state_zh"])}</div>'
            f'<div class="hero-kpi-foot">{_e(line["summary"])}{note}{_lag_badge(line)}</div></a>')
    return _module_shell(module["id"], module["title_zh"], '<div class="hero-kpis">' + "".join(links) + "</div>",
                         title_en=module["title_en"])


def _render_parallel_track(module: Mapping, charts: Mapping) -> str:
    body = '<div class="grid">' + "".join(_render_card(card) for card in module["cards"]) + "</div>"
    anchors = (module.get("data") or {}).get("effective_yields") or ()
    if anchors:
        readings = " · ".join(f'{_e(a["name_zh"])} {_e(a["display_value"])}（{_e(a["observation_date"] or "缺测")}）'
                              + _lag_badge(a) for a in anchors)
        body += (f'<p class="info-strip"><a href="#credit-effective-yields">企业绝对融资成本（FRED，通常 T+1）</a>'
                 f'<br>{readings}</p>')
    body += _render_charts_grid(module["chart_ids"], charts)
    return _module_shell(
        module["id"], module["title_zh"], body, title_en=module["title_en"],
        subtitle="并行监测子线，按同日可评估信号独立计数（0/1/2/3+ 对应四档压力，少于 3 项暂缓定档），不混入原五阶段传导链。",
        extra_class="is-parallel-track",
        head_badge_html='<span class="parallel-pill">并行监测 · 独立计数</span>',
    )


def _render_module(module: Mapping, charts: Mapping, *, yield_curve_alert: Mapping | None = None) -> str:
    mid = module.get("id", "")
    if mid == "parallel-overview":
        return _render_parallel_overview(module)
    if mid in _PARALLEL_TRACK_IDS:
        return _render_parallel_track(module, charts)
    if mid == "key-takeaway":
        return _render_key_takeaway(module)
    if mid == "fragility-chain":
        return _render_fragility_chain(module)
    if mid == "fsi":
        return _render_fsi(module, charts)
    if mid == "recent-changes":
        return _render_recent_changes(module)
    if mid == "lpi":
        return _render_lpi(module, charts)
    if mid == "tail-returns":
        return _render_tail_returns(module)
    if mid == "funding-pressure":
        return _render_funding_pressure(module, charts)
    if mid == "reserves-gdp":
        return _render_split_single(module, charts, "银行准备金相对名义 GDP 的 156 周历史位置")
    if mid == "nyfed-repo":
        return _render_split_single(module, charts, "纽约联储常备回购操作单日与 7 日接纳强度")
    if mid == "funding-locus":
        return _render_funding_locus(module, charts)
    if mid == "balance-sheet":
        return _render_balance_sheet(module, charts)
    if mid == "credit":
        return _render_credit(module, charts)
    if mid == "rates":
        return _render_rates(module, charts, yield_curve_alert=yield_curve_alert)
    if mid == "cftc-positioning":
        return _render_cftc(module, charts)
    if mid == "spy-concentration":
        return _render_spy_concentration(module, charts)
    if mid == "ai-breadth":
        return _render_ai_breadth(module, charts)
    if mid == "market-tape":
        return _render_market_tape(module, charts)
    if mid == "dealer-gex":
        return _render_dealer_gex(module, charts)
    if mid == "dark-pool-dix":
        return _render_dark_pool(module, charts)
    if mid == "recovery":
        return _render_recovery(module, charts)
    if mid == "liquidity-calendar":
        return _render_liquidity_calendar(module, charts)
    return _render_generic_module(module, charts)


def _render_health_section(health: Mapping) -> str:
    summary = health.get("summary") or {}
    rows_data = list(health.get("rows") or ())
    total = int(health.get("total") or len(rows_data))
    live_n = int(summary.get("live") or 0)
    cached_n = int(summary.get("cached") or 0)
    stale_n = int(summary.get("stale") or 0)
    unavail_n = int(summary.get("unavailable") or 0)
    issue_n = stale_n + unavail_n
    nonlive_n = cached_n + issue_n

    stats_html = (
        '<div class="health-stats">'
        f'<div class="health-stat tone-gray"><div class="health-stat-label">监控数据源总数</div><div class="health-stat-val">{total}</div></div>'
        f'<div class="health-stat tone-green"><div class="health-stat-label">采集在线</div><div class="health-stat-val">{live_n}</div></div>'
        f'<div class="health-stat tone-yellow"><div class="health-stat-label">缓存回退</div><div class="health-stat-val">{cached_n}</div></div>'
        f'<div class="health-stat tone-red"><div class="health-stat-label">过期或不可用</div><div class="health-stat-val">{issue_n}</div></div>'
        "</div>"
    )

    filters = "".join(
        f'<button type="button" data-health-filter="{key}" aria-pressed="{"true" if key == "all" else "false"}">'
        f'{label}（{cnt}）</button>'
        for key, label, cnt in (("all", "全部", total), ("nonlive", "异常与缓存", nonlive_n), ("live", "仅在线", live_n))
    )
    toolbar = (
        '<div class="toolbar">'
        f'<div><span class="toolbar-label">采集源鲜度与健康明细</span>'
        f'<span class="toolbar-hint">当前显示 <strong id="health-visible-count">{total}</strong> 项</span></div>'
        f'<div class="segmented" role="group" aria-label="按健康状态筛选数据源">{filters}</div>'
        "</div>"
    )

    rows_html = []
    for row in rows_data:
        status = str(row.get("status") or "unavailable")
        status_zh = str(row.get("status_zh") or {"live": "在线", "cached": "缓存", "stale": "过期", "unavailable": "不可用"}.get(status, "未知"))
        color = _tone(row.get("color"))
        delay = row.get("delay_days")
        if _is_num(delay):
            delay_int = int(delay)
            delay_txt = f"提前 {abs(delay_int)} 天" if delay_int < 0 and status == "live" else f"{delay_int} 天"
        else:
            delay_txt = "—"
        issue_txt = row.get("issue_zh") or ("正常" if status == "live" else "—")
        if row.get("provenance"):
            issue_txt = f"{row['provenance']} · {issue_txt}"
        rows_html.append(
            f'<tr data-health-status="{_e(status)}">'
            + _td("数据来源", f'<strong>{_e(row.get("name_zh", row.get("id", "")))}</strong><span class="identity">{_e(row.get("id", ""))}</span>')
            + _td("状态", _badge(status_zh, color))
            + _td("最新观测日", f'{_e(row.get("observation_date") or "—")} {_lag_badge(row)}'.rstrip())
            + _td("延迟天数", _e(delay_txt), cls="num")
            + _td("状态说明", _e(issue_txt))
            + "</tr>"
        )
    empty_hidden = " hidden" if rows_html else ""
    table_html = (
        '<div class="table-wrap"><table class="table" id="health-table">'
        '<thead><tr><th>数据来源</th><th>状态</th><th>最新观测日</th><th class="num">延迟</th><th>状态说明</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}'
        f'<tr id="health-empty-row"{empty_hidden}><td colspan="5" class="empty-row">当前筛选条件下暂无数据来源记录</td></tr>'
        "</tbody></table></div>"
    )
    legend_html = (
        '<div class="info-strip health-freshness-legend">'
        '<span><strong>鲜度标签说明：</strong>'
        '<span class="micro-tag is-pending">T-1 口径·待官源</span> 表示官方/机构日频源处于正常 T+1 发布窗口'
        '（或 <span class="micro-tag is-pending">避日历日·T-1</span> 已按口径剔除税期/月末噪点）；'
        '<span class="micro-tag is-warn">前日读数·待补验</span> 表示行情源未同日更新或官方源超出常规发布窗口，需留意补验。'
        '</span></div>'
    )
    return _module_shell("data-health", "数据采集源健康与鲜度表", stats_html + legend_html + toolbar + table_html,
                         title_en="Data Source Health & Freshness",
                         subtitle="实时透明披露每一路官方与公开接口的鲜度状态，发生缓存回退或延迟时一目了然")


def _hero_kpis(modules: list[Mapping]) -> str:
    by_id = {m.get("id"): m for m in modules}
    items = []

    chain_mod = by_id.get("fragility-chain")
    if chain_mod and chain_mod.get("cards"):
        c = chain_mod["cards"][0]
        confirmed = (c.get("details") or {}).get("confirmed_stages") or ()
        items.append(("五阶段传导链", "Fragility Chain", f"{c.get('state_zh', '—')}", f"{len(confirmed)}/5 阶段确认", _tone(c.get("color"))))

    fsi_mod = by_id.get("fsi")
    if fsi_mod and fsi_mod.get("cards"):
        c = fsi_mod["cards"][0]
        items.append(("资金压力指数（FSI）", "Funding Stress Index", str(c.get("display_value") or "—"), f"状态：{c.get('state_zh', '—')}", _tone(c.get("color"))))

    fund_mod = by_id.get("funding-pressure")
    if fund_mod and fund_mod.get("cards"):
        c = fund_mod["cards"][0]
        cnt = int((fund_mod.get("data") or {}).get("active_count") or 0)
        items.append(("美元融资三腿共振", "Dollar Funding Confluence", f"{cnt}/3 触发", f"状态：{c.get('state_zh', '—')}", _tone(c.get("color"))))

    if not items:
        return ""
    cards_html = "".join(
        f'<div class="hero-kpi tone-{tone}">'
        f'<div class="hero-kpi-label">{_e(label)}</div>'
        f'<div class="hero-kpi-en">{_e(label_en)}</div>'
        f'<div class="hero-kpi-value">{_e(val)}</div>'
        f'<div class="hero-kpi-foot"><span>{_e(foot)}</span></div>'
        "</div>"
        for label, label_en, val, foot, tone in items
    )
    return f'<div class="hero-kpis" aria-label="核心指标速览">{cards_html}</div>'


def _render_state_legend() -> str:
    return (
        '<div class="wrap">'
        '<div class="legend-bar" role="note" aria-label="状态标签图例">'
        '<span class="legend-title">标签图例</span>'
        '<span class="legend-item"><span class="badge tone-green">正常</span></span>'
        '<span class="legend-item"><span class="badge tone-yellow">观察</span></span>'
        '<span class="legend-item"><span class="badge tone-orange">升高</span></span>'
        '<span class="legend-item"><span class="badge tone-red">压力</span></span>'
        '<span class="legend-item"><span class="badge tone-gray">背景</span>'
        '<span class="legend-note">（仅展示背景不打分）</span></span>'
        '<span class="legend-item"><span class="badge tone-gray">未触发</span></span>'
        '<span class="legend-item"><span class="badge tone-gray">缓存</span>'
        '<span class="legend-sep">/</span>'
        '<span class="badge tone-orange">过期</span>'
        '<span class="legend-note">（非实时最新）</span></span>'
        "</div>"
        "</div>"
    )


def render_dashboard_html(view_model: Mapping) -> str:
    """把同一 JSON 模型嵌入浅色中文研报 HTML，供前端通过 mfc-view-model 读取。"""
    title_raw = str(view_model.get("title_zh") or "美股与美元流动性脆弱性看板")
    title = _e(title_raw)
    mode = str(view_model.get("mode") or "live")
    mode_label = str(view_model.get("mode_label_zh") or ("离线演练数据" if mode == "fixture" else "公开来源数据"))
    disclaimer = str(view_model.get("disclaimer_zh") or "")
    as_of = str(view_model.get("as_of") or "—")
    built_at = view_model.get("built_at") or {}
    beijing_time = _fmt_iso_time(built_at.get("beijing"), "北京时间")
    utc_time = _fmt_iso_time(built_at.get("utc"), "UTC")

    sections = list(view_model.get("sections") or ())
    modules = list(view_model.get("modules") or ())
    charts = view_model.get("charts") or {}
    health = view_model.get("health") or {}
    h_sum = health.get("summary") or {}
    live_n = int(h_sum.get("live") or 0)
    cached_n = int(h_sum.get("cached") or 0)
    issue_n = int(h_sum.get("stale") or 0) + int(h_sum.get("unavailable") or 0)

    health_pill_tone = "orange" if issue_n > 0 else "yellow" if cached_n > 0 else "green"
    health_pill_text = f"在线 {live_n} · 缓存 {cached_n} · 异常 {issue_n}"

    # 导航链接（严格由 view_model["sections"] 驱动，6 大区）
    nav_html = "".join(
        f'<a href="#{_e(sec["id"])}" data-nav-link="{_e(sec["id"])}">{_e(sec["title_zh"])}</a>'
        for sec in sections
    )

    # 章节内容与分层目录同步构建
    by_id: dict[str, Mapping] = {str(mod.get("id")): mod for mod in modules if mod.get("id")}
    by_section: dict[str, list[Mapping]] = {}
    for mod in modules:
        by_section.setdefault(str(mod.get("section") or "overview"), []).append(mod)

    section_blocks: list[str] = []
    toc_groups: list[tuple[str, str, str, list[tuple[str, str, bool]]]] = []
    rendered_module_ids: set[str] = set()
    seen_sections: set[str] = set()
    report = view_model.get("ai_summary")
    yield_curve_alert = view_model.get("yield_curve_alert")

    for sec in sections:
        sid = str(sec["id"])
        seen_sections.add(sid)
        stitle = str(sec["title_zh"])
        stitle_en = str(sec.get("title_en") or "").strip()
        fallback_tag, fallback_desc = _SECTION_META.get(sid, ("章节", ""))
        tag = str(sec.get("tag") or fallback_tag)
        desc = str(sec.get("desc") or fallback_desc)

        declared_ids = list(sec.get("module_ids") or ())
        if not declared_ids:
            if sid == "overview":
                declared_ids = ["ai-summary"] + [str(m["id"]) for m in by_section.get(sid, ())]
            elif sid == "data-health":
                declared_ids = ["data-health"]
            elif sid == "calendar-health":
                declared_ids = [str(m["id"]) for m in by_section.get(sid, ())] + ["data-health"]
            else:
                declared_ids = [str(m["id"]) for m in by_section.get(sid, ())]

        if sid in _SECTION_MODULE_ORDER:
            order_rank = {mid: idx for idx, mid in enumerate(_SECTION_MODULE_ORDER[sid])}
            declared_ids.sort(key=lambda mid: order_rank.get(mid, 99))

        inner_parts: list[str] = []
        toc_items: list[tuple[str, str, bool]] = []
        yc_banner_inserted = False
        yc_backdrop_inserted = False
        for mid in declared_ids:
            if sid == "overview" and mid == "key-takeaway" and not yc_banner_inserted:
                banner_html = _render_yield_curve_overview_banner(yield_curve_alert)
                if banner_html:
                    inner_parts.append(banner_html)
                yc_banner_inserted = True
            if mid == "ai-summary":
                ai_html = _render_ai_summary(report, snapshot_notice(report, view_model))
                if ai_html:
                    inner_parts.append(ai_html)
                    toc_items.append(("ai-summary", "AI 每日深度研报", False))
                if sid == "overview" and not yc_banner_inserted:
                    banner_html = _render_yield_curve_overview_banner(yield_curve_alert)
                    if banner_html:
                        inner_parts.append(banner_html)
                    yc_banner_inserted = True
            elif mid == "data-health":
                inner_parts.append(_render_health_section(health))
                toc_items.append(("data-health", "数据采集源健康与鲜度表", False))
            elif mid in by_id and mid not in rendered_module_ids:
                mod = by_id[mid]
                rendered_module_ids.add(mid)
                inner_parts.append(_render_module(mod, charts, yield_curve_alert=yield_curve_alert))
                toc_items.append((mid, str(mod.get("title_zh") or mid), mid in _PARALLEL_TRACK_IDS))
                if sid == "backdrop" and mid == "lpi" and not yc_backdrop_inserted:
                    backdrop_html = _render_yield_curve_backdrop(yield_curve_alert)
                    if backdrop_html:
                        inner_parts.append(backdrop_html)
                    yc_backdrop_inserted = True
        if sid == "backdrop" and not yc_backdrop_inserted:
            backdrop_html = _render_yield_curve_backdrop(yield_curve_alert)
            if backdrop_html:
                inner_parts.append(backdrop_html)

        inner = "".join(inner_parts)
        if inner:
            sec_en_html = f'<span class="zone-en">{_e(stitle_en)}</span>' if stitle_en else ""
            count_txt = f"{len(toc_items)} 项模块"
            section_blocks.append(
                f'<section class="zone zone-{_e(sid)}" id="{_e(sid)}" '
                f'data-nav-section="{_e(sid)}" data-zone-title="{_e(stitle)}">'
                '<div class="zone-header">'
                '<div class="zone-header-top">'
                f'<div class="zone-title-wrap"><span class="zone-tag">{_e(tag)}</span><h2>{_e(stitle)}</h2>{sec_en_html}</div>'
                f'<span class="zone-count">{_e(count_txt)}</span>'
                '</div>'
                f'<p class="zone-desc">{_e(desc)}</p>'
                "</div>"
                f"{inner}"
                "</section>"
            )
            toc_groups.append((sid, tag, stitle, toc_items))

    # 兜底渲染未声明在 sections 中的模块（兼容自定义/精简 view_model）
    for sid, sec_mods in by_section.items():
        remaining_mods = [m for m in sec_mods if str(m.get("id")) not in rendered_module_ids]
        if sid not in seen_sections and remaining_mods:
            inner = "".join(_render_module(m, charts, yield_curve_alert=yield_curve_alert) for m in remaining_mods)
            section_blocks.append(f'<section class="zone" id="{_e(sid)}" data-nav-section="{_e(sid)}" data-zone-title="{_e(sid)}">{inner}</section>')
            toc_groups.append((sid, "章节", sid, [(str(m["id"]), str(m.get("title_zh") or m["id"]), False) for m in remaining_mods]))

    first_zone_id = toc_groups[0][0] if toc_groups else "overview"
    first_zone_title = toc_groups[0][2] if toc_groups else "总览"
    first_mod_title = toc_groups[0][3][0][1] if toc_groups and toc_groups[0][3] else title_raw
    total_toc_mods = sum(len(items) for _, _, _, items in toc_groups)

    toc_groups_html_parts: list[str] = []
    for sid, tag, stitle, items in toc_groups:
        mod_links = "".join(
            '<li>'
            f'<a class="toc-module-link" href="#{_e(mid)}" data-toc-module-link="{_e(mid)}" data-toc-parent="{_e(sid)}">'
            f'<span class="toc-module-title">{_e(mtitle)}</span>'
            + ('<span class="toc-parallel-tag">并行</span>' if is_parallel else "")
            + '</a></li>'
            for mid, mtitle, is_parallel in items
        )
        toc_groups_html_parts.append(
            f'<div class="toc-group" data-toc-zone="{_e(sid)}">'
            f'<a class="toc-zone-link" href="#{_e(sid)}" data-toc-zone-link="{_e(sid)}">'
            '<span class="toc-zone-dot" aria-hidden="true"></span>'
            f'<span class="toc-zone-tag">{_e(tag)}</span>'
            f'<span class="toc-zone-title">{_e(stitle)}</span>'
            f'<span class="toc-zone-count">{len(items)}</span>'
            '</a>'
            f'<ul class="toc-module-list">{mod_links}</ul>'
            '</div>'
        )
    toc_drawer_html = (
        '<div class="toc-backdrop" id="toc-backdrop" hidden></div>'
        '<aside class="toc-drawer" id="toc-drawer" role="dialog" aria-modal="true" aria-label="章节目录" hidden>'
        '<div class="toc-handle" aria-hidden="true"></div>'
        '<div class="toc-head">'
        '<div class="toc-head-title">'
        '<strong>章节目录</strong>'
        f'<span class="toc-count">{len(toc_groups)} 大区 · {total_toc_mods} 模块</span>'
        '</div>'
        '<button type="button" class="toc-close" id="toc-close" aria-label="关闭目录">✕</button>'
        '</div>'
        f'<nav class="toc-body" aria-label="全站章节与子模块目录">{"".join(toc_groups_html_parts)}</nav>'
        '</aside>'
    )
    location_bar_html = (
        f'<div class="location-bar" id="location-bar" data-active-zone="{_e(first_zone_id)}" '
        'role="region" aria-label="当前阅读位置">'
        '<div class="wrap location-bar-inner">'
        '<div class="location-crumb">'
        '<span class="location-dot" data-location-dot aria-hidden="true"></span>'
        f'<span class="location-zone" data-location-zone>{_e(first_zone_title)}</span>'
        '<span class="location-sep" aria-hidden="true">›</span>'
        f'<span class="location-module" data-location-module>{_e(first_mod_title)}</span>'
        '</div>'
        '<button type="button" class="toc-toggle" id="toc-toggle" aria-expanded="false" aria-controls="toc-drawer">'
        '<svg class="toc-icon" width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
        '<path d="M2.5 4h11M2.5 8h11M2.5 12h7.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
        '</svg>'
        '<span>目录</span>'
        '<span class="toc-caret" aria-hidden="true">▾</span>'
        '</button>'
        '</div>'
        '<div class="reading-progress" aria-hidden="true">'
        '<div class="reading-progress-fill" data-reading-progress></div>'
        '</div>'
        '</div>'
    )

    fixture_banner = (
        '<div class="fixture-banner">当前页面由离线演练数据（Fixture）生成，用于界面验收与规则演示，不代表当日真实市场行情。</div>'
        if mode == "fixture" else ""
    )
    mode_cls = "mode-chip is-fixture" if mode == "fixture" else "mode-chip"

    payload = dumps(view_model, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # JSON script 中的尖括号与 & 严格转义，防止提前闭合标签或注入 DOM。
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

    return (
        '<!doctype html>\n'
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<meta name="color-scheme" content="light">\n'
        '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 24 24\'%3E%3Crect x=\'5\' y=\'5\' width=\'14\' height=\'14\' rx=\'2.5\' transform=\'rotate(45 12 12)\' fill=\'%23f0fdfa\' stroke=\'%230f766e\' stroke-width=\'2.5\'/%3E%3C/svg%3E">\n'
        f"<title>{title}</title>\n"
        f"<style>{CSS}</style>\n"
        f'<script defer src="{PLOTLY_CDN_URL}"></script>\n'
        "</head>\n"
        "<body>\n"
        '<header class="site-header">'
        '<div class="wrap">'
        f'<a class="brand" href="#top"><span class="brand-mark" aria-hidden="true"></span><span>{title}</span></a>'
        f'<div class="nav-scroll-wrap" data-nav-wrap><nav class="nav" aria-label="章节导航">{nav_html}</nav></div>'
        f'<a class="health-pill tone-{health_pill_tone}" href="#data-health" title="查看数据健康明细">'
        f'<span class="health-dot" aria-hidden="true"></span><span>{_e(health_pill_text)}</span></a>'
        "</div>"
        "</header>\n"
        f"{location_bar_html}\n"
        '<section class="hero" id="top">'
        '<div class="wrap hero-grid">'
        '<div class="hero-text">'
        '<div class="hero-eyebrow">'
        '<span class="eyebrow-label">宏观流动性与市场脆弱性监测</span>'
        f'<span class="{mode_cls}">{_e(mode_label)}</span>'
        "</div>"
        f"<h1>{title}</h1>"
        '<div class="build-meta">'
        f'<span>观测基准日 <strong>{_e(as_of)}</strong></span>'
        f'<span>美股基准收盘日 <strong>{_e(view_model.get("market_close_date") or "待补")}</strong> '
        f'{_e(view_model.get("market_close_symbol") or "")}</span>'
        f'<span>构建时间 <strong>{_e(beijing_time)}</strong></span>'
        f'<span>世界时 <strong>{_e(utc_time)}</strong></span>'
        "</div>"
        f"{fixture_banner}"
        "</div>"
        f"{_hero_kpis(modules)}"
        "</div>"
        f"{_render_state_legend()}"
        "</section>\n"
        f'<main id="dashboard" class="wrap">{"".join(section_blocks)}</main>\n'
        "<footer>"
        '<div class="wrap">'
        f"<p><strong>免责声明：</strong>{_e(disclaimer)}</p>"
        "<p><strong>公开数据来源：</strong>美联储（H.4.1 周报、政策利率与 FOMC 日程）、纽约联储、圣路易斯联储（FRED）、"
        "美国财政部（DTS 与国债拍卖）、美国商品期货交易委员会（CFTC）、芝加哥期权交易所（CBOE）、"
        "道富环球投资（SSGA）、SqueezeMetrics、雅虎财经及主流加密衍生品公开资金费率接口。</p>"
        "</div>"
        "</footer>\n"
        f"{toc_drawer_html}\n"
        f'<script id="mfc-view-model" type="application/json">{payload}</script>\n'
        f"<script>{JS}</script>\n"
        "</body>\n"
        "</html>\n"
    )
