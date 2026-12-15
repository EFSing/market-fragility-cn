"""只读期限利差提醒。交易日按 FRED 实际观测计数，不填补空档。"""
from datetime import date

from mfc.freshness import is_fresh
from mfc.models import SeriesPoint

from ._inputs import SeriesMap, dated

NEAR_BP = 15.0
WATCH_DAYS = 60
MIN_STREAK = 5


def compute_yield_curve_alert(series: SeriesMap, *, as_of: date) -> dict:
    def fresh_point(key: str) -> SeriesPoint | None:
        source = series.get(key)
        if source:
            point = next((p for p in reversed(source.points) if p.observation_date <= as_of), None)
            if point and is_fresh(point.observation_date, as_of, source.max_age_days):
                return point
        return None

    points = list(dated(series.get("T10Y2Y"), as_of).values())
    latest = points[-1] if points else None
    stale = latest is not None and fresh_point("T10Y2Y") is None
    spread = latest.value if latest else None
    two, ten, short = (fresh_point(key) for key in ("DGS2", "DGS10", "T10Y3M"))

    # 仅在回正时结算上一段，短暂触负不会覆盖最近一次有效倒挂。
    start = None
    last_start = last_end = None
    duration = 0
    since = None
    for i, point in enumerate(points):
        if point.value < 0:
            if start is None:
                start = i
        elif start is not None:
            if i - start >= MIN_STREAK:
                last_start = points[start].observation_date.isoformat()
                last_end = points[i - 1].observation_date.isoformat()
                duration = i - start
                since = len(points) - i
            start = None

    current = points[start:] if start is not None and not stale else []
    trough = min(current, key=lambda p: p.value, default=None)
    if spread is None or stale:
        status, label, tone = "unavailable", "数据不可用", "gray"
        detail = "最新利差已过期，暂停判断。" if stale else "暂无有效的 10 年期与 2 年期美债利差观测。"
    elif spread < 0:
        status, label = "inverted", "倒挂中"
        tone = "red" if len(current) >= 20 else "orange"
        detail = (f"10 年期美债收益率已连续 {len(current)} 个交易日低于 2 年期，"
                  f"本轮利差最低为 {trough.value:.2f} bp（{trough.observation_date}）。")
    elif since is not None and 1 <= since <= WATCH_DAYS:
        status, label, tone = "post_inversion_watch", "刚解倒挂观察期", "orange"
        detail = (f"上一轮倒挂持续 {duration} 个交易日，解倒挂后已过 {since} 个交易日。"
                  "历史上，经济与市场下行压力常在解倒挂后的牛陡阶段滞后显现。")
    elif spread < NEAR_BP:
        status, label, tone = "near_inversion", "贴近倒挂", "yellow"
        detail = f"10 年期与 2 年期美债利差不足 {NEAR_BP:g} bp，尚未倒挂。"
    else:
        status, label, tone = "normal", "正斜率正常", "gray"
        detail = f"10 年期美债收益率高于 2 年期 {spread:.2f} bp，曲线保持正斜率。"

    headline = f"2Y-10Y 利差 {spread:+.2f} bp · {label}" if spread is not None else f"2Y-10Y · {label}"
    if current:
        headline = f"2Y-10Y 倒挂中 · {spread:+.2f} bp（已连续 {len(current)} 个交易日）"
    if not short:
        confirm = "10Y-3M 暂缺"
    elif short.value < 0:
        confirm = "10Y-3M 同步倒挂互证" if current else "10Y-3M 倒挂"
    elif short.value == 0:
        confirm = "10Y-3M 利差为零"
    elif not stale and spread is not None and spread > 0:
        confirm = "10Y-3M 同步保持正斜率"
    else:
        confirm = "10Y-3M 仍为正斜率"

    return {
        "status": status, "status_label_zh": label, "tone": tone,
        "show_overview_banner": status in {"inverted", "post_inversion_watch", "near_inversion"},
        "spread_bp": spread, "as_of": latest.observation_date.isoformat() if latest else None,
        "is_stale": stale, "dgs2_pct": two.value if two else None, "dgs10_pct": ten.value if ten else None,
        "near_threshold_bp": NEAR_BP, "post_inversion_window_days": WATCH_DAYS,
        "min_inversion_streak_days": MIN_STREAK,
        "consecutive_inverted_days": len(current),
        "inversion_start_date": current[0].observation_date.isoformat() if current else None,
        "trough_bp": trough.value if trough else None,
        "trough_date": trough.observation_date.isoformat() if trough else None,
        "last_inversion_start_date": last_start, "last_inversion_end_date": last_end,
        "last_inversion_duration_days": duration, "days_since_uninversion": since,
        "t10y3m_bp": short.value if short else None,
        "t10y3m_as_of": short.observation_date.isoformat() if short else None,
        "t10y3m_inverted": short.value < 0 if short else None, "t10y3m_confirm_label_zh": confirm,
        "headline_zh": headline, "detail_zh": detail, "anchor_href": "#rates",
    }
