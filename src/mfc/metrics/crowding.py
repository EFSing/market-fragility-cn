from dataclasses import dataclass
from datetime import date
from statistics import mean

import pandas as pd

from mfc.models import SeriesPoint
from mfc.sources.ssga import SpyConcentrationHistory
from mfc.sources.yahoo import AI_TICKERS, PriceBar

from ._inputs import SeriesMap, bars_by_day, dated, finite, indicator, most_recent
from .stats import CONTEXT, NORMAL, UNAVAILABLE, WATCH, Indicator, causal_percentile, moving_average

CFTC_MARKET_NAMES = {
    "UST2Y": ("2 年美债", "US Treasury 2Y"), "UST5Y": ("5 年美债", "US Treasury 5Y"),
    "UST10Y": ("10 年美债", "US Treasury 10Y"), "NDX": ("纳斯达克 100", "Nasdaq 100"),
    "SP500": ("标普 500", "S&P 500"), "WTI": ("WTI 原油", "WTI crude oil"),
    "GOLD": ("黄金", "Gold"), "NATGAS": ("天然气", "Natural gas"), "COPPER": ("铜", "Copper"),
}
CFTC_CLASS_NAMES = {
    "asset_managers": ("资管机构", "asset managers"), "leveraged_funds": ("杠杆基金", "leveraged funds"),
    "managed_money": ("管理基金", "managed money"),
}


def cftc_positions(series: SeriesMap, *, as_of: date, min_obs: int = 52) -> dict[str, Indicator]:
    items = {}
    for id, source in series.items():
        parts = id.split(".")
        if len(parts) != 3 or parts[2] != "net":
            continue
        market, category, _ = parts
        m_zh, m_en = CFTC_MARKET_NAMES.get(market, (market, market))
        c_zh, c_en = CFTC_CLASS_NAMES.get(category, (category, category))
        points = dated(source, as_of)
        data = pd.Series([point.value for point in points.values()], dtype=float)
        pct = finite(causal_percentile(data, min_obs=min_obs)[-1]) if len(data) else None
        prior = data.shift().rolling(156)
        std = prior.std(ddof=0)
        deviation = data - prior.mean()
        scores = (deviation / std.where(std > 0)).mask((std == 0) & (deviation.abs() < 1e-12), 0)
        z = finite(scores.iloc[-1]) if len(data) else None
        items[id] = indicator(id, as_of, most_recent(points), names=(f"{m_zh}{c_zh}净持仓", f"{m_en} {c_en} net positions"),
                              unit="张", age=source.max_age_days, percentile=pct, zscore=z,
                              reason="净持仓扩展分位与前 156 周标准分",
                              details={"observations": len(points)})
    return items


def basis_trade_proxy(series: SeriesMap, *, as_of: date, min_obs: int = 52, min_tenors: int = 2) -> Indicator:
    by_day = {}
    for tenor in ("UST2Y", "UST5Y", "UST10Y"):
        scores = []
        for side in ("asset_managers.long", "leveraged_funds.short"):
            points = dated(series.get(f"{tenor}.{side}"), as_of)
            ranks = causal_percentile([point.value for point in points.values()], min_obs=min_obs)
            scores.append({day: (float(rank), points[day].fetched_at)
                           for day, rank in zip(points, ranks) if finite(rank) is not None})
        buys, shorts = scores
        for day in buys.keys() & shorts.keys():
            by_day.setdefault(day, {})[tenor] = (mean((buys[day][0], shorts[day][0])),
                                                max(buys[day][1], shorts[day][1]))
    history = {}
    for day, rows in sorted(by_day.items()):
        if len(rows) >= min_tenors:
            history[day] = SeriesPoint(day, mean(value for value, _ in rows.values()),
                                       max(fetched for _, fetched in rows.values()))
    point = most_recent(history)
    tenors = tuple(by_day[point.observation_date]) if point else ()
    return indicator("basis_trade", as_of, point, names=("美债基差交易代理", "Treasury basis-trade proxy"),
                     age=15, unit="分", state=WATCH if point and point.value >= 80 else NORMAL,
                     reason="各期限同周资管多头与杠杆基金空头分位均值",
                     details={"tenors": tenors, "history": tuple(history.values())})


@dataclass(frozen=True, slots=True)
class SpyConcentrationResult:
    top5: Indicator
    top10: Indicator
    sample_count: int
    insufficient_60_days: bool


def spy_concentration(history: SpyConcentrationHistory | None, *, as_of: date) -> SpyConcentrationResult:
    rows = {row.observation_date: row for row in history.observations if row.observation_date <= as_of} if history else {}
    items = [rows[day] for day in sorted(rows)]
    latest = items[-1] if items else None
    metrics = []
    for n in (5, 10):
        values = [getattr(row, f"top{n}_percent") for row in items]
        rank = finite(causal_percentile(values, min_obs=60)[-1]) if values else None
        point = SeriesPoint(latest.observation_date, values[-1], latest.fetched_at) if latest else None
        metrics.append(indicator(
            f"spy_top{n}", as_of, point, names=(f"SPY 前 {n} 大持仓权重", f"SPY top {n} holdings weight"),
            unit="%", age=7, state=CONTEXT if rank is None else WATCH if rank >= 95 else NORMAL,
            percentile=rank, reason="满 60 个有效持仓日后计算扩展分位" if rank is None else "集中度扩展分位",
            details={"sample_count": len(items), "insufficient_60_days": len(items) < 60},
        ))
    return SpyConcentrationResult(*metrics, len(items), len(items) < 60)


def price_ratio(bars: dict[str, tuple[PriceBar, ...]], numerator: str, denominator: str, as_of: date):
    one = bars_by_day(bars.get(numerator, ()), as_of, adjusted=True)
    two = bars_by_day(bars.get(denominator, ()), as_of, adjusted=True)
    return {day: SeriesPoint(day, one[day].value / two[day].value,
                             max(one[day].fetched_at, two[day].fetched_at))
            for day in sorted(one.keys() & two.keys())}


@dataclass(frozen=True, slots=True)
class AiBreadth:
    above_50: Indicator
    above_200: Indicator
    relative_strength: dict[str, Indicator]
    history: pd.DataFrame


def ai_breadth(bars: dict[str, tuple[PriceBar, ...]], *, as_of: date) -> AiBreadth:
    members = {id: bars_by_day(bars.get(id, ()), as_of, adjusted=True) for id in AI_TICKERS}
    prices = pd.DataFrame({id: {day: p.value for day, p in rows.items()}
                           for id, rows in members.items()}, dtype=float).sort_index()
    breadth = pd.DataFrame(index=prices.index)
    metrics = []
    for window in (50, 200):
        average = prices.apply(lambda closes: closes.dropna().rolling(window).mean().reindex(prices.index))
        above = prices.gt(average).where(average.notna()).astype(float)
        breadth[f"above_{window}_pct"] = above.mean(axis=1) * 100
        breadth[f"count_{window}"] = above.count(axis=1)
        evaluated = []
        for symbol, rows in members.items():
            latest = most_recent(rows)
            if latest and (as_of - latest.observation_date).days <= 5:
                flag = above.at[latest.observation_date, symbol]
                if pd.notna(flag):
                    evaluated.append((symbol, latest, bool(flag)))
        hits = sum(above for _, _, above in evaluated)
        point = (SeriesPoint(min(item.observation_date for _, item, _ in evaluated), 100 * hits / len(evaluated),
                             max(item.fetched_at for _, item, _ in evaluated)) if evaluated else None)
        metrics.append(indicator(
            f"ai_breadth_{window}", as_of, point, names=(f"AI 篮子站上 {window} 日均线比例", f"AI breadth above {window}D MA"),
            unit="%", reason="仅计有足够历史且新鲜的篮子成分",
            details={"above": hits, "evaluable": len(evaluated), "basket_size": len(AI_TICKERS),
                     "members": tuple((id, above) for id, _, above in evaluated)},
        ))
    changes = prices.pct_change(20, fill_method=None)
    breadth["deep_drop_pct"] = changes.le(-.10 + 1e-12).where(changes.notna()).mean(axis=1) * 100
    breadth["count_20"] = changes.count(axis=1)
    relatives = {}
    for symbol in ("SMH", "SOXX"):
        ratios = price_ratio(bars, symbol, "SPY", as_of)
        values = [point.value for point in ratios.values()]
        latest = most_recent(ratios)
        relatives[symbol] = indicator(
            f"{symbol}_SPY", as_of, latest, names=(f"{symbol} 相对 SPY 强弱", f"{symbol}/SPY relative strength"),
            unit="比值", reason="同日调整收盘价比值",
            details={"ma_50": finite(moving_average(values, 50)[-1]) if values else None,
                     "ma_200": finite(moving_average(values, 200)[-1]) if values else None,
                     "return_60_pct": 100 * (values[-1] / values[-61] - 1) if len(values) >= 61 else None},
        )
    return AiBreadth(*metrics, relatives, breadth)
