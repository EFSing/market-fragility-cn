"""Independent, close-aligned market proxies. Each row uses only observations through that session."""
from dataclasses import dataclass
from datetime import date

import pandas as pd

from mfc.models import SeriesPoint
from mfc.sources.yahoo import AI_TICKERS, PARALLEL_TICKERS

from ._inputs import bars_by_day, finite, indicator
from .crowding import AiBreadth
from .stats import ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, Indicator, causal_percentile

HEAVY_CAPEX = ("ORCL", "VRT", "ETN", "PWR", "CEG", "DELL", "SMCI")
HYPERSCALERS = ("MSFT", "GOOGL", "AMZN", "META")
CREDIT_ID = "corporate-private-credit"
AI_ID = "ai-capex-sensitivity"
TRACK_LABELS = {
    CREDIT_ID: ("平静", "局部观察", "信用承压", "扩散预警"),
    AI_ID: ("平静", "内部分化", "产业承压", "链条收缩"),
}
NAMES = {
    CREDIT_ID: ("企业与非银信用压力", "Corporate & Private Credit Stress"),
    AI_ID: ("AI 算力与基建融资敏感代理", "AI Capex & Financing Sensitivity"),
    "HYG_IEI": ("高收益债相对中期美债", "High Yield vs Intermediate Treasuries"),
    "HYG_LQD": ("高收益债相对投资级债", "High Yield vs Investment Grade"),
    "BIZD_SPY": ("上市私人信贷机构相对大盘", "Private Credit BDCs vs SPY"),
    "BKLN_IEI": ("杠杆贷款相对中期美债", "Leveraged Loans vs Intermediate Treasuries"),
    "BANK_SPILLOVER": ("商业与区域银行外溢验证", "Bank Spillover · KBE & KRE"),
    "AI_CAPEX_VS_HYPERSCALER": ("重资产 AI 基建相对现金流大厂", "Heavy Capex vs Hyperscalers"),
    "DC_REIT_SPY": ("数据中心地产信托相对大盘", "Datacenter REITs vs SPY"),
    "SMH_SPY_STRESS": ("半导体相对大盘动量", "Semiconductor Relative Momentum"),
    "AI_BREADTH_STRESS": ("AI 广度与深跌扩散", "AI Breadth & Drawdown Diffusion"),
}
RATIO_RULE = "比值越低表示相对走弱。20 日相对收益为负，且其倒向三年分位达到 80 时触发"


@dataclass(frozen=True, slots=True)
class StressTrack:
    headline: Indicator
    signals: dict[str, Indicator]
    history: pd.DataFrame


def equal_weight_nav(prices: pd.DataFrame) -> pd.Series:
    """Start at 100. Rebalance only at complete closes, holding across missing sessions."""
    common = prices.dropna()
    returns = common.pct_change(fill_method=None).mean(axis=1)
    if not returns.empty:
        returns.iloc[0] = 0.0
    return (100 * (1 + returns).cumprod()).reindex(prices.index)


def _percentile(values, *, low=False):
    ranks = pd.Series(causal_percentile(values, window=756, min_obs=250), index=values.index)
    return 100 - ranks if low else ranks


def _relative(ratio, *, require_60=False):
    frame = pd.DataFrame({"value": ratio})
    frame["change_20_pct"] = ratio.pct_change(20, fill_method=None) * 100
    frame["percentile"] = _percentile(frame.change_20_pct, low=True)
    active = (frame.change_20_pct < 0) & (frame.percentile >= 80)
    ready = frame.percentile.notna() & frame.change_20_pct.notna()
    if require_60:
        frame["change_60_pct"] = ratio.pct_change(60, fill_method=None) * 100
        active &= frame.change_60_pct < 0
        ready &= frame.change_60_pct.notna()
    frame["vote"] = active.where(ready).astype(float)
    return frame


def _bank(prices):
    ratios = prices[["KBE", "KRE"]].div(prices.SPY, axis=0)
    changes = ratios.pct_change(20, fill_method=None) * 100
    drawdowns = (ratios / ratios.rolling(20).max() - 1) * 100
    ranks = changes.apply(lambda series: _percentile(series, low=True))
    frame = pd.DataFrame({
        "value": drawdowns.max(axis=1, skipna=False),
        "change_20_pct": changes.max(axis=1, skipna=False),
        "percentile": ranks.min(axis=1, skipna=False),
    })
    for symbol in ratios:
        frame[f"{symbol}_SPY"] = ratios[symbol]
        frame[f"{symbol}_return_20_pct"] = changes[symbol]
        frame[f"{symbol}_drawdown_20_pct"] = drawdowns[symbol]
    ready = frame[["value", "change_20_pct", "percentile"]].notna().all(axis=1)
    active = (frame.value <= -3) & (frame.change_20_pct < 0) & (frame.percentile >= 80)
    frame["vote"] = active.where(ready).astype(float)
    return frame


def _breadth(history):
    complete = history[["count_20", "count_50", "count_200"]].eq(len(AI_TICKERS)).all(axis=1)
    frame = history[["deep_drop_pct", "above_50_pct", "above_200_pct"]].where(complete, axis=0).copy()
    frame["value"] = frame.deep_drop_pct
    frame["change_20_pp"] = frame.value.diff(20)
    frame["percentile"] = _percentile(frame.value)
    active = (frame.value >= 25) & (frame.above_50_pct < 50) & (frame.above_200_pct < 50)
    frame["vote"] = active.where(frame.value.notna()).astype(float)
    return frame


def track_state(active, evaluable):
    if evaluable < 3:
        return UNAVAILABLE
    return (NORMAL, WATCH, ELEVATED, STRESS)[min(active, 3)]


def _track(id, definitions, sources, as_of):
    signals, votes, history = {}, {}, {}
    for key, frame, symbols, unit, rule in definitions:
        votes[key] = frame.vote
        history[key] = frame.value
        if key == "BANK_SPILLOVER":
            for bank in ("KBE", "KRE"):
                history[f"{bank}_SPY"] = frame[f"{bank}_SPY"]
        if key == "AI_BREADTH_STRESS":
            history.update({col: frame[col] for col in ("above_50_pct", "above_200_pct")})
        day = frame.value.last_valid_index()
        point, vote, rank = None, None, None
        details = {}
        if day is not None:
            row = frame.loc[day]
            fetched = max(sources[s][day].fetched_at for s in symbols)
            point = SeriesPoint(day, float(row.value), fetched)
            vote = bool(row.vote) if pd.notna(row.vote) else None
            rank = finite(row.percentile)
            details = {k: finite(v) for k, v in row.items() if k not in {"value", "vote", "percentile"}}
        state = UNAVAILABLE if vote is None else WATCH if vote else NORMAL
        if key == "AI_CAPEX_VS_HYPERSCALER":
            details.update(heavy_capex=HEAVY_CAPEX, hyperscalers=HYPERSCALERS)
        signals[key] = indicator(key, as_of, point, names=NAMES[key], unit=unit, state=state, percentile=rank,
                                 reason=rule, details={**details, "active": vote, "symbols": symbols})

    daily_votes = pd.DataFrame(votes)
    evaluable = daily_votes.count(axis=1)
    active = daily_votes.sum(axis=1, min_count=1)
    history.update(active_count=active, evaluable_count=evaluable.where(evaluable > 0))
    history = pd.DataFrame(history)
    # Use exactly the votes on the latest observation day, never a mixture of last-known votes.
    day = max((s.observation_date for s in signals.values() if s.observation_date), default=None)
    count, total, point = 0, 0, None
    if day is not None:
        total = int(evaluable.loc[day])
        count = int(active.loc[day]) if total else 0
        stamp = max(signal.fetched_at for signal in signals.values() if signal.observation_date == day)
        point = SeriesPoint(day, count, stamp)
    state = track_state(count, total)
    label = TRACK_LABELS[id][min(count, 3)] if state != UNAVAILABLE else "资料不足"
    triggered = [k for k in signals if day is not None and daily_votes.at[day, k] == 1]
    missing = [k for k in signals if day is None or pd.isna(daily_votes.at[day, k])]
    reason = f"{count}/{total} 项同日可评估信号触发"
    if triggered:
        reason += "，" + "、".join(NAMES[k][0] for k in triggered)
    if missing:
        reason += "。待补验或历史不足：" + "、".join(NAMES[k][0] for k in missing)
    headline = indicator(id, as_of, point, names=NAMES[id], unit="项", state=state, reason=reason,
                         details={"active_count": count, "evaluable_count": total, "total_count": len(signals),
                                  "triggered": triggered, "missing": missing, "label_zh": label})
    return StressTrack(headline, signals, history)


def parallel_stress(bars, ai: AiBreadth, *, as_of: date) -> tuple[StressTrack, StressTrack]:
    symbols = (*PARALLEL_TICKERS, *AI_TICKERS, "SMH", "SPY")
    sources = {s: bars_by_day(bars.get(s, ()), as_of, adjusted=True) for s in symbols}
    px = pd.DataFrame({s: {d: p.value for d, p in rows.items()} for s, rows in sources.items()},
                      dtype=float).sort_index()
    credit = []
    for left, right in (("HYG", "IEI"), ("HYG", "LQD"), ("BIZD", "SPY"), ("BKLN", "IEI")):
        credit.append((f"{left}_{right}", _relative(px[left] / px[right]), (left, right), "比值", RATIO_RULE))
    credit.append(("BANK_SPILLOVER", _bank(px), ("KBE", "KRE", "SPY"), "%",
                   "两组银行相对大盘的 20 日收益均为负、倒向分位均达 80，且各自距 20 日高点均回撤至少 3%"))
    # Both legs must share rebalance dates. Never shrink the basket around a missing member.
    members = (*HEAVY_CAPEX, *HYPERSCALERS)
    common = px[list(members)].dropna()
    heavy = equal_weight_nav(common[list(HEAVY_CAPEX)])
    cash = equal_weight_nav(common[list(HYPERSCALERS)])
    capex = _relative((heavy / cash).reindex(px.index))
    capex["heavy_nav"], capex["hyperscaler_nav"] = heavy, cash
    reits = px[["DLR", "EQIX", "SPY"]].dropna()
    reit_ratio = reits.SPY
    if not reits.empty:
        spy_nav = 100 * reits.SPY / reits.SPY.iloc[0]
        reit_ratio = equal_weight_nav(reits[["DLR", "EQIX"]]) / spy_nav
    ai_definitions = [
        ("AI_CAPEX_VS_HYPERSCALER", capex, members, "比值", RATIO_RULE),
        ("DC_REIT_SPY", _relative(reit_ratio.reindex(px.index)), ("DLR", "EQIX", "SPY"), "比值", RATIO_RULE),
        ("SMH_SPY_STRESS", _relative(px.SMH / px.SPY, require_60=True), ("SMH", "SPY"), "比值",
         RATIO_RULE + "，且 60 日相对收益为负"),
        ("AI_BREADTH_STRESS", _breadth(ai.history.reindex(px.index)), AI_TICKERS, "%",
         "全篮子中 20 日跌幅达 10% 的成分至少占 25%，且站上 50 日和 200 日均线的比例均低于 50%"),
    ]
    return _track(CREDIT_ID, credit, sources, as_of), _track(AI_ID, ai_definitions, sources, as_of)
