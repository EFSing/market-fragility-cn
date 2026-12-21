from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from math import isfinite

from mfc.content.formatting import USD_DISPLAY_UNITS, format_usd_cn
from mfc.metrics._inputs import bars_by_day, dated, dollars, priority, spread
from mfc.metrics.conditions import EFFECTIVE_YIELDS, FUNDING_RATES, FUNDING_VOLUMES, OAS_IDS
from mfc.metrics.crowding import price_ratio
from mfc.metrics.engine import merge_market_series
from mfc.metrics.stats import moving_average, realized_vol_bp
from mfc.sources.fred_catalog import CATALOG

# 浅色金融研报风高对比专业色板
PALETTE = ("#0f766e", "#1d4ed8", "#d97706", "#7c3aed", "#dc2626", "#059669", "#0284c7")
WARN_YELLOW = "#b45309"
WARN_ORANGE = "#c2410c"
WARN_RED = "#b91c1c"
REF_SLATE = "#64748b"
CACHED_GRAY = "#94a3b8"

WINDOWS = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}
CHART_WINDOW_SPECS = (
    ("3M", 90, "3M"),
    ("6M", 180, "6M"),
    ("1Y", 365, "1Y"),
    ("2Y", 730, "2Y"),
    ("3Y", 1095, "3Y"),
)
FUNDING_CHARTS = ("funding-price-chart", "funding-reserves-chart", "funding-tga-chart")
MAX_CHART_POINTS = 1550
REBASE_UNIT = "指数（窗口首日=100）"

_FONT_FAMILY = '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", system-ui, -apple-system, sans-serif'
_DATE_TICK_STOPS = [
    {"dtickrange": [None, "M1"], "value": "%m月%d日"},
    {"dtickrange": ["M1", "M12"], "value": "%Y-%m"},
    {"dtickrange": ["M12", None], "value": "%Y年"},
]


@dataclass(frozen=True, slots=True)
class Chart:
    id: str
    title: str
    data: list[dict]
    layout: dict
    mfc_meta: dict = field(default_factory=dict)


def _trace_date_bounds(traces) -> tuple[date, date] | None:
    min_day: date | None = None
    max_day: date | None = None
    for item in traces:
        for raw_x in (item.get("x") or ()):
            text = raw_x.isoformat()[:10] if isinstance(raw_x, (date, datetime)) else str(raw_x)[:10]
            try:
                parsed = date.fromisoformat(text)
            except ValueError:
                continue
            if min_day is None or parsed < min_day:
                min_day = parsed
            if max_day is None or parsed > max_day:
                max_day = parsed
    if min_day is None or max_day is None:
        return None
    return min_day, max_day


def _build_time_windows(
    traces, as_of: date | None, *, default_window: str | None, axis: str,
    enable_windows: bool, shared_range_group: str | None,
) -> tuple[list[dict], str | None]:
    if not enable_windows or axis != "date" or shared_range_group:
        return [], None
    bounds = _trace_date_bounds(traces)
    if bounds is None:
        return [], None
    min_day, max_day = bounds
    span_days = (max_day - min_day).days
    if span_days < 45:
        return [], None
    anchor = as_of or max_day
    options: list[dict] = []
    seen_starts: set[str] = set()
    for key, days, label in CHART_WINDOW_SPECS:
        if key == "2Y" and default_window != "2Y":
            continue
        if days < span_days - 15 or key == default_window:
            start_day = max(min_day, anchor - timedelta(days=days)).isoformat()
            end_day = anchor.isoformat()
            if start_day in seen_starts and key != default_window:
                continue
            seen_starts.add(start_day)
            options.append({"key": key, "label": label, "range": [start_day, end_day]})
    options.append({"key": "ALL", "label": "全量", "range": [min_day.isoformat(), max_day.isoformat()]})
    if len(options) < 2:
        return [], None
    valid_keys = {item["key"] for item in options}
    active_default = default_window if default_window in valid_keys else "ALL"
    return options, active_default


def _rebase_pairs(pairs, start_day: str | None) -> list[tuple]:
    clean = [(x, float(y)) for x, y in pairs if y is not None and isfinite(y)]
    if not clean:
        return []
    base = None
    if start_day:
        for x, y in clean:
            day = x.isoformat()[:10] if isinstance(x, (date, datetime)) else str(x)[:10]
            if day >= start_day and abs(y) > 1e-12:
                base = y
                break
    if base is None:
        for _, y in clean:
            if abs(y) > 1e-12:
                base = y
                break
    if base is None:
        return []
    return [(x, 100.0 * y / base) for x, y in clean]


def _rebased_trace(name, pairs, start_day: str | None, *, color=None) -> dict:
    rebased = _rebase_pairs(pairs, start_day)
    entry = trace(name, rebased, unit="点", color=color)
    entry["meta"] = {"unit": "点", "rebased": True}
    entry["customdata"] = [f"{v - 100.0:+.1f}%" for v in entry["y"]]
    entry["hovertemplate"] = f"%{{x}} · {name} %{{y:,.2f}} 点（%{{customdata}}）<extra></extra>"
    return entry


def _dual_yaxis2(base_yaxis: dict, title_text: str, *, separate_thousands: bool = False) -> dict:
    axis2 = {
        **base_yaxis,
        "title": {"text": title_text, "standoff": 6, "font": {"color": "#475569", "size": 11}},
        "overlaying": "y", "side": "right", "showgrid": False, "zeroline": False,
        "fixedrange": True, "automargin": False,
    }
    if separate_thousands:
        axis2["separatethousands"] = True
    return axis2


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
    unit_suffix = f" {unit}" if unit else ""
    entry = {
        "name": name, "x": xs, "y": ys, "meta": {"unit": unit},
        "hovertemplate": f"%{{x}} · {name} %{{y:,.2f}}{unit_suffix}<extra></extra>",
    }
    tone = color or PALETTE[0]
    if kind == "bar":
        return {**entry, "type": "bar", "marker": {"color": tone, "line": {"width": 0}}}
    if kind == "open":
        return {**entry, "type": "scatter", "mode": "markers",
                "marker": {"color": tone, "size": 8, "symbol": "circle-open", "line": {"color": tone, "width": 2}}}
    return {**entry, "type": "scatter", "mode": "lines",
            "line": {"color": tone, "width": 2.1},
            "marker": {"color": tone, "size": 5, "symbol": "circle"}}


def _layout(
    y_label, *, x_label="观测日", axis="date", height=310, range_=None,
    thresholds=(), shapes=(), stack=False, align_left=False, hovermode=None,
):
    guides = [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": value, "y1": value,
               "line": {"dash": "dot", "width": 1.3, "color": color}} for value, color in thresholds]
    notes = [{"x": 1, "xref": "paper", "y": value,
              "text": (format_usd_cn(value * USD_DISPLAY_UNITS[y_label])
                       if y_label in USD_DISPLAY_UNITS else f"{value:g} {y_label}".strip()),
              "showarrow": False, "xanchor": "right", "yanchor": "bottom",
              "bgcolor": "rgba(255,255,255,0.86)", "borderpad": 2,
              "font": {"color": color, "size": 10}} for value, color in thresholds]
    tickaxis = {
        "color": "#475569", "gridcolor": "#e2e8f0", "gridwidth": 1,
        "zerolinecolor": "#cbd5e1", "zerolinewidth": 1.2, "showline": False,
        "tickfont": {"color": "#475569", "size": 10.5},
        "title": {"font": {"color": "#475569", "size": 11}},
    }
    x_axis = {
        **tickaxis,
        "title": {"text": x_label, "standoff": 10, "font": {"color": "#475569", "size": 11}},
        "type": axis, "nticks": 6, "fixedrange": True, "automargin": False,
    }
    if axis == "date":
        x_axis.update(tickformatstops=_DATE_TICK_STOPS, hoverformat="%Y年%m月%d日")
    if range_:
        x_axis["range"] = range_
    y_axis = {
        **tickaxis,
        "title": {"text": y_label, "standoff": 8, "font": {"color": "#475569", "size": 11}},
        "fixedrange": True, "automargin": not align_left,
    }
    margin = {"l": 74 if align_left else 66, "r": 30, "t": 36, "b": 50}
    resolved_hovermode = hovermode or ("x unified" if axis == "date" else "closest")
    return {
        "height": height, "autosize": False, "dragmode": False, "margin": margin,
        "font": {"family": _FONT_FAMILY, "color": "#1e293b", "size": 11},
        "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "#ffffff",
        "showlegend": True,
        "legend": {"orientation": "h", "y": 1.05, "yanchor": "bottom", "x": 0, "xanchor": "left",
                   "font": {"color": "#334155", "size": 10.5}, "bgcolor": "rgba(255,255,255,0)"},
        "hoverlabel": {"bgcolor": "#ffffff", "bordercolor": "#cbd5e1",
                       "font": {"color": "#0f172a", "size": 12, "family": _FONT_FAMILY}},
        "xaxis": x_axis, "yaxis": y_axis,
        "shapes": [*shapes, *guides], "annotations": notes,
        "hovermode": resolved_hovermode, "barmode": "relative" if stack else "group",
    }


def _chart(
    id, title, traces, unit, *, mfc_meta=None, as_of=None, default_window=None,
    enable_windows=True, **kwargs,
):
    layout = _layout(unit, **kwargs)
    items = []
    unified = layout.get("hovermode") == "x unified"
    for item in traces:
        if not item.get("x"):
            continue
        if unified and isinstance(item.get("hovertemplate"), str) and item["hovertemplate"].startswith("%{x} · "):
            item = {**item, "hovertemplate": item["hovertemplate"][len("%{x} · "):]}
        items.append(item)
    meta = dict(mfc_meta or {})
    meta.setdefault("y_mode", "keep")
    if meta.get("rebase"):
        ref_line = {
            "type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": 100, "y1": 100,
            "line": {"dash": "dot", "width": 1.2, "color": REF_SLATE},
        }
        layout["shapes"] = [ref_line, *layout["shapes"]]
    options, active_default = _build_time_windows(
        items, as_of, default_window=default_window, axis=kwargs.get("axis", "date"),
        enable_windows=enable_windows, shared_range_group=meta.get("shared_range_group"),
    )
    if options:
        meta["time_windows"] = options
        meta["default_window"] = active_default
    elif default_window and meta.get("shared_range_group"):
        meta["default_window"] = default_window
    return Chart(id, title, items, layout, meta)


def _pairs(points, *, scale=1):
    rows = points.values() if isinstance(points, dict) else points
    return [(point.observation_date, point.value * scale) for point in rows]


def _dark_pool_chart(history, as_of):
    rows = [row for row in history if row.observation_date <= as_of][-508:]
    averages = moving_average([row.dix_pct for row in rows], 5)[-504:]
    rows = rows[-504:]
    dix = trace("DIX 暗池指数", [(row.observation_date, row.dix_pct) for row in rows], unit="%")
    average = trace("DIX 5 日均线", [(row.observation_date, value) for row, value in zip(rows, averages)],
                    unit="%", color=PALETTE[1])
    average["line"]["dash"] = "dash"
    spx = trace("标普 500（SPX）", [(row.observation_date, row.spx) for row in rows], unit="点", color=REF_SLATE)
    spx.update(yaxis="y2", opacity=.65)
    chart = _chart(
        "dark-pool-dix-chart", "暗池买入指数（DIX）与标普 500 走势（SqueezeMetrics）",
        [dix, average, spx], "%", thresholds=((45, PALETTE[0]), (40, WARN_YELLOW)),
        as_of=as_of, default_window="ALL",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": 0,
            "y2_mode": "adaptive", "y2_floor": 0,
            "near_refs": [{"y": 45.0, "tol": 3.0}, {"y": 40.0, "tol": 3.0}],
        },
    )
    chart.layout["yaxis2"] = _dual_yaxis2(chart.layout["yaxis"], "点", separate_thousands=True)
    chart.layout["margin"]["r"] = 72
    for note, label in zip(chart.layout["annotations"], ("45% 强承接参考", "40% 弱承接警戒")):
        note["text"] = label
        note["x"] = 0.01
        note["xanchor"] = "left"
    return chart


def _rate_spreads_chart(lines, range_, as_of=None):
    start_day = range_[0] if range_ else None
    window_ys = [
        yv
        for line in lines
        for xv, yv in zip(line.get("x") or (), line.get("y") or ())
        if isinstance(yv, (int, float)) and isfinite(yv) and (not start_day or str(xv) >= start_day)
    ]
    if not window_ys:
        window_ys = [
            yv for line in lines for yv in (line.get("y") or ())
            if isinstance(yv, (int, float)) and isfinite(yv)
        ]
    min_y = min(window_ys) if window_ys else None
    shapes = []
    if min_y is not None and min_y < 0:
        band_bottom = round(min(min_y * 1.12, min_y - 5.0), 2)
        shapes.append({
            "type": "rect", "xref": "paper", "x0": 0, "x1": 1,
            "y0": band_bottom, "y1": 0, "layer": "below",
            "line": {"width": 0}, "fillcolor": "rgba(220,38,38,0.06)",
        })
    shapes.append({
        "type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": 0, "y1": 0,
        "line": {"dash": "dash", "width": 1.6, "color": WARN_ORANGE},
    })
    chart = _chart(
        "rate-spreads", "期限利差与十年期限溢价（Term Spreads & ACM TP10）",
        lines, "基点", range_=range_, shapes=shapes,
        as_of=as_of, default_window="1Y",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": None,
            "near_refs": [{"y": 0.0, "tol": 20.0}],
        },
    )
    chart.layout["yaxis"]["zeroline"] = False
    chart.layout["yaxis"]["rangemode"] = "tozero"
    chart.layout["annotations"].append({
        "x": 0.01, "xref": "paper", "y": 0, "text": "0 bp 倒挂线",
        "showarrow": False, "xanchor": "left", "yanchor": "bottom",
        "bgcolor": "rgba(255,255,255,0.88)", "borderpad": 2,
        "font": {"color": WARN_ORANGE, "size": 10},
    })
    return chart


def _bands():
    return [{"type": "rect", "xref": "paper", "x0": 0, "x1": 1, "y0": low, "y1": top, "layer": "below",
             "line": {"width": 0}, "fillcolor": color}
            for low, top, color in ((60, 80, "rgba(245,158,11,0.09)"), (80, 95, "rgba(234,88,12,0.10)"),
                                    (95, 100, "rgba(220,38,38,0.11)"))]


def _lpi_bands():
    return [{"type": "rect", "xref": "paper", "x0": 0, "x1": 1, "y0": low, "y1": top, "layer": "below",
             "line": {"width": 0}, "fillcolor": color}
            for low, top, color in ((60, 80, "rgba(245,158,11,0.08)"), (80, 100, "rgba(234,88,12,0.10)"))]


def funding_charts(metrics, inputs, series=None) -> list[Chart]:
    series = merge_market_series(inputs) if series is None else series
    as_of = metrics.as_of
    ranges = date_ranges(as_of)
    funding = metrics.funding
    raw = funding.price.metric.details.get("raw_history", ())
    regular = _pairs(tuple(item for item in raw if item.observation_date not in funding.calendar_noise))
    markers = _pairs(tuple(item for item in raw if item.observation_date in funding.calendar_noise))
    scheduled = trace("日历扰动（空心点）", markers, kind="open", unit="基点", color=PALETTE[2])
    if scheduled["x"]:
        scheduled["customdata"] = ["／".join(funding.calendar_noise[date.fromisoformat(day)]) for day in scheduled["x"]]
        scheduled["hovertemplate"] = "日历扰动（%{customdata}）：%{y:,.2f} 基点<extra></extra>"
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
        _chart(FUNDING_CHARTS[0], "隔夜融资利率减准备金利率（SOFR − IORB）", [
            trace("隔夜融资利差", regular, unit="基点", color=PALETTE[0]), scheduled], "基点", range_=ranges["6M"],
               thresholds=((3, WARN_YELLOW), (5, WARN_ORANGE)), height=284, align_left=True,
               as_of=as_of, default_window="6M", enable_windows=False,
               mfc_meta={
                   "y_mode": "adaptive", "y_floor": None, "shared_range_group": "funding",
                   "near_refs": [{"y": 3.0, "tol": 2.0}, {"y": 5.0, "tol": 2.0}],
               }),
        _chart(FUNDING_CHARTS[1], "银行准备金余额（WRESBAL）", [
            trace("银行准备金", _pairs(dated(reserves, as_of), scale=.001), unit="万亿美元", color=PALETTE[1])],
               "万亿美元", range_=ranges["6M"], thresholds=((2.9, WARN_YELLOW), (2.85, WARN_RED)),
               height=284, align_left=True, as_of=as_of, default_window="6M", enable_windows=False,
               mfc_meta={
                   "y_mode": "adaptive", "y_floor": 0, "shared_range_group": "funding",
                   "near_refs": [{"y": 2.9, "tol": 0.12}, {"y": 2.85, "tol": 0.12}],
               }),
        _chart(FUNDING_CHARTS[2], "财政部一般账户余额（TGA）", [
            trace("财政部账户周度", _pairs(tga_points, scale=10.0), unit="亿美元", color=PALETTE[3]),
            trace("财政部日度补充", _pairs(tail, scale=10.0), unit="亿美元", color=PALETTE[2])],
               "亿美元", range_=ranges["6M"], thresholds=((9000, WARN_YELLOW), (10000, WARN_RED)),
               height=284, align_left=True, as_of=as_of, default_window="6M", enable_windows=False,
               mfc_meta={
                   "y_mode": "adaptive", "y_floor": 0, "shared_range_group": "funding",
                   "near_refs": [{"y": 9000.0, "tol": 500.0}, {"y": 10000.0, "tol": 500.0}],
               }),
    ]


def build_charts(metrics, inputs) -> dict[str, Chart]:
    series, as_of = merge_market_series(inputs), metrics.as_of
    charts = {}

    def add(id, title, lines, unit, **kwargs):
        kwargs.setdefault("as_of", as_of)
        charts[id] = _chart(id, title, lines, unit, **kwargs)

    def raw(ids, names=None, *, scale=1.0, unit=None):
        return [trace(name, _pairs(dated(series.get(id), as_of), scale=scale),
                      unit=unit if unit is not None else CATALOG[id].display_unit,
                      color=PALETTE[i % len(PALETTE)])
                for i, (id, name) in enumerate(zip(ids, names or [CATALOG[id].name_zh for id in ids]))]

    def limit(days):
        return [(as_of - timedelta(days=days)).isoformat(), as_of.isoformat()]

    rebase_meta = {
        "y_mode": "adaptive", "y_floor": 0,
        "near_refs": [{"y": 100.0, "tol": 2.0}],
        "rebase": {"base": 100.0, "unit": REBASE_UNIT, "show_ref_line": True},
    }
    rel_1y = limit(365)
    for track, ratios in (
        (metrics.corporate_private_credit, ("HYG_IEI", "HYG_LQD", "BIZD_SPY", "BKLN_IEI", "KBE_SPY", "KRE_SPY")),
        (metrics.ai_capex_sensitivity, ("AI_CAPEX_VS_HYPERSCALER", "DC_REIT_SPY", "SMH_SPY_STRESS")),
    ):
        prefix = track.headline.id
        labels = {"AI_CAPEX_VS_HYPERSCALER": "基建 / 大厂", "DC_REIT_SPY": "数据中心 / SPY",
                  "SMH_SPY_STRESS": "SMH / SPY"}
        lines = []
        for index, key in enumerate(ratios):
            series_ratio = track.history[key].dropna()
            if not series_ratio.empty:
                lines.append(_rebased_trace(labels.get(key, key.replace("_", "/")),
                                            series_ratio.tail(504).items(), rel_1y[0], color=PALETTE[index]))
        add(prefix + "-relative", "相对强弱（窗口首日 = 100）", lines, REBASE_UNIT,
            range_=rel_1y, default_window="1Y", mfc_meta=rebase_meta)
        add(prefix + "-counts", "同日触发与可评估信号数",
            [trace(label, track.history[key].tail(504).items(), unit="项", color=color)
             for key, label, color in (("active_count", "已触发", WARN_ORANGE),
                                       ("evaluable_count", "可评估", REF_SLATE))], "项",
            range_=rel_1y, default_window="1Y", mfc_meta={"y_mode": "keep"})
    breadth = metrics.ai_capex_sensitivity.history.tail(504)
    add("ai-stress-breadth", "AI 篮子均线广度与深跌占比",
        [trace(label, breadth[key].items(), unit="%", color=PALETTE[i])
         for i, (key, label) in enumerate((("above_50_pct", "站上 50 日线"), ("above_200_pct", "站上 200 日线"),
                                           ("AI_BREADTH_STRESS", "20 日跌幅 ≥10%")))], "%",
        range_=limit(365), default_window="1Y", mfc_meta={"y_mode": "fixed_score"})

    anchor = series.get("IORB")
    add("fsi-history", "资金压力指数（FSI）历史曲线", [trace("资金压力指数", _pairs(metrics.fsi.history), unit="分", color=PALETTE[0])],
        "分", range_=limit(365), thresholds=((60, WARN_YELLOW), (80, WARN_ORANGE), (95, WARN_RED)), shapes=_bands(),
        default_window="1Y", mfc_meta={"y_mode": "fixed_score"})
    add("fsi-comparison", "隔夜回购与联邦基金利差对照（SOFR / EFFR − IORB）", [
        trace(f"{name}减准备金利率", _pairs(spread(series.get(id), anchor, as_of)), unit="基点",
              color=PALETTE[i]) for i, (id, name) in enumerate((("SOFR", "隔夜回购"), ("EFFR", "联邦基金")))],
        "基点", range_=limit(180), default_window="6M",
        mfc_meta={"y_mode": "adaptive", "y_floor": None, "near_refs": [{"y": 0.0, "tol": 2.0}]})
    add("lpi-history", "流动性压力指数（LPI）历史走势", [trace("流动性压力指数", _pairs(metrics.lpi.history), unit="分", color=PALETTE[1])],
        "分", range_=limit(1095), thresholds=((40, REF_SLATE), (60, WARN_YELLOW), (80, WARN_ORANGE)), shapes=_lpi_bands(),
        default_window="3Y", mfc_meta={"y_mode": "fixed_score"})
    factor_names = {"short_rate": "短端利率", "duration_supply": "久期供给", "inverse_liquidity": "净流动性反向",
                    "vix": "波动放大器"}
    add("lpi-factors", "LPI 四因子历史分位分解", [
        trace(factor_names[id], ranks.items(), unit="分位", color=PALETTE[i])
        for i, (id, ranks) in enumerate(metrics.lpi.factor_percentiles.items())], "分位",
        range_=limit(730), default_window="2Y", mfc_meta={"y_mode": "fixed_score"})
    charts.update((item.id, item) for item in funding_charts(metrics, inputs, series))
    add("reserves-gdp-history", "准备金占 GDP 的 156 周历史分位（Reserves / GDP）", [
        trace("准备金占 GDP 分位", metrics.funding.reserves_gdp.details.get("rank_history", ()), unit="分位", color=PALETTE[1])],
        "分位", range_=limit(1095), thresholds=((10, WARN_RED), (20, WARN_YELLOW)),
        default_window="3Y", mfc_meta={"y_mode": "fixed_score"})
    add("repo-acceptance", "纽约联储回购单日接纳金额（NY Fed Repo）", [
        trace("单日接纳量", _pairs(dated(inputs.nyfed.get("NYFED_REPO"), as_of), scale=10.0), kind="bar", unit="亿美元", color=PALETTE[0])],
        "亿美元", range_=limit(90), default_window="3M",
        mfc_meta={"y_mode": "tozero_adaptive", "y_floor": 0})
    add("locus-spreads", "五类隔夜融资利率减准备金利率（Funding Spreads − IORB）", [
        trace(CATALOG[id].name_zh, _pairs(spread(series.get(id), anchor, as_of)), unit="基点", color=PALETTE[i])
        for i, id in enumerate(FUNDING_RATES)], "基点", range_=limit(180), default_window="6M",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": None,
            "near_refs": [{"y": 0.0, "tol": 2.0}],
            "default_view": "all",
            "views": [
                {"id": "all", "label": "全部", "traces": None},
                {"id": "secured", "label": "抵押回购利差",
                 "traces": [CATALOG["SOFR"].name_zh, CATALOG["BGCR"].name_zh, CATALOG["TGCRRATE"].name_zh]},
                {"id": "unsecured", "label": "无抵押利差（EFFR/OBFR）",
                 "traces": [CATALOG["OBFR"].name_zh, CATALOG["EFFR"].name_zh]},
            ],
        })
    locus_vol_traces = raw(FUNDING_VOLUMES, scale=10.0, unit="亿美元")
    unsecured_vol_names = {CATALOG["OBFRVOL"].name_zh, CATALOG["EFFRVOL"].name_zh}
    for tr in locus_vol_traces:
        if tr["name"] in unsecured_vol_names:
            tr["visible"] = "legendonly"
    add("locus-volume", "五类隔夜融资成交量（Funding Volumes）",
        locus_vol_traces, "亿美元", range_=limit(180), default_window="6M",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": 0,
            "default_view": "secured",
            "views": [
                {"id": "secured", "label": "有担保回购（SOFR/BGCR/TGCR）",
                 "traces": [CATALOG["SOFRVOL"].name_zh, CATALOG["BGCRVOL"].name_zh, CATALOG["TGCRVOLUME"].name_zh]},
                {"id": "unsecured", "label": "无抵押拆借（OBFR/EFFR）",
                 "traces": [CATALOG["OBFRVOL"].name_zh, CATALOG["EFFRVOL"].name_zh]},
                {"id": "all", "label": "全部", "traces": None},
            ],
        })
    tail = spread(series.get("SOFR99"), series.get("SOFR"), as_of)
    add("repo-tail-history", "回购成交尾差（SOFR99 − SOFR）", [trace("成交尾差", _pairs(tail), unit="基点", color=PALETTE[2])],
        "基点", range_=limit(180), default_window="6M",
        mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    add("backstop-history", "官方流动性兜底工具余额（Fed Backstops）", raw(("RPONTSYD", "SWPT", "H41RESPPALGTRFNWW", "WLCFLPCL"),
        ("常备回购", "央行互换", "外国官方回购", "贴现窗口"), scale=10.0, unit="亿美元"), "亿美元",
        range_=limit(365), default_window="1Y",
        mfc_meta={
            "y_mode": "tozero_adaptive", "y_floor": 0,
            "default_view": "all",
            "views": [
                {"id": "all", "label": "全部四项", "traces": None},
                {"id": "domestic", "label": "常备回购与贴现窗口", "traces": ["常备回购", "贴现窗口"]},
                {"id": "non_srf", "label": "贴现 / 互换 / 外国回购", "traces": ["贴现窗口", "央行互换", "外国官方回购"]},
            ],
        })
    weeks = metrics.balance.indicators["net_liquidity"].details.get("history", ())
    add("net-liquidity-history", "联储净流动性周度走势（Net Liquidity）",
        [trace("净流动性", _pairs(weeks, scale=0.001), unit="万亿美元", color=PALETTE[0])],
        "万亿美元", range_=limit(1095), default_window="3Y",
        mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    pairs = [(p, q) for p, q in zip(weeks, weeks[1:]) if (q.observation_date - p.observation_date).days == 7]
    add("liquidity-contributions", "净流动性周变动分项贡献（Net Liquidity Drivers）", [
        trace(label, [(q.observation_date, sign * (getattr(q, key) - getattr(p, key)) * 10.0) for p, q in pairs],
              kind="bar", unit="亿美元", color=PALETTE[i])
        for i, (key, label, sign) in enumerate((("assets_bn", "总资产贡献", 1), ("tga_bn", "财政部账户贡献", -1),
                                               ("on_rrp_bn", "隔夜逆回购贡献", -1)))],
        "亿美元", stack=True, range_=limit(365), default_window="1Y",
        mfc_meta={"y_mode": "tozero_adaptive", "y_floor": None})
    add("rmp-history", "联储国库券持有量（WSHOBL）",
        raw(("WSHOBL",), ("联储国库券",), scale=10.0, unit="亿美元"), "亿美元",
        range_=limit(730), default_window="2Y", mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    oas_traces = raw(OAS_IDS, ("高收益", "投资级", "BBB 级", "BB 级", "B 级", "CCC 级及以下", "新兴市场"))
    for tr in oas_traces:
        if tr["name"] == "CCC 级及以下":
            tr["visible"] = "legendonly"
    add("credit-oas", "各评级债券期权调整利差（Credit OAS）", oas_traces, "基点",
        range_=limit(365), default_window="1Y",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": 0,
            "default_view": "focus",
            "views": [
                {"id": "focus", "label": "聚焦 IG·BBB·HY（不含 CCC）",
                 "traces": ["高收益", "投资级", "BBB 级", "BB 级", "B 级", "新兴市场"]},
                {"id": "all", "label": "全等级（含 CCC）", "traces": None},
            ],
        })
    credit_spread_specs = (
        ("DCPF3M", "DTB3", 100, "金融商业票据减国库券", "y", PALETTE[0], None),
        ("DTB3", "SOFR", 100, "国库券减隔夜融资", "y", PALETTE[1], None),
        (OAS_IDS[0], OAS_IDS[1], 1, "高收益减投资级", "y2", PALETTE[2], "dash"),
        (OAS_IDS[5], OAS_IDS[3], 1, "CCC 级减 BB 级", "y2", PALETTE[4], "dot"),
    )
    credit_spread_traces = []
    for left, right, factor, name, axis_ref, color, dash in credit_spread_specs:
        tr = trace(name, _pairs(spread(series.get(left), series.get(right), as_of, factor=factor)),
                   unit="基点", color=color)
        if axis_ref == "y2":
            tr["yaxis"] = "y2"
        if dash:
            tr["line"]["dash"] = dash
        credit_spread_traces.append(tr)
    add("credit-spreads", "信用与短端利差分化（Credit & Money-Market Spreads）",
        credit_spread_traces, "短端货币利差（基点）",
        range_=limit(365), default_window="1Y",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": None,
            "y2_mode": "adaptive", "y2_floor": None,
            "near_refs": [{"y": 0.0, "tol": 15.0, "axis": "y"}],
        })
    charts["credit-spreads"].layout["yaxis2"] = _dual_yaxis2(
        charts["credit-spreads"].layout["yaxis"], "信用利差（基点）",
    )
    charts["credit-spreads"].layout["margin"]["r"] = 72
    add("financial-conditions", "联储金融条件与压力指数（NFCI / ANFCI / STLFSI4）", raw(("NFCI", "ANFCI", "STLFSI4"),
        ("芝加哥金融条件", "芝加哥调整后条件", "圣路易斯金融压力")), "指数点",
        range_=limit(730), default_window="2Y",
        mfc_meta={"y_mode": "adaptive", "y_floor": None, "near_refs": [{"y": 0.0, "tol": 0.25}]})
    yield_traces = raw(EFFECTIVE_YIELDS, EFFECTIVE_YIELDS.values())
    for tr in yield_traces:
        if tr["name"] == "CCC 及以下":
            tr["visible"] = "legendonly"
    add("credit-effective-yields", "各评级企业债有效收益率（Corporate Effective Yields）",
        yield_traces, "%", range_=limit(365), default_window="1Y",
        mfc_meta={
            "y_mode": "adaptive", "y_floor": 0,
            "default_view": "focus",
            "views": [
                {"id": "focus", "label": "聚焦 IG·HY（不含 CCC）", "traces": ["投资级（IG）", "高收益（HY）"]},
                {"id": "all", "label": "全等级（含 CCC）", "traces": None},
            ],
        })
    add("rate-curve", "美债不同期限恒定收益率（UST Curve）", raw(("DGS2", "DGS5", "DGS10", "DGS30"),
        ("两年期", "五年期", "十年期", "三十年期")), "%",
        range_=limit(365), default_window="1Y", mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    charts["rate-spreads"] = _rate_spreads_chart(
        raw(("T10Y2Y", "T10Y3M", "THREEFYTP10"), ("十年减两年", "十年减三个月", "十年期限溢价")),
        limit(365), as_of=as_of,
    )
    add("real-inflation", "十年实际利率与盈亏平衡通胀（TIPS Real Yield & Breakeven）", raw(("DFII10", "T10YIE"), ("十年实际利率", "十年盈亏平衡通胀率")),
        "%", range_=limit(365), default_window="1Y",
        mfc_meta={"y_mode": "adaptive", "y_floor": None, "near_refs": [{"y": 0.0, "tol": 0.3}]})
    vol_lines = []
    for i, (id, label) in enumerate((("DGS2", "两年期实现波动"), ("DGS10", "十年期实现波动"))):
        points = dated(series.get(id), as_of)
        vol_lines.append(trace(label, zip(points, realized_vol_bp([point.value for point in points.values()])),
                               unit="基点", color=PALETTE[i]))
    add("rate-volatility", "两年与十年美债收益率实现波动（2Y / 10Y Realized Vol）", vol_lines, "基点",
        range_=limit(365), default_window="1Y", mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    for id, prefix, title, names, scale, unit in (
        ("DTWEXBGS", "dollar-index", "广义美元指数（Broad Dollar · DTWEXBGS）", ("广义美元指数",), 1.0, CATALOG["DTWEXBGS"].display_unit),
        ("TASACBW027SBOG", "bank-holdings", "商业银行持有国债与机构债（Commercial Bank Holdings）", ("商业银行持有国债与机构债",), 0.001, "万亿美元"),
    ):
        add(prefix, title, raw((id,), names, scale=scale, unit=unit), unit,
            range_=limit(730), default_window="2Y", mfc_meta={"y_mode": "adaptive", "y_floor": 0})
    heat = [row for row in metrics.positions.values() if row.available and row.percentile is not None]
    chart = _chart("cftc-heat", "CFTC 期货净持仓历史分位热力条", [], "分位", axis="category",
                   x_label="点击或使用 ◀/▶ 查看各品种历史分位", height=240,
                   as_of=as_of, enable_windows=False, mfc_meta={"y_mode": "fixed_score"})
    if heat:
        chart.data.append({
            "type": "heatmap", "name": "净持仓分位", "meta": {"unit": "分位"},
            "x": [row.name_zh for row in heat], "y": ["净持仓分位"],
            "z": [[row.percentile for row in heat]], "zmin": 0, "zmax": 100, "xgap": 3, "ygap": 3,
            "showscale": True,
            "colorbar": {"thickness": 10, "len": 0.9, "tickfont": {"size": 10, "color": "#475569"},
                         "outlinewidth": 0, "title": {"text": "分位", "font": {"size": 10, "color": "#475569"}}},
            "colorscale": [[0, "#0284c7"], [0.25, "#7dd3fc"], [0.5, "#f1f5f9"], [0.75, "#fca5a5"], [1, "#dc2626"]],
            "hovertemplate": "%{x} · 历史第 %{z:.1f} 分位<extra></extra>",
        })
        chart.layout["xaxis"].update(showticklabels=False)
        chart.layout["showlegend"] = False
    charts[chart.id] = chart
    add("basis-history", "美债基差交易代理历史走势（Basis-Trade Proxy）", [trace("基差持仓代理", _pairs(metrics.basis.details.get("history", ())),
        unit="分", color=PALETTE[3])], "分", range_=limit(1095), thresholds=((80, WARN_YELLOW),),
        default_window="3Y", mfc_meta={"y_mode": "adaptive", "y_floor": 0, "near_refs": [{"y": 80.0, "tol": 10.0}]})
    holdings = inputs.spy_holdings.observations if inputs.spy_holdings else ()
    spy_top5 = trace("前 5 大权重", [(row.observation_date, row.top5_percent) for row in holdings],
                     unit="%", color=PALETTE[0])
    spy_top10 = trace("前 10 大权重", [(row.observation_date, row.top10_percent) for row in holdings],
                      unit="%", color=PALETTE[1])
    spy_top10["yaxis"] = "y2"
    spy_top10["line"]["dash"] = "dash"
    spy_range = (
        [max(min(row.observation_date for row in holdings), as_of - timedelta(days=180)).isoformat(), as_of.isoformat()]
        if holdings else limit(180)
    )
    add("spy-concentration-history", "标普 500 基金前五大与前十大权重（SPY Top 5 / Top 10）",
        [spy_top5, spy_top10], "Top 5 占比（%）", range_=spy_range, default_window="6M",
        mfc_meta={"y_mode": "adaptive", "y_floor": 0, "y2_mode": "adaptive", "y2_floor": 0})
    charts["spy-concentration-history"].layout["yaxis2"] = _dual_yaxis2(
        charts["spy-concentration-history"].layout["yaxis"], "Top 10 占比（%）",
    )
    charts["spy-concentration-history"].layout["margin"]["r"] = 72
    for id, tickers, title in (("ai-relatives", ("SMH", "SOXX"), "半导体 ETF 相对 SPY 强弱（窗口首日 = 100）"),
                               ("tape-relatives", ("RSP", "IWM", "QQQ"), "美股风格相对 SPY 强弱（窗口首日 = 100）")):
        labels = {"SMH": "半导体基金（SMH）", "SOXX": "半导体基金（SOXX）", "RSP": "等权标普（RSP）",
                  "IWM": "小盘股（IWM）", "QQQ": "纳指百强（QQQ）"}
        add(id, title, [_rebased_trace(labels[ticker], _pairs(price_ratio(inputs.market, ticker, "SPY", as_of)),
                                       rel_1y[0], color=PALETTE[i]) for i, ticker in enumerate(tickers)],
            REBASE_UNIT, range_=rel_1y, default_window="1Y", mfc_meta=rebase_meta)
    for i, (id, reading) in enumerate(metrics.dealer_gex.items()):
        points = sorted(reading.snapshot.by_strike_usd.items(), key=lambda kv: kv[0]) if reading.snapshot else ()
        scaled = [(strike, value / 1e8) for strike, value in points]
        bar_colors = CACHED_GRAY if reading.cached else ["#0f766e" if val >= 0 else "#dc2626" for _, val in scaled]
        add(f"gex-{id.lower()}", f"{id} 各行权价做市商净 Gamma 敞口（Dealer GEX）",
            [trace("净 Gamma 敞口", scaled, kind="bar", unit="亿美元", color=bar_colors)], "亿美元",
            axis="linear", x_label="行权价（美元）", enable_windows=False, mfc_meta={"y_mode": "keep"})
    dix_chart = _dark_pool_chart(inputs.dix_history, as_of)
    charts[dix_chart.id] = dix_chart
    curve = max((row for row in inputs.vix_curve if row.observation_date <= as_of),
                key=lambda row: row.observation_date, default=None)
    add("vix-curve", "VIX 波动率期限结构（VIX9D / VIX / VIX3M）", [
        trace("波动率期限曲线", (("九天（VIX9D）", curve.vix9d), ("三十天（VIX）", curve.vix), ("三个月（VIX3M）", curve.vix3m))
              if curve else (), unit="指数点", color=PALETTE[4])], "指数点", axis="category", x_label="期限",
        enable_windows=False, mfc_meta={"y_mode": "keep"})
    add("crypto-history", "主流数字资产八小时永续资金费率（BTC / ETH Funding）", [
        trace(label, [(row.settled_at, row.rate_percent) for row in inputs.funding_rates.get(id, ())],
              unit="%", color=PALETTE[i]) for i, (id, label) in enumerate((("BTC", "比特币"), ("ETH", "以太币")))],
        "%", range_=limit(30), enable_windows=False, mfc_meta={"y_mode": "keep"})
    ndx = inputs.cftc.get("NDX.leveraged_funds.net")
    add("ndx-history", "纳指 100 杠杆基金期货净持仓（NDX Leveraged Net）", [trace("杠杆基金净仓", _pairs(dated(ndx, as_of)), unit="张", color=PALETTE[1])],
        "张", range_=limit(730), default_window="2Y",
        mfc_meta={"y_mode": "adaptive", "y_floor": None, "near_refs": [{"y": 0.0, "tol": 15000.0}]})
    sector = metrics.recovery.votes["sectors"].metric
    add("sector-correlation", "跨板块平均两两相关性对比（Cross-Sector Correlation）",
        [trace("平均相关性", [("近两周", sector.details.get("two_week")), ("近一个月", sector.details.get("one_month"))],
               kind="bar", color=[PALETTE[2], PALETTE[1]])], "相关系数", axis="category", x_label="统计窗口",
        enable_windows=False, mfc_meta={"y_mode": "keep"})
    cal_colors = [PALETTE[2] if week.weighted_count >= 3 else PALETTE[1] for week in metrics.calendar.weeks]
    add("liquidity-calendar-chart", "未来 120 天每周加权流动性事件（Liquidity Calendar）", [trace("事件加权数",
        [(week.week_start, week.weighted_count) for week in metrics.calendar.weeks], kind="bar", unit="项", color=cal_colors)],
        "项", x_label="每周一", enable_windows=False, mfc_meta={"y_mode": "keep"})
    return charts
