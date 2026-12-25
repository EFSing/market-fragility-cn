"""Phase 3A 的可序列化接口，渲染层只需读取构建结果。"""
from dataclasses import asdict, is_dataclass, replace
from datetime import UTC, date, datetime, timedelta, timezone
from enum import Enum
from math import isfinite
from numbers import Integral, Real
import re
from typing import Mapping

import numpy as np

from .content.explainers import (
    SIGNAL_STATES, STAGE_STATES, WHAT_TO_WATCH, explain_metric, explain_stage,
    explain_yield_curve_card, format_value, key_takeaway, state_label, takeaway_context,
)
from .content.formatting import format_bn_usd_cn
from .freshness import FreshnessCadence, assess_market_lag, scheduled_future_window
from .metrics._inputs import indicator
from .metrics.conditions import EFFECTIVE_YIELDS, FUNDING_RATES, FUNDING_VOLUMES, OAS_IDS, RATE_IDS
from .metrics.crowding import CFTC_CLASS_NAMES, CFTC_MARKET_NAMES
from .metrics.engine import DashboardMetrics, MetricsInputs
from .metrics.parallel_stress import AI_ID, CREDIT_ID
from .metrics.stats import Indicator, UNAVAILABLE
from .models import SourceHealthRecord, SourceStatus
from .render.charts import FUNDING_CHARTS, build_charts, date_ranges
from .sources.cftc import DISAGGREGATED_MARKETS, TFF_MARKETS
from .sources.fred_catalog import CATALOG

SECTIONS = (
    ("overview", "总览", "Overview", "核心研判", "AI 双层研报、全局研判结论、三线总览与五阶段传导链"),
    ("backdrop", "L1 宏观背景", "L1 · Backdrop", "第一层", "慢变量宏观流动性背景与历史条件尾部收益"),
    ("conditions", "L2 融资与信用", "L2 · Funding & Credit", "第二层", "美元融资三腿、准备金与回购、企业/非银信用压力及官方利差利率"),
    ("crowding", "L3 拥挤与 AI", "L3 · Crowding & AI", "第三层", "标普头部集中度、AI 基建融资敏感代理与龙头股广度"),
    ("amplifiers", "L4 放大器与恢复", "L4 · Amplifiers & Recovery", "第四层", "盘面风格、做市商 Gamma、暗池承接与去杠杆恢复确认"),
    ("calendar-health", "日历与健康", "Calendar & Health", "日历与透明", "未来 120 天流动性压力日历与全量采集源鲜度状态"),
)
_CUSTOM_CODE_REF = {
    "FSI": "FSI",
    "LPI": "LPI",
    "RMP": "RMP · WSHOBL",
    "funding_price": "SOFR − IORB",
    "reserves_pressure": "WRESBAL",
    "tga_pressure": "TGA",
    "reserves_gdp": "WRESBAL / GDP",
    "NYFED_REPO": "NYFED_REPO",
    "repo_tail": "SOFR99 − SOFR",
    "net_liquidity": "WALCL − TGA − RRP",
    "CP_TBILL": "DCPF3M − DTB3",
    "TBILL_SOFR": "DTB3 − SOFR",
    "DGS10_VOL": "DGS10",
    "DGS2_VOL": "DGS2",
    "GLD": "GLD",
    "USO": "USO",
    "SPY_GEX": "GEX",
    "QQQ_GEX": "GEX",
    "DIX": "DIX",
    "SM_GEX": "SM_GEX",
}
BEIJING = timezone(timedelta(hours=8))
_HISTORY_DETAILS = {"history", "rank_history", "raw_history", "factor_observation_dates"}
_COLORS = {
    SourceStatus.LIVE: "green", SourceStatus.CACHED: "gray", SourceStatus.STALE: "orange",
    SourceStatus.UNAVAILABLE: "gray",
}


def json_value(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real):
        return float(value) if isfinite(value) else None
    if is_dataclass(value) and not isinstance(value, type):
        return json_value(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_value(item) for item in value]
    raise TypeError(f"看板接口不能序列化 {type(value).__name__}")


def _source_label(key):
    provider, _, id = key.partition(":")
    if id in CATALOG:
        return CATALOG[id].name_zh
    specific = {
        "fed:iorb": "联储准备金余额利率（官方政策利率）", "fed:fomc": "联储利率决议日程",
        "nyfed:NYFED_REPO": "纽约联储回购接纳量", "nyfed:NYFED_ON_RRP": "纽约联储隔夜逆回购",
        "treasury:dts": "财政部每日现金余额", "treasury:coupons": "附息国债拍卖汇总",
        "treasury:auctions": "财政部新版拍卖记录", "treasury:auctions_query": "财政部旧版拍卖记录",
        "treasury:upcoming": "公告中的未来国债拍卖", "treasury:treasurydirect": "美国财政部直接订阅拍卖数据",
        "ssga:spy": "标普基金每日持仓", "cboe:term_structure": "芝加哥期权交易所波动率期限结构",
        "squeezemetrics:DIX": "SqueezeMetrics 暗池指数与标普 Gamma（DIX / GEX）",
        "cftc:tff": "美国商品期货交易委员会金融期货报告", "cftc:disaggregated": "美国商品期货交易委员会分类报告",
        "crypto:BTC": "比特币永续合约资金费率", "crypto:ETH": "以太币永续合约资金费率",
    }
    if key in specific:
        return specific[key]
    if key.startswith("fed:h41:"):
        spec = CATALOG.get(id.split(":")[-1])
        return "联储周报 " + (spec.name_zh if spec else id.split(":")[-1])
    if provider == "cftc" and len(id.split(".")) == 3:
        market, category, side = id.split(".")
        zh, _ = CFTC_MARKET_NAMES.get(market, (market, market))
        group, _ = CFTC_CLASS_NAMES.get(category, (category, category))
        return f"{zh}{group}{({'net': '净仓', 'long': '多头', 'short': '空头'}).get(side, '持仓')}"
    if provider == "cboe":
        return f"芝加哥期权交易所 {id} 波动率数据"
    if provider == "yahoo":
        kind, _, symbol = id.partition(":")
        return f"雅虎财经{({'price': '行情', 'expirations': '期权到期日', 'options': '期权链'}).get(kind, '数据')} {symbol}"
    if provider == "crypto":
        return f"数字资产资金费率（{id.replace(':', '／')}）"
    return f"采集源（{key}）"


def _issue_label(row):
    error = row.error or ""
    if "缓存" in error:
        return "已启用缓存回退" if row.status == SourceStatus.CACHED else "缓存缺失、过期或无法写入"
    if "Timeout" in error or "timed out" in error.lower():
        return "上游响应超时"
    if match := re.search(r"(?<!\d)(4\d\d|5\d\d)\s+(?:Client|Server|error)", error, re.I):
        return f"上游接口返回 HTTP {match.group(1)}"
    if error:
        return "上游请求或数据解析异常"
    if row.status == SourceStatus.LIVE and row.source.startswith("fred:"):
        spec = CATALOG.get(row.source.removeprefix("fred:"))
        if spec and spec.discontinued_after is not None:
            return "历史归档（官方已停更）"
    if row.delay_days is not None and row.delay_days < 0:
        if row.status == SourceStatus.LIVE and scheduled_future_window(row.source) > 0:
            return "已排期生效"
        if row.status == SourceStatus.STALE:
            return "未来生效日超出前瞻窗口" if scheduled_future_window(row.source) > 0 else "异常未来观测日"
    return "超过鲜度门槛" if row.status == SourceStatus.STALE else ""


def _source_freshness_cadence(key: str, frequency: str) -> FreshnessCadence | None:
    if not frequency.startswith(("Daily", "日频")):
        return None
    provider, _, ident = key.partition(":")
    if provider == "fred":
        spec = CATALOG.get(ident)
        if ident == "IOER" or (spec is not None and (spec.discontinued_after is not None or spec.batch_lagged)):
            return None
        return "t_plus_1"
    if provider in {"nyfed", "treasury", "ssga"} or key in {"fed:iorb", "cboe:VIX"}:
        return "t_plus_1"
    return "same_day"


def _health_table(health, market_close_date):
    rows = []
    for key, row in sorted(health.items()):
        cadence = _source_freshness_cadence(key, row.frequency)
        assessment = assess_market_lag(row.observation_date, market_close_date, cadence=cadence)
        rows.append({
            "id": key, "name_zh": _source_label(key), "status": row.status.value,
            "status_zh": row.status.label_zh, "color": _COLORS[row.status],
            "observation_date": row.observation_date, "fetched_at": row.fetched_at,
            "checked_at": row.checked_at, "delay_days": row.delay_days,
            "provenance": row.provenance,
            "lag_calendar_days": assessment.lag_calendar_days,
            "lag_business_days": assessment.lag_business_days,
            "lagging_market_close": assessment.lagging_market_close,
            "freshness_tier": assessment.freshness_tier,
            "freshness_cadence": assessment.freshness_cadence,
            "lag_calendar_noise_skipped": assessment.lag_calendar_noise_skipped,
            # 采集异常详情保留在本地健康状态中。
            "issue_zh": _issue_label(row), "diagnostic": None,
        })
    summary = {status.value: sum(row.status == status for row in health.values()) for status in SourceStatus}
    return {"summary": summary, "total": len(rows), "rows": rows}


def _code_ref(id: str, name_en: str) -> str | None:
    ref = _CUSTOM_CODE_REF.get(id)
    if ref is None and id in CATALOG:
        ref = id
    if not ref:
        return None
    if re.search(rf"(?<![A-Za-z0-9]){re.escape(ref)}(?![A-Za-z0-9])", name_en or "", re.I):
        return None
    return ref


def _card(metric: Indicator, health, *, display=None, explanation=None):
    id = metric.id
    candidates = (f"nyfed:{id}", "fed:iorb", f"fred:{id}") if id == "IORB" else (f"nyfed:{id}", f"fed:h41:{id}", f"fred:{id}")
    if metric.available and metric.source_status == SourceStatus.LIVE and metric.observation_date is not None:
        valid = [health[key] for key in candidates if key in health
                 and health[key].observation_date == metric.observation_date
                 and health[key].status in (SourceStatus.LIVE, SourceStatus.CACHED)]
        if valid and valid[0].status == SourceStatus.CACHED:
            metric = replace(metric, source_status=SourceStatus.CACHED)
    what, current = explain_metric(metric) if explanation is None else explanation
    return {
        "id": id, "name_zh": metric.name_zh, "name_en": metric.name_en,
        "code_ref": _code_ref(id, metric.name_en),
        "state": metric.state.value, "state_zh": state_label(metric),
        "source_status": metric.source_status.value, "value": metric.value, "unit": metric.unit,
        "display_value": display if display is not None else format_value(metric.value, metric.unit),
        "observation_date": metric.observation_date, "fetched_at": metric.fetched_at, "reason": metric.reason,
        "color": "gray" if metric.source_status in (SourceStatus.CACHED, SourceStatus.STALE) else metric.state.color,
        "percentile": metric.percentile, "zscore": metric.zscore,
        "details": {key: value for key, value in metric.details.items() if key not in _HISTORY_DETAILS},
        "explanation": {"what": what, "current": current},
    }


def _text_card(id, name, display, current, *, name_en="", code_ref=None, state="context", state_zh="摘要"):
    return {"id": id, "name_zh": name, "name_en": name_en, "code_ref": code_ref,
            "state": state, "state_zh": state_zh, "source_status": "live",
            "color": "gray", "value": None, "unit": "", "display_value": display,
            "observation_date": None, "fetched_at": None, "reason": current,
            "percentile": None, "zscore": None, "details": {},
            "explanation": {"what": WHAT_TO_WATCH[id], "current": current}}


def _stage_view(stage):
    record = asdict(stage)
    state = stage.status.value
    if not stage.evaluable_count and not any(item.state.value == "on" for item in stage.hard_triggers):
        state = "unavailable"
    record.update(status=state, status_zh=STAGE_STATES[state])
    for key in ("signals", "hard_triggers"):
        for signal in record[key]:
            signal["state_zh"] = SIGNAL_STATES[signal["state"].value]
    what, current = explain_stage(stage)
    record["explanation"] = {"what": what, "current": current}
    return record


def _positions(metrics):
    by_id = metrics.positions
    for market in (*TFF_MARKETS.values(), *DISAGGREGATED_MARKETS.values()):
        groups = ("asset_managers", "leveraged_funds") if market in TFF_MARKETS.values() else ("managed_money",)
        for group in groups:
            id = f"{market}.{group}.net"
            zh, en = CFTC_MARKET_NAMES[market]
            zh_group, en_group = CFTC_CLASS_NAMES[group]
            yield by_id.get(id) or indicator(id, metrics.as_of, None, state=UNAVAILABLE, age=15,
                                             names=(f"{zh}{zh_group}净持仓", f"{en} {en_group} net position"))


def build_view_model(
    metrics: DashboardMetrics, inputs: MetricsInputs, health: Mapping[str, SourceHealthRecord], *,
    built_at: datetime, chain_events=(), fixture: bool = False,
) -> dict:
    """返回版本化的看板字典，日期为 ISO 字符串、无非有限数值。"""
    charts = build_charts(metrics, inputs)
    modules = []
    close = metrics.market_close_date
    t_plus_1_cards = {"FSI", "funding_price", "NYFED_REPO", "funding_locus", "secured_median", "repo_tail",
                      "HY_IG", "CCC_BB", "CP_TBILL", "TBILL_SOFR", "DGS2_VOL", "DGS10_VOL"}
    same_day_cards = {"vix_inversion", "sector_correlation"}
    t_plus_1_modules = {"spy-concentration"}
    same_day_modules = {"ai-breadth", "market-tape", "dealer-gex", "dark-pool-dix", CREDIT_ID, AI_ID}

    def module(id, section, title, title_en, cards=(), chart_ids=(), **data):
        serialized = [item if isinstance(item, dict) else _card(item, health) for item in cards]
        for card in serialized:
            key = card["id"]
            spec = CATALOG.get(key)
            if id in same_day_modules or key in same_day_cards:
                cadence: FreshnessCadence | None = "same_day"
            elif (id in t_plus_1_modules or key in t_plus_1_cards or card.get("mixed_cadence")
                  or spec and spec.frequency.startswith("Daily") and not spec.discontinued_after and not spec.batch_lagged):
                cadence = "t_plus_1"
            else:
                cadence = None
            assessment = assess_market_lag(
                card["observation_date"], close,
                cadence=cadence,
                exclude_calendar_noise=(key == "funding_price"),
                calendar_noise=metrics.funding.calendar_noise.keys() if key == "funding_price" else (),
            )
            card.update(
                lag_calendar_days=assessment.lag_calendar_days,
                lag_business_days=assessment.lag_business_days,
                lagging_market_close=assessment.lagging_market_close,
                freshness_tier=assessment.freshness_tier,
                freshness_cadence=assessment.freshness_cadence,
                lag_calendar_noise_skipped=assessment.lag_calendar_noise_skipped,
            )
        item = {"id": id, "section": section, "title_zh": title, "title_en": title_en,
                "cards": serialized, "chart_ids": tuple(chart_ids), "data": data, "market_close_date": close}
        modules.append(item)
        return item

    metrics_day = metrics.as_of
    chain = metrics.chain
    module("fragility-chain", "overview", "五阶段脆弱性传导链", "Five-Stage Fragility Chain", (chain.headline,),
           stages=tuple(_stage_view(stage) for stage in chain.stages), events=chain_events,
           state_known=chain.state_known)
    module("fsi", "overview", "资金压力指数（FSI）", "Funding Stress Index (FSI)", (metrics.fsi.headline,),
           ("fsi-history", "fsi-comparison"), history=metrics.fsi.history, warning_levels=(60, 80, 95))
    recent = metrics.recent_changes
    module("recent-changes", "overview", "近期变化", "What Changed (7D)",
           (_text_card("recent_changes", "过去七天的变化", f"{len(recent.transitions)} 项迁移",
                       f"记录 {len(recent.transitions)} 项状态迁移与 {len(recent.unusual_moves)} 项显著异动。",
                       name_en="7-Day State Transitions"),
            *recent.unusual_moves), recent=recent)
    takeaway = key_takeaway(metrics)
    module("key-takeaway", "overview", "核心结论", "Key Takeaway",
           (_text_card("takeaway", "当前市场压力摘要", takeaway, takeaway_context(metrics),
                       name_en="Key Takeaway"),), summary_zh=takeaway)
    lpi = metrics.lpi
    factor_dates = lpi.headline.details.get("factor_observation_dates", {})
    latest_factors = {id: max(dates.values(), default=None) for id, dates in factor_dates.items()}
    module("lpi", "backdrop", "流动性压力指数（LPI）", "Liquidity Pressure Index (LPI)", (lpi.headline,),
           ("lpi-history", "lpi-factors"),
           common_as_of_week=lpi.common_as_of_week, factor_observation_dates=latest_factors,
           history=lpi.history, stale=lpi.stale, band_zh=lpi.band.label_zh if lpi.band else "不可用")
    sample_count = sum(item.sample_count for item in metrics.tail_returns if item.horizon_weeks == 4)
    module("tail-returns", "backdrop", "流动性压力与随后收益", "LPI Conditional Tail Returns",
           (_text_card("tail_returns", "条件尾部收益", f"{sample_count} 个四周样本",
                       f"有 {sample_count} 个可计算四周收益的历史样本。",
                       name_en="Conditional Tail Outcomes"),),
           collapsed=True, table=tuple({**asdict(item), "band_zh": item.band.label_zh} for item in metrics.tail_returns))
    f = metrics.funding
    leg_cards = [_card(leg.metric, health) for leg in (f.price, f.reserves, f.tga)]
    for card, leg in zip(leg_cards, (f.price, f.reserves, f.tga)):
        card.update(leg_status=leg.status.value, leg_status_zh=leg.status.label_zh, active=leg.active,
                    mixed_cadence=leg.mixed_cadence)
    module("funding-pressure", "conditions", "美元融资压力三腿共振",
           "Dollar Funding Pressure (SOFR − IORB · Reserves · TGA)",
           (f.headline, *leg_cards), FUNDING_CHARTS, active_count=f.active_count,
           incomplete_data=f.incomplete_data, calendar_noise=f.calendar_noise,
           transmission_zh="财政部账户吸收资金，可能使银行准备金减少，并推高隔夜融资相对准备金的成本。")
    module("reserves-gdp", "conditions", "准备金占 GDP 比重", "Reserves / GDP", (f.reserves_gdp,),
           ("reserves-gdp-history",))
    module("nyfed-repo", "conditions", "纽约联储回购接纳量", "NY Fed Repo Accepted", (f.nyfed_repo,),
           ("repo-acceptance",))
    locus = metrics.locus
    tail = metrics.fsi.components["tail"]
    module("funding-locus", "conditions", "融资明细与官方兜底工具", "Funding Locus & Backstops",
           (locus.headline, locus.secured_median, *(locus.spreads[id] for id in FUNDING_RATES),
            *(locus.volumes[id] for id in FUNDING_VOLUMES),
            replace(tail, id="repo_tail", name_zh="回购成交尾差"), *metrics.backstops.indicators.values()),
           ("locus-spreads", "locus-volume", "repo-tail-history", "backstop-history"), locus=locus.locus)
    module("balance-sheet", "conditions", "联储资产负债表与净流动性", "Fed Balance Sheet & Net Liquidity",
           tuple(metrics.balance.indicators.values()), ("net-liquidity-history", "liquidity-contributions", "rmp-history"))
    credit = module("credit", "conditions", "信用利差与金融条件", "Credit Spreads & Financial Conditions",
                    tuple(metrics.credit.indicators.values()),
                    ("credit-oas", "credit-spreads", "financial-conditions", "credit-effective-yields"),
                    oas_ids=OAS_IDS, effective_yield_ids=tuple(EFFECTIVE_YIELDS))
    anchors = [card for card in credit["cards"] if card["id"] in EFFECTIVE_YIELDS]
    confirmed = len(chain.headline.details.get("confirmed_stages", ()))
    lines = [{"target": "fragility-chain", "name_zh": "系统流动性传导链", "name_en": "System Liquidity",
              "state_zh": state_label(chain.headline), "color": chain.headline.state.color,
              "summary": f"{confirmed}/5 阶段确认" + ("" if chain.state_known else " · 部分待补验")}]
    for track in (metrics.corporate_private_credit, metrics.ai_capex_sensitivity):
        head = track.headline
        counts = head.details
        display = f"{counts['active_count']}/{counts['evaluable_count']} 项触发"
        headline = _card(head, health, display=display,
                         explanation=(WHAT_TO_WATCH[head.id], head.reason))
        chart_ids = [head.id + "-relative", head.id + "-counts"]
        if head.id == AI_ID:
            chart_ids.append("ai-stress-breadth")
        section = "conditions" if head.id == CREDIT_ID else "crowding"
        module(head.id, section, head.name_zh, head.name_en, (headline, *track.signals.values()), chart_ids,
               effective_yields=anchors if head.id == CREDIT_ID else [], **counts)
        lines.append({"target": head.id, "name_zh": head.name_zh, "name_en": head.name_en,
                      "state_zh": headline["state_zh"], "color": headline["color"], "summary": display,
                      "observation_date": headline["observation_date"],
                      "lagging_market_close": headline["lagging_market_close"],
                      "lag_calendar_days": headline["lag_calendar_days"],
                      "lag_business_days": headline["lag_business_days"],
                      "freshness_tier": headline["freshness_tier"],
                      "freshness_cadence": headline["freshness_cadence"],
                      "lag_calendar_noise_skipped": headline["lag_calendar_noise_skipped"],
                      "partial": bool(counts["missing"])})
    module("parallel-overview", "overview", "三线并行风险总览", "Risk Overview", lines=lines)
    rate_order = (*RATE_IDS, "DGS10_VOL", "DGS2_VOL")
    rates_mod = module("rates", "conditions", "利率与期限溢价", "Rates & Term Premium",
                       tuple(metrics.rates.indicators[id] for id in rate_order),
                       ("rate-curve", "rate-spreads", "real-inflation", "rate-volatility", "dollar-index", "bank-holdings"))
    for card in rates_mod["cards"]:
        if card["id"] == "T10Y2Y":
            card["explanation"]["current"] = explain_yield_curve_card(
                metrics.yield_curve_alert, card["explanation"]["current"],
            )
            break
    module("cftc-positioning", "crowding", "期货净仓与美债基差代理", "CFTC Positioning & Basis-Trade Proxy",
           (metrics.basis, *_positions(metrics)), ("cftc-heat", "basis-history"))
    concentration = metrics.spy_concentration
    module("spy-concentration", "crowding", "标普 500 基金持仓集中度", "S&P 500 Concentration (SPY)",
           (concentration.top5, concentration.top10),
           ("spy-concentration-history",), sample_count=concentration.sample_count,
           sample_label_zh=(f"历史样本累积中（{concentration.sample_count}/60 天）" if concentration.insufficient_60_days
                            else f"已累积 {concentration.sample_count} 个持仓日"))
    ai = metrics.ai_breadth
    module("ai-breadth", "crowding", "AI 龙头广度与相对强弱", "AI Breadth & Relative Strength",
           (ai.above_50, ai.above_200, *ai.relative_strength.values()),
           ("ai-relatives",), note_zh="按当前选定的成分篮子回看，存在幸存者偏差。")
    tape = metrics.tape
    module("market-tape", "amplifiers", "市场盘面", "Market Tape",
           (*tape.ratios.values(), tape.spy_volume, *tape.commodities.values()),
           ("tape-relatives",))
    gex = metrics.dealer_gex
    module("dealer-gex", "amplifiers", "做市商 Gamma 敞口", "Dealer Gamma Exposure (GEX)",
           tuple(reading.metric for reading in gex.values()),
           ("gex-spy", "gex-qqq"), cached={id: reading.cached for id, reading in gex.items()})
    dix, sm_gex = metrics.dark_pool.dix, metrics.dark_pool.sm_gex
    dix_card = _card(dix, health, display=f"{dix.value:.1f}%" if dix.value is not None else None)
    sm_gex_card = _card(sm_gex, health, display=format_bn_usd_cn(sm_gex.value, signed=True) if sm_gex.value is not None else None)
    module("dark-pool-dix", "amplifiers", "暗池资金承接（DIX）", "Dark Pool Index & SPX Gamma (SqueezeMetrics)",
           (dix_card, sm_gex_card), ("dark-pool-dix-chart",))
    recovery = metrics.recovery
    module("recovery", "amplifiers", "去杠杆出清与恢复信号", "De-leveraging Recovery Signals",
           (recovery.headline, *(vote.metric for vote in recovery.votes.values())),
           ("vix-curve", "crypto-history", "ndx-history", "sector-correlation"),
           confirmed=recovery.confirmed, evaluable=recovery.evaluable,
           votes={id: vote.confirmed for id, vote in recovery.votes.items()},
           counting_rule_zh="只计可评估的五项信号，做市商 Gamma 敞口用于描述放大风险。")
    calendar = metrics.calendar
    module("liquidity-calendar", "calendar-health", "未来 120 天流动性压力日历", "120-Day Liquidity Calendar",
           (_text_card("liquidity_calendar", "流动性事件", f"{len(calendar.events)} 项",
                       f"窗口内有 {len(calendar.events)} 项事件，季末和再融资结算计双倍权重。",
                       name_en="Upcoming Liquidity Events"),),
           ("liquidity-calendar-chart",), starts=calendar.starts, ends=calendar.ends,
           weeks=calendar.weeks, events=tuple({**asdict(item), "status_zh": item.status.label_zh} for item in calendar.events))
    module_ids = {id: [] for id, *_ in SECTIONS}
    for item in modules:
        module_ids[item["section"]].append(item["id"])
    # 研报与健康表分别读取顶层 ai_summary 和 health。
    module_ids["overview"].insert(0, "ai-summary")
    module_ids["calendar-health"].append("data-health")
    model = {
        "schema_version": 1, "title_zh": "美股与美元流动性脆弱性看板", "as_of": metrics_day,
        "market_close_date": close, "market_close_symbol": metrics.market_close_symbol,
        "built_at": {"utc": built_at.astimezone(UTC), "beijing": built_at.astimezone(BEIJING)},
        "mode": "fixture" if fixture else "live",
        "mode_label_zh": "离线演练数据" if fixture else "公开来源数据",
        "disclaimer_zh": "本看板衡量市场脆弱性和压力确认程度，仅供数据研究参考。读数不构成投资建议或涨跌预测。",
        "sections": tuple(
            {"id": id, "title_zh": name_zh, "title_en": name_en, "tag": tag, "desc": desc, "module_ids": module_ids[id]}
            for id, name_zh, name_en, tag, desc in SECTIONS
        ),
        "modules": modules, "charts": charts,
        "yield_curve_alert": metrics.yield_curve_alert,
        "chart_interactions": {"funding_charts": FUNDING_CHARTS, "funding_ranges": date_ranges(metrics_day)},
        "health": _health_table(health, close),
    }
    return json_value(model)
