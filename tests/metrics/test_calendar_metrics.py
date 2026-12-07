from datetime import date, timedelta

from mfc.metrics.calendar import EventStatus, liquidity_calendar
from mfc.sources.fed_official import BUNDLED_FOMC


def test_liquidity_calendar_uses_window_announcement_and_week_weights(auction_factory):
    day = date(2026, 12, 7)
    announced = auction_factory("a", day + timedelta(days=3), issue=day + timedelta(days=8),
                                announced=day - timedelta(days=1))
    invisible = auction_factory("b", day + timedelta(days=5), issue=day + timedelta(days=8),
                                announced=day + timedelta(days=1))
    result = liquidity_calendar((announced, invisible), BUNDLED_FOMC, as_of=day)
    assert result.starts == day - timedelta(days=7) and result.ends == day + timedelta(days=120)
    assert all(result.starts <= event.event_date <= result.ends for event in result.events)
    assert any(row.kind == "fomc" and row.event_date == date(2026, 12, 9) for row in result.events)
    assert any(row.kind == "quarter_end" and row.weight == 2 for row in result.events)
    assert any(row.status == EventStatus.ESTIMATED and row.weight == 2 for row in result.events)
    settlement = next(row for row in result.events if row.status == EventStatus.ANNOUNCED)
    assert settlement.amount_usd == 32_000_000_000
    assert sum(week.weighted_count for week in result.weeks) == sum(event.weight for event in result.events)
    assert any(week.event_count == 0 for week in result.weeks)


def test_strategy_only_fomc_is_excluded_from_decision_calendar():
    result = liquidity_calendar((), BUNDLED_FOMC, as_of=date(2027, 9, 1))
    days = {row.event_date for row in result.events if row.kind == "fomc"}
    assert date(2027, 10, 27) not in days
    assert date(2027, 11, 17) in days
