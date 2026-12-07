from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from mfc.sources.fed_official import FomcCalendar
from mfc.sources.treasury import Auction, merge_auctions

ONE_DAY = timedelta(days=1)
TAX_MONTHS = (4, 6, 9, 12)
REFUNDING_MONTHS = (2, 5, 8, 11)


def _holidays(start: date, end: date) -> set[date]:
    return {stamp.date() for stamp in USFederalHolidayCalendar().holidays(
        start=pd.Timestamp(start - timedelta(days=7)), end=pd.Timestamp(end + timedelta(days=7))
    )}


def _business_day(target, holidays, direction=1):
    while target.weekday() >= 5 or target in holidays:
        target += direction * ONE_DAY
    return target


def _calendar_dates(start, end):
    holidays = _holidays(start, end)
    for year in range(start.year, end.year + 1):
        for month in range(1, 13):
            month_end = _business_day(date(year, month, monthrange(year, month)[1]), holidays, -1)
            if start <= month_end <= end:
                yield month_end, "quarter_end" if month % 3 == 0 else "month_end"
            if month in TAX_MONTHS:
                tax = _business_day(date(year, month, 15), holidays)
                if start <= tax <= end:
                    yield tax, "corporate_tax"


def calendar_noise_dates(dates, large_settlements=()) -> dict[date, tuple[str, ...]]:
    dates = set(dates)
    if not dates:
        return {}
    marked = defaultdict(list)
    labels = {"quarter_end": ("月末", "季末"), "month_end": ("月末",), "corporate_tax": ("企业预缴税",)}
    for day, kind in _calendar_dates(min(dates), max(dates)):
        if day in dates:
            marked[day].extend(labels[kind])
    for day in sorted(dates.intersection(large_settlements)):
        marked[day].append("大额国债结算")
    return {day: tuple(marked[day]) for day in sorted(marked)}


class EventStatus(StrEnum):
    ANNOUNCED = "announced"
    SCHEDULED = "scheduled"
    ESTIMATED = "estimated"

    @property
    def label_zh(self):
        return {self.ANNOUNCED: "已公告", self.SCHEDULED: "已排期", self.ESTIMATED: "估算"}[self]


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    event_date: date
    kind: str
    name_zh: str
    name_en: str
    status: EventStatus
    weight: int
    reason: str
    amount_usd: int | None = None
    observation_date: date | None = None


@dataclass(frozen=True, slots=True)
class CalendarWeek:
    week_start: date
    event_count: int
    weighted_count: int


@dataclass(frozen=True, slots=True)
class LiquidityCalendar:
    as_of: date
    starts: date
    ends: date
    events: tuple[CalendarEvent, ...]
    weeks: tuple[CalendarWeek, ...]


def liquidity_calendar(
    auctions: tuple[Auction, ...], fomc: FomcCalendar | None, *, as_of: date,
) -> LiquidityCalendar:
    start, end = as_of - timedelta(days=7), as_of + timedelta(days=120)
    events = []
    holidays = _holidays(start, end)
    settlements = defaultdict(list)
    for row in merge_auctions(auctions):
        if row.announced_date and row.announced_date <= as_of and start <= row.issue_date <= end:
            settlements[row.issue_date].append(row)
    weighted_settlements = set()
    for year in range(start.year, end.year + 1):
        for month in REFUNDING_MONTHS:
            settle = _business_day(date(year, month, 15), holidays)
            if settle in settlements and any(row.security_type.casefold() in {"note", "bond"} and
                                             (row.term_years or 0) >= 3 for row in settlements[settle]):
                weighted_settlements.add(settle)
    for day, rows in settlements.items():
        amounts = [row.offering_usd for row in rows]
        events.append(CalendarEvent(
            day, "treasury_settlement", "已公告国债结算", "Announced Treasury settlement",
            EventStatus.ANNOUNCED, 2 if day in weighted_settlements else 1,
            f"{len(rows)} 笔已公告国债结算",
            sum(amounts) if all(value is not None for value in amounts) else None,
            max(row.announced_date for row in rows),
        ))
    if fomc and fomc.publication_date <= as_of:
        for meeting in fomc.meetings:
            day = meeting.decision_date
            if day is not None and start <= day <= end:
                events.append(CalendarEvent(day, "fomc", "FOMC 利率决议", "FOMC rate decision",
                                            EventStatus.SCHEDULED, 1, "联储公布的政策决议日期",
                                            observation_date=fomc.publication_date))
    names = {
        "corporate_tax": ("美国企业预缴税", "US corporate estimated tax"),
        "month_end": ("月末", "Month-end"), "quarter_end": ("季末", "Quarter-end"),
    }
    for day, kind in _calendar_dates(start, end):
        events.append(CalendarEvent(day, kind, *names[kind], EventStatus.SCHEDULED,
                                    2 if kind == "quarter_end" else 1, "按美国工作日历排期"))
    for year in range(start.year, end.year + 1):
        for month in REFUNDING_MONTHS:
            first = date(year, month, 1)
            announce = first + timedelta(days=(2 - first.weekday()) % 7)
            settle = _business_day(date(year, month, 15), holidays)
            if start <= announce <= end:
                events.append(CalendarEvent(announce, "refunding_announcement", "季度再融资公告",
                                            "Quarterly refunding announcement", EventStatus.ESTIMATED, 1,
                                            "按当月首个周三估算"))
            if start <= settle <= end and settle not in weighted_settlements:
                events.append(CalendarEvent(settle, "refunding_settlement", "季度再融资结算",
                                            "Quarterly refunding settlement", EventStatus.ESTIMATED, 2,
                                            "按月中顺延工作日估算"))
    buckets = defaultdict(list)
    for item in events:
        buckets[item.event_date - timedelta(days=item.event_date.weekday())].append(item)
    first = start - timedelta(days=start.weekday())
    mondays = (first + timedelta(weeks=i) for i in range((end - first).days // 7 + 1))
    weeks = tuple(CalendarWeek(day, len(buckets[day]), sum(item.weight for item in buckets[day]))
                  for day in mondays)
    return LiquidityCalendar(as_of, start, end, tuple(sorted(events, key=lambda item: (item.event_date, item.kind))),
                             weeks)
