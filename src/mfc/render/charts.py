from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import isfinite

from mfc.metrics._inputs import bars_by_day, dated, dollars, priority, spread
from mfc.metrics.conditions import FUNDING_RATES, FUNDING_VOLUMES, OAS_IDS
from mfc.metrics.crowding import price_ratio
from mfc.metrics.engine import merge_market_series
from mfc.metrics.stats import realized_vol_bp
from mfc.sources.fred_catalog import CATALOG

PALETTE = ("#57d4bd", "#7bafff", "#ffc37a", "#bd9dff", "#fa8b9f", "#9cdb7b", "#76d9ff")
WINDOWS = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}
FUNDING_CHARTS = ("funding-price-chart", "funding-reserves-chart", "funding-tga-chart")
MAX_CHART_POINTS = 1550


@dataclass(frozen=True, slots=True)
class Chart:
    id: str
    title: str
    data: list[dict]
    layout: dict


def date_ranges(as_of: date) -> dict[str, list[str]]:
    ranges = {}
    for key, months in WINDOWS.items():
        year, month = divmod(as_of.year * 12 + as_of.month - 1 - months, 12)
        start = date(year, month + 1, min(as_of.day, monthrange(year, month + 1)[1]))
        ranges[key] = [start.isoformat(), as_of.isoformat()]
    return ranges


def trace(name, pairs, *, kind="line", unit="", color=None):
    safe = [(x.isoformat() if isinstance(x, (date, datetime)) else x, float(y))
            for x, y in pairs if y is not None and isfinite(y)][-MAX_CHART_POINTS:]
    xs, ys = map(list, zip(*safe)) if safe else ([], [])
    entry = {"name": name, "x": xs, "y": ys, "hovertemplate": f"%{{x}} · {name} %{{y:,.2f}} {unit}<extra></extra>"}
    if kind == "bar":
        return {**entry, "type": "bar", "marker": {"color": color or PALETTE[0]}}
    mode = "markers" if kind == "open" else "lines"
    return {**entry, "type": "scatter", "mode": mode,
            "line": {"color": color or PALETTE[0], "width": 2},
            "marker": {"color": color or PALETTE[0], "size": 8,
                       "symbol": "circle-open" if kind == "open" else "circle"}}


def _layout(y_label, *, x_label="观测日", axis="date", height=265, range_=None, thresholds=(), shapes=(), stack=False):
    guides = [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": value, "y1": value,
               "line": {"dash": "dot", "width": 1.2, "color": color}} for value, color in thresholds]
    notes = [{"x": 1, "xref": "paper", "y": value, "text": label, "showarrow": False, "xanchor": "right",
              "yanchor": "bottom", "font": {"color": color, "size": 10}} for value, color, label in
             [(value, color, f"{value:g} {y_label}") for value, color in thresholds]]
    tickaxis = {"color": "#a5b4c9", "gridcolor": "#243044", "zerolinecolor": "#3b4860", "showline": False}
    x_axis = {**tickaxis, "title": {"text": x_label, "standoff": 10}, "type": axis, "nticks": 6,
              "fixedrange": axis == "category"}
    if axis == "date":
        x_axis.update(tickformat="%m月%d日", hoverformat="%Y年%m月%d日")
    if range_:
        x_axis["range"] = range_
    return {"height": height, "autosize": True, "margin": {"l": 67, "r": 28, "t": 15, "b": 55},
            "font": {"family": "Microsoft YaHei, PingFang SC, sans-serif", "color": "#cbd5e1", "size": 11},
            "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)",
            "showlegend": True, "legend": {"orientation": "h", "y": 1.02, "font": {"size": 10}},
            "xaxis": x_axis, "yaxis": {**tickaxis, "title": {"text": y_label, "standoff": 8}, "fixedrange": True,
                                     "automargin": True}, "shapes": [*shapes, *guides], "annotations": notes,
            "hovermode": "closest", "barmode": "relative" if stack else "group"}


def _chart(id, title, traces, unit, **kwargs):
    return Chart(id, title, [item for item in traces if item.get("x")], _layout(unit, **kwargs))


def _pairs(points, *, scale=1):
    rows = points.values() if isinstance(points, dict) else points
    return [(point.observation_date, point.value * scale) for point in rows]


def _bands():
    return [{"type": "rect", "xref": "paper", "x0": 0, "x1": 1, "y0": low, "y1": top, "layer": "below",
             "line": {"width": 0}, "fillcolor": color}
            for low, top, color in ((60, 80, "rgba(245,185,77,.08)"), (80, 95, "rgba(249,146,69,.10)"),
                                    (95, 100, "rgba(255,99,120,.12)"))]


def funding_charts(metrics, inputs, series=None) -> list[Chart]:
    series = merge_market_series(inputs) if series is None else series
    as_of = metrics.as_of
    ranges = date_ranges(as_of)
    funding = metrics.funding
    raw = funding.price.metric.details.get("raw_history", ())
    regular = _pairs(tuple(item for item in raw if item.observation_date not in funding.calendar_noise))
    markers = _pairs(tuple(item for item in raw if item.observation_date in funding.calendar_noise))
    scheduled = trace("日历扰动", markers, kind="open", unit="基点", color=PALETTE[2])
    if scheduled["x"]:
        scheduled["customdata"] = ["／".join(funding.calendar_noise[date.fromisoformat(day)]) for day in scheduled["x"]]
        scheduled["hovertemplate"] = "%{x} · %{customdata} · %{y:.2f} 基点<extra></extra>"
    reserves = priority(dollars(inputs.h41.get("WRESBAL")), dollars(series.get("WRESBAL")))
    tga = priority(dollars(inputs.h41.get("WTREGEN")), dollars(series.get("WTREGEN")))
    tga_points = dated(tga, as_of)
    if funding.tga.mixed_cadence:
        last_share = max(tga_points, default=None)
        tail = {day: point for day, point in dated(dollars(inputs.dts), as_of).items()
                if last_share is None or day > last_share}
    else:
        tail = {}
    return [
        _chart(FUNDING_CHARTS[0], "隔夜融资利率减准备金利率", [
            trace("隔夜融资利差", regular, unit="基点"), scheduled], "基点", range_=ranges["6M"],
               thresholds=((3, "#ffd36e"), (5, "#fa9a5d")), height=235),
        _chart(FUNDING_CHARTS[1], "银行准备金余额", [
            trace("银行准备金", _pairs(dated(reserves, as_of), scale=.001), unit="万亿美元", color=PALETTE[1])],
               "万亿美元", range_=ranges["6M"], thresholds=((2.9, "#ffd36e"), (2.85, "#f48993")), height=235),
        _chart(FUNDING_CHARTS[2], "财政部一般账户余额", [
            trace("财政部账户周度", _pairs(tga_points, scale=.001), unit="万亿美元", color=PALETTE[3]),
            trace("财政部日度补充", _pairs(tail, scale=.001), unit="万亿美元", color=PALETTE[2])],
               "万亿美元", range_=ranges["6M"], thresholds=((.9, "#ffd36e"), (1, "#f48993")), height=235),
    ]


def build_charts(metrics, inputs) -> dict[str, Chart]:
    series, as_of = merge_market_series(inputs), metrics.as_of
    charts = {}

    def add(id, title, lines, unit, **kwargs):
        charts[id] = _chart(id, title, lines, unit, **kwargs)

    def raw(ids, names=None):
        return [trace(name, _pairs(dated(series.get(id), as_of)), unit=CATALOG[id].display_unit,
                      color=PALETTE[i % len(PALETTE)])
                for i, (id, name) in enumerate(zip(ids, names or [CATALOG[id].name_zh for id in ids]))]

    def limit(days):
        return [(as_of - timedelta(days=days)).isoformat(), as_of.isoformat()]

    anchor = series.get("IORB")
    add("fsi-history", "资金压力历史", [trace("资金压力指数", _pairs(metrics.fsi.history), unit="分")],
        "分", range_=limit(365), thresholds=((60, "#efd06e"), (80, "#eea468"), (95, "#f38b97")), shapes=_bands())
    add("fsi-comparison", "两类融资利差", [
        trace(f"{name}减准备金利率", _pairs(spread(series.get(id), anchor, as_of)), unit="基点",
              color=PALETTE[i]) for i, (id, name) in enumerate((("SOFR", "隔夜回购"), ("EFFR", "联邦基金")))],
        "基点", range_=limit(180))
    add("lpi-history", "流动性压力历史", [trace("流动性压力指数", _pairs(metrics.lpi.history), unit="分")],
        "分", range_=limit(1095), thresholds=((40, "#789cc6"), (60, "#efd06e"), (80, "#eea468")))
    factor_names = {"short_rate": "短端利率", "duration_supply": "久期供给", "inverse_liquidity": "净流动性反向",
                    "vix": "波动放大器"}
    add("lpi-factors", "四因子分位分解", [
        trace(factor_names[id], ranks.items(), unit="分位", color=PALETTE[i])
        for i, (id, ranks) in enumerate(metrics.lpi.factor_percentiles.items())], "分位", range_=limit(730))
    charts.update((item.id, item) for item in funding_charts(metrics, inputs, series))
    add("reserves-gdp-history", "准备金占 GDP 的 156 周分位", [
        trace("准备金占 GDP 分位", metrics.funding.reserves_gdp.details.get("rank_history", ()), unit="分位")],
        "分位", range_=limit(1095), thresholds=((10, "#f38b97"), (20, "#efd06e")))
    add("repo-acceptance", "纽约联储回购接纳金额", [
        trace("单日接纳量", _pairs(dated(inputs.nyfed.get("NYFED_REPO"), as_of)), kind="bar", unit="十亿美元")],
        "十亿美元", range_=limit(90))
    add("locus-spreads", "五类融资利率减准备金利率", [
        trace(CATALOG[id].name_zh, _pairs(spread(series.get(id), anchor, as_of)), unit="基点", color=PALETTE[i])
        for i, id in enumerate(FUNDING_RATES)], "基点", range_=limit(180))
    add("locus-volume", "隔夜融资成交量", raw(FUNDING_VOLUMES), "十亿美元", range_=limit(180))
    tail = spread(series.get("SOFR99"), series.get("SOFR"), as_of)
    add("repo-tail-history", "回购成交尾差", [trace("第 99 分位减中位数", _pairs(tail), unit="基点")],
        "基点", range_=limit(180))
    add("backstop-history", "官方流动性工具余额", raw(("RPONTSYD", "SWPT", "H41RESPPALGTRFNWW", "WLCFLPCL"),
        ("常备回购", "央行互换", "外国官方回购", "贴现窗口")), "十亿美元", range_=limit(365))
    weeks = metrics.balance.indicators["net_liquidity"].details.get("history", ())
    add("net-liquidity-history", "净流动性周度走势", [trace("净流动性", _pairs(weeks), unit="十亿美元")],
        "十亿美元", range_=limit(1095))
    pairs = [(p, q) for p, q in zip(weeks, weeks[1:]) if (q.observation_date - p.observation_date).days == 7]
    add("liquidity-contributions", "净流动性周变动来源", [
        trace(label, [(q.observation_date, sign * (getattr(q, key) - getattr(p, key))) for p, q in pairs],
              kind="bar", unit="十亿美元", color=PALETTE[i])
        for i, (key, label, sign) in enumerate((("assets_bn", "总资产贡献", 1), ("tga_bn", "财政部账户贡献", -1),
                                               ("on_rrp_bn", "隔夜逆回购贡献", -1)))],
        "十亿美元", stack=True, range_=limit(365))
    add("rmp-history", "联储国库券持有量", raw(("WSHOBL",), ("联储国库券",)), "十亿美元", range_=limit(730))
    add("credit-oas", "各评级债券的期权调整利差", raw(OAS_IDS, ("高收益", "投资级", "BBB 级", "BB 级", "B 级",
                                                             "CCC 级及以下", "新兴市场")), "基点", range_=limit(365))
    spreads = ((OAS_IDS[0], OAS_IDS[1], 1, "高收益减投资级"), (OAS_IDS[5], OAS_IDS[3], 1, "CCC 级减 BB 级"),
               ("DCPF3M", "DTB3", 100, "金融商业票据减国库券"), ("DTB3", "SOFR", 100, "国库券减隔夜融资"))
    add("credit-spreads", "信用与短端利差分化", [
        trace(name, _pairs(spread(series.get(left), series.get(right), as_of, factor=factor)), unit="基点",
              color=PALETTE[i]) for i, (left, right, factor, name) in enumerate(spreads)], "基点", range_=limit(365))
    add("financial-conditions", "金融条件指数", raw(("NFCI", "ANFCI", "STLFSI4"),
        ("芝加哥金融条件", "芝加哥调整后条件", "圣路易斯金融压力")), "指数点", range_=limit(730))
    add("rate-curve", "美债不同期限收益率", raw(("DGS2", "DGS5", "DGS10", "DGS30"),
        ("两年期", "五年期", "十年期", "三十年期")), "%", range_=limit(365))
    add("rate-spreads", "期限利差与溢价", raw(("T10Y2Y", "T10Y3M", "THREEFYTP10"),
        ("十年减两年", "十年减三个月", "十年期限溢价")), "基点", range_=limit(365))
    add("real-inflation", "实际利率与通胀补偿", raw(("DFII10", "T10YIE"), ("十年实际利率", "十年盈亏平衡通胀率")),
        "%", range_=limit(365))
    vol_lines = []
    for i, (id, label) in enumerate((("DGS2", "两年期实现波动"), ("DGS10", "十年期实现波动"))):
        points = dated(series.get(id), as_of)
        vol_lines.append(trace(label, zip(points, realized_vol_bp([point.value for point in points.values()])),
                               unit="基点", color=PALETTE[i]))
    add("rate-volatility", "两年与十年收益率实现波动", vol_lines, "基点", range_=limit(365))
    for id, prefix, names in (("DTWEXBGS", "dollar-index", ("广义美元指数",)),
                              ("TASACBW027SBOG", "bank-holdings", ("商行持有国债与机构债",))):
        add(prefix, names[0], raw((id,), names), CATALOG[id].display_unit, range_=limit(730))
    heat = [row for row in metrics.positions.values() if row.available and row.percentile is not None]
    chart = _chart("cftc-heat", "期货净持仓分位热力条", [], "分位", axis="category", x_label="持仓组别", height=220)
    if heat:
        chart.data.append({"type": "heatmap", "x": [row.name_zh for row in heat], "y": ["净持仓分位"],
                           "z": [[row.percentile for row in heat]], "zmin": 0, "zmax": 100, "showscale": False,
                           "colorscale": [[0, "#4cb8cc"], [.5, "#343d64"], [1, "#f5987c"]],
                           "hovertemplate": "%{x} · 历史第 %{z:.1f} 分位<extra></extra>"})
        chart.layout["xaxis"].update(showticklabels=False)
    charts[chart.id] = chart
    add("basis-history", "美债基差交易代理", [trace("基差持仓代理", _pairs(metrics.basis.details.get("history", ())),
        unit="分")], "分", range_=limit(1095), thresholds=((80, "#efd06e"),))
    holdings = inputs.spy_holdings.observations if inputs.spy_holdings else ()
    add("spy-concentration-history", "标普基金持仓集中度", [
        trace(f"前 {n} 大权重", [(row.observation_date, getattr(row, f"top{n}_percent")) for row in holdings], unit="%",
              color=PALETTE[i]) for i, n in enumerate((5, 10))], "%", range_=limit(180))
    for id, tickers, title in (("ai-relatives", ("SMH", "SOXX"), "半导体基金相对标普基金"),
                               ("tape-relatives", ("RSP", "IWM", "QQQ"), "市场风格相对强弱")):
        labels = {"SMH": "半导体基金（SMH）", "SOXX": "半导体基金（SOXX）", "RSP": "等权标普",
                  "IWM": "小盘股", "QQQ": "纳指百强"}
        add(id, title, [trace(labels[ticker], _pairs(price_ratio(inputs.market, ticker, "SPY", as_of)),
                              unit="比值", color=PALETTE[i]) for i, ticker in enumerate(tickers)],
            "比值", range_=limit(365))
    for i, (id, reading) in enumerate(metrics.dealer_gex.items()):
        points = tuple(reading.snapshot.by_strike_usd.items()) if reading.snapshot else ()
        add(f"gex-{id.lower()}", f"{id} 各行权价净 Gamma 敞口",
            [trace("净 Gamma 敞口", ((strike, value / 1e6) for strike, value in points), kind="bar",
                   unit="百万美元", color="#8290a5" if reading.cached else PALETTE[i])], "百万美元",
            axis="linear", x_label="行权价（美元）")
    curve = max((row for row in inputs.vix_curve if row.observation_date <= as_of),
                key=lambda row: row.observation_date, default=None)
    add("vix-curve", "波动率期限结构", [
        trace("波动率期限曲线", (("九天", curve.vix9d), ("三十天", curve.vix), ("三个月", curve.vix3m))
              if curve else (), unit="指数点")], "指数点", axis="category", x_label="期限")
    add("crypto-history", "八小时永续资金费率", [
        trace(label, [(row.settled_at, row.rate_percent) for row in inputs.funding_rates.get(id, ())],
              unit="%", color=PALETTE[i]) for i, (id, label) in enumerate((("BTC", "比特币"), ("ETH", "以太币")))],
        "%", range_=limit(30))
    ndx = inputs.cftc.get("NDX.leveraged_funds.net")
    add("ndx-history", "纳指杠杆基金净持仓", [trace("杠杆基金净仓", _pairs(dated(ndx, as_of)), unit="张")],
        "张", range_=limit(730))
    sector = metrics.recovery.votes["sectors"].metric
    add("sector-correlation", "跨板块平均两两相关性",
        [trace("平均相关性", [("两周", sector.details.get("two_week")), ("一个月", sector.details.get("one_month"))],
               kind="bar")], "相关系数", axis="category", x_label="期间")
    add("liquidity-calendar-chart", "每周加权事件", [trace("事件加权数",
        [(week.week_start, week.weighted_count) for week in metrics.calendar.weeks], kind="bar", unit="项")],
        "项", x_label="每周一")
    return charts
