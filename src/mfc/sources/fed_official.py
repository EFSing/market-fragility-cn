import csv
import re
import xml.etree.ElementTree as ET
from calendar import month_name
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from html import unescape
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import requests

from mfc.health import HealthRegistry, result, series_result
from mfc.http_client import HttpClient
from mfc.models import SeriesPoint, TimeSeries, utc_now

from ._series_cache import merge_cache, read_cache
from ._values import iso_date, make_series, number

FED = "https://www.federalreserve.gov"
H41_URL = FED + "/releases/h41/current/h41.htm"
IORB_XML = FED + "/releases/prates/data/FRB_PRATES_xml.zip"
IORB_CSV = (
    FED + "/datadownload/Output.aspx?rel=PRATES&series=c27939ee810cb2e929a920a6bd77d9f6"
    "&lastobs=&from=&to=&filetype=csv&label=include&layout=seriescolumn"
)
FOMC_URL = FED + "/monetarypolicy/fomccalendars.htm"
H41_IDS = ("WALCL", "WRESBAL", "WTREGEN")
MONTHS = {s.casefold(): i for i, s in enumerate(month_name) if i}
MONTHS.update({s[:3]: i for s, i in MONTHS.copy().items()})
DATE_PATTERN = r"([A-Z][a-z]+)\.?\s+(\d{1,2}),\s+(\d{4})"


def _text(html: str) -> str:
    no_notes = re.sub(r"<sup\b[^>]*>.*?</sup>", "", html, flags=re.I | re.S)
    return " ".join(unescape(re.sub(r"<[^>]+>", "", no_notes)).split())


def _calendar_date(parts: tuple[str, str, str]) -> date:
    month, day, year = parts
    return date(int(year), MONTHS[month.casefold()[:3]], int(day))


def parse_h41(html: str) -> tuple[date, dict[str, float]]:
    tables = []
    for table in re.findall(r"<table\b[^>]*>(.*?)</table>", html, re.I | re.S):
        rows = [
            [_text(cell) for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, re.I | re.S)]
            for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.I | re.S)
        ]
        tables.append(rows)

    weekly_day = None
    named = {
        "reserve balances with federal reserve banks": "WRESBAL",
        "u.s. treasury, general account": "WTREGEN",
    }
    values = {}
    for rows in tables:
        header = " ".join(cell for row in rows[:3] for cell in row)
        match = re.search(r"week ended\s*" + DATE_PATTERN, header, re.I)
        if not match or "averages of daily figures" not in header.casefold():
            continue
        found = {}
        for label, *cells in filter(None, rows):
            id = named.get(label.casefold())
            if id and cells:
                found[id] = number(cells[0])
            if label.casefold() == "total assets" and cells:
                found["WALCL"] = number(cells[-1])
        if found.keys() >= {"WRESBAL", "WTREGEN"}:
            weekly_day = _calendar_date(match.groups())
            values = found
            break

    if weekly_day is None:
        raise ValueError("H.4.1 表 1 缺少周末日期、周均准备金或周均 TGA")
    # 表 1 发布准备金和 TGA 周均值。WALCL 的合并后周三总资产由表 5 发布。
    if values.get("WALCL") is None:
        for rows in tables:
            header = " ".join(cell for row in rows[:3] for cell in row)
            if "eliminations from consolidation" not in header.casefold():
                continue
            match = re.search(r"Wednesday\s*" + DATE_PATTERN, header)
            if not match or _calendar_date(match.groups()) != weekly_day:
                continue
            for label, *cells in filter(None, rows):
                if label.casefold() == "total assets" and len(cells) >= 2:
                    values["WALCL"] = number(cells[1])
                    break
            if values.get("WALCL") is not None:
                break
    if any(values.get(id) is None for id in H41_IDS):
        raise ValueError("H.4.1 缺少有效的准备金、TGA 或同日合并后总资产")
    return weekly_day, values


def parse_iorb_csv(text: str) -> dict[date, float]:
    rows = csv.reader(StringIO(text.lstrip("\ufeff")))
    index = None
    values = {}
    for row in rows:
        if not row:
            continue
        if row[0].strip() == "Time Period" and "RESBM_N.D" in row:
            index = row.index("RESBM_N.D")
        elif index is not None and len(row) > index:
            value = number(row[index])
            if value is not None:
                values[iso_date(row[0])] = value
    if not values:
        raise ValueError("PRATES CSV 缺少 RESBM_N.D 有效观测")
    return values


def parse_iorb_xml(content: bytes) -> dict[date, float]:
    if content.startswith(b"PK"):
        with ZipFile(BytesIO(content)) as archive:
            data_file = next(name for name in archive.namelist() if name.endswith("/PRATES_data.xml")
                             or name == "PRATES_data.xml")
            content = archive.read(data_file)
    values = {}
    for series in ET.fromstring(content).iterfind(".//{*}Series"):
        if series.get("SERIES_NAME") != "RESBM_N.D":
            continue
        if series.get("UNIT") != "Percent" or series.get("UNIT_MULT", "1") != "1":
            raise ValueError("PRATES IORB 的原始单位已变化")
        for row in series.iterfind("{*}Obs"):
            value = number(row.get("OBS_VALUE"))
            if value is not None:
                values[iso_date(row.attrib["TIME_PERIOD"])] = value
    if not values:
        raise ValueError("PRATES XML 缺少 RESBM_N.D 有效观测")
    return values


@dataclass(frozen=True, order=True, slots=True)
class FomcMeeting:
    start_date: date
    end_date: date
    economic_projections: bool = False
    policy_decision: bool = True

    @property
    def decision_date(self) -> date | None:
        return self.end_date if self.policy_decision else None


@dataclass(frozen=True, slots=True)
class FomcCalendar:
    meetings: tuple[FomcMeeting, ...]
    publication_date: date
    coverage_through: date
    fetched_at: datetime

    def upcoming(self, as_of: date, days: int = 120) -> tuple[FomcMeeting, ...]:
        cutoff = as_of + timedelta(days=days)
        return tuple(meeting for meeting in self.meetings
                     if meeting.policy_decision and as_of <= meeting.end_date <= cutoff)


def _meeting(year: int, month: str, days: str) -> FomcMeeting:
    months = [MONTHS[s.strip().casefold()[:3]] for s in month.split("/")]
    day_numbers = [int(value) for value in re.findall(r"\d+", days)]
    return FomcMeeting(date(year, months[0], day_numbers[0]),
                       date(year + int(months[-1] < months[0]), months[-1], day_numbers[-1]),
                       "*" in days)


def parse_fomc_calendar(html: str, fetched_at: datetime) -> FomcCalendar:
    sections = re.split(r"\b(20\d{2}) FOMC Meetings\b", html)
    meetings = set()
    years = []
    for index in range(1, len(sections), 2):
        year = int(sections[index])
        count = 0
        section = sections[index + 1]
        rows = list(re.finditer(
            r'<div\b[^>]*class="[^"]*\bfomc-meeting__month\b[^"]*"[^>]*>(.*?)</div>'
            r'\s*<div\b[^>]*class="[^"]*\bfomc-meeting__date\b[^"]*"[^>]*>(.*?)</div>',
            section, re.I | re.S,
        ))
        for row_index, row in enumerate(rows):
            month, days = map(_text, row.groups())
            if re.fullmatch(r"\d{1,2}(?:\s*[-–]\s*\d{1,2})?\s*\*?", days):
                boundary = rows[row_index + 1].start() if row_index + 1 < len(rows) else len(section)
                detail = _text(section[row.end():boundary]).casefold()
                meeting = _meeting(year, month, days)
                if "monetary policy strategy meeting" in detail:
                    meeting = replace(meeting, economic_projections=False, policy_decision=False)
                meetings.add(meeting)
                count += 1
        if count >= 8:
            years.append(year)
    update = re.search(r'Last Update:\s*' + DATE_PATTERN, _text(html))
    if not meetings or not years or not update:
        raise ValueError("FOMC 日历缺少有效的完整年度会议日程或更新日期")
    coverage = date(max(years), 12, 31)
    note = re.search(r"two-day meeting is scheduled for ([A-Za-z]+) (\d{1,2}[-–]\d{1,2}), (20\d{2})",
                     _text(html), re.I)
    if note:
        meeting = _meeting(int(note[3]), note[1], note[2])
        meetings.add(meeting)
        coverage = max(coverage, meeting.end_date)
    return FomcCalendar(tuple(sorted(meetings)), _calendar_date(update.groups()), coverage, fetched_at)


# 官方网页标注 2026-11-18 更新。2027 年最后一场利率会议安排在 11 月。
_BUNDLED_SCHEDULE = {
    2026: ((1, 27, 28), (3, 17, 18), (4, 28, 29), (6, 16, 17), (7, 28, 29),
           (9, 15, 16), (10, 27, 28), (12, 8, 9)),
    2027: ((1, 26, 27), (3, 16, 17), (4, 27, 28), (6, 8, 9), (7, 27, 28),
           (9, 14, 15), (10, 26, 27), (11, 16, 17)),
    2028: ((1, 25, 26),),
}
BUNDLED_FOMC = FomcCalendar(
    tuple(FomcMeeting(date(year, month, start), date(year, month, end),
                      economic_projections=year == 2026 and month in {3, 6, 9, 12},
                      policy_decision=(year, month) != (2027, 10))
          for year, rows in _BUNDLED_SCHEDULE.items() for month, start, end in rows),
    date(2026, 11, 18), date(2028, 1, 26), datetime(2026, 12, 7, 2, 49, tzinfo=UTC),
)


class FedOfficialSource:
    def __init__(self, client: HttpClient, health: HealthRegistry, data_dir: Path | str | None = None):
        self.client = client
        self.health = health
        self.h41_cache = Path(data_dir or health.store.data_dir) / "fred-cache" / "H41_WEEKLY.csv"

    def _html(self, url: str) -> str:
        try:
            return self.client.get(url).text
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code != 403:
                raise
            return self.client.get(url, params={"source": "public"}).text

    def fetch_h41(self, *, as_of: date | None = None):
        cached = True
        error = None
        columns = {}
        try:
            day, values = parse_h41(self._html(H41_URL))
            fetched_at = utc_now()
        except Exception as exc:
            error = f"H.4.1 抓取失败 ({type(exc).__name__}): {exc}"
            try:
                columns = read_cache(self.h41_cache, H41_IDS)
            except (OSError, ValueError, csv.Error) as cache_error:
                error = f"{error}；缓存读取失败: {cache_error}"
        else:
            try:
                columns = merge_cache(self.h41_cache, {id: {day: values[id]} for id in H41_IDS},
                                      fetched_at)
                cached = max(columns["WALCL"]) > day
            except (OSError, ValueError, csv.Error) as exc:
                columns = {id: {day: SeriesPoint(day, value, fetched_at)}
                           for id, value in values.items()}
                cached = False
                error = f"H.4.1 缓存写入失败: {exc}"
        results = {}
        for id in H41_IDS:
            frequency = "Weekly, As of Wednesday" if id == "WALCL" else "Weekly, Ending Wednesday"
            points = tuple(replace(point, value=point.value / 1000)
                           for _, point in sorted(columns.get(id, {}).items()))
            series = TimeSeries(id, points, "十亿美元", frequency, "Federal Reserve H.4.1", 12)
            results[id] = series_result(self.health, f"fed:h41:{id}", series, frequency=frequency,
                                        max_age_days=12, as_of=as_of, cached=cached, error=error)
        return results

    def fetch_iorb(self, *, as_of: date | None = None):
        error = None
        try:
            values = parse_iorb_xml(self.client.get(IORB_XML).content)
        except Exception as exc:
            error = f"PRATES XML 不可用: {exc}"
            try:
                values = parse_iorb_csv(self.client.get(IORB_CSV).text)
            except Exception as csv_error:
                values = {}
                error = f"{error}；PRATES CSV 不可用: {csv_error}"
        frequency = "Daily, 7-Day"
        series = make_series("IORB", values, utc_now(), unit="%", frequency=frequency,
                             source="Federal Reserve PRATES", max_age_days=10) if values else None
        return series_result(self.health, "fed:iorb", series, frequency=frequency, max_age_days=10,
                             as_of=as_of, error=error)

    def fetch_fomc(self, *, as_of: date | None = None, days: int = 120):
        as_of = as_of or utc_now().date()
        error = None
        cached = False
        cutoff = as_of + timedelta(days=days)
        try:
            html = self._html(FOMC_URL)
            calendar = parse_fomc_calendar(html, utc_now())
        except Exception as exc:
            calendar, cached = BUNDLED_FOMC, True
            error = f"FOMC 官方日历不可用: {exc}"
        else:
            older = calendar.publication_date < BUNDLED_FOMC.publication_date
            if (older or calendar.coverage_through < cutoff) and cutoff <= BUNDLED_FOMC.coverage_through:
                calendar, cached = BUNDLED_FOMC, True
                error = "FOMC 官方页面的版本或日期覆盖不足，使用内置日历"
        expired = calendar.coverage_through < cutoff
        if expired:
            gap = f"已发布日历仅覆盖至 {calendar.coverage_through}"
            error = f"{error}；{gap}" if error else gap
        return result(self.health, "fed:fomc", calendar, frequency="每年按公布日程更新",
                      max_age_days=400, observation_date=calendar.publication_date,
                      fetched_at=calendar.fetched_at, as_of=as_of, cached=cached,
                      expired=expired, error=error)
