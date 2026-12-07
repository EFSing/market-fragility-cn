import csv
from dataclasses import dataclass
from datetime import date, datetime
from io import StringIO

from mfc.freshness import is_fresh
from mfc.health import HealthRegistry, result, series_result
from mfc.http_client import HttpClient
from mfc.models import SourceStatus, TimeSeries, utc_now

from ._values import make_series, number
from .fred import FredSource

CBOE_CSV = "https://cdn.cboe.com/api/global/us_indices/daily_prices"
INDEX_IDS = ("VIX", "VIX3M", "VIX9D")
FREQUENCY = "Daily, Close"
MAX_AGE_DAYS = 7


def parse_cboe_csv(text: str) -> dict[date, float]:
    reader = csv.DictReader(StringIO(text.lstrip("\ufeff")))
    columns = {field.strip().upper(): field for field in reader.fieldnames or ()}
    if not {"DATE", "CLOSE"} <= columns.keys():
        raise ValueError("Cboe CSV 缺少 DATE 或 CLOSE")
    values = {}
    for row in reader:
        close = number(row[columns["CLOSE"]])
        if close is None or close <= 0:
            continue
        raw_date = row[columns["DATE"]].strip()
        day = datetime.strptime(raw_date, "%m/%d/%Y").date() if "/" in raw_date else date.fromisoformat(raw_date)
        values[day] = close
    if not values:
        raise ValueError("Cboe CSV 无有效收盘值")
    return values


@dataclass(frozen=True, slots=True)
class VixTermPoint:
    observation_date: date
    fetched_at: datetime
    vix: float
    vix3m: float
    vix9d: float | None
    source: str


def align_term_structure(
    vix: TimeSeries | None, vix3m: TimeSeries | None, vix9d: TimeSeries | None = None, *,
    require_vix9d: bool = False,
) -> tuple[VixTermPoint, ...]:
    if vix is None or vix3m is None:
        return ()
    third_month = {point.observation_date: point for point in vix3m.points}
    nine_day = {point.observation_date: point for point in vix9d.points} if vix9d else {}
    aligned = []
    for point in vix.points:
        day = point.observation_date
        months, days = third_month.get(day), nine_day.get(day)
        if months is None or (require_vix9d and days is None):
            continue
        fetched_at = max(point.fetched_at, months.fetched_at, days.fetched_at if days else point.fetched_at)
        aligned.append(VixTermPoint(day, fetched_at, point.value, months.value,
                                    days.value if days else None, vix.source))
    return tuple(aligned)


class CboeSource:
    def __init__(self, client: HttpClient, health: HealthRegistry, fred: FredSource | None = None):
        self.client = client
        self.health = health
        self.fred = fred

    def fetch_index(self, id: str, *, as_of: date | None = None):
        error = None
        series = None
        try:
            if id not in INDEX_IDS:
                raise ValueError(f"未知的 Cboe 指数 {id}")
            values = parse_cboe_csv(self.client.get(f"{CBOE_CSV}/{id}_History.csv").text)
            series = make_series(id, values, utc_now(), unit="指数点", frequency=FREQUENCY,
                                 source="Cboe", max_age_days=MAX_AGE_DAYS)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        return series_result(self.health, f"cboe:{id}", series, frequency=FREQUENCY,
                             max_age_days=MAX_AGE_DAYS, as_of=as_of, error=error)

    def fetch_term_structure(
        self, *, as_of: date | None = None, include_vix9d: bool = True, require_vix9d: bool = False,
    ):
        as_of = as_of or utc_now().date()
        vix = self.fetch_index("VIX", as_of=as_of)
        months = self.fetch_index("VIX3M", as_of=as_of)
        days = self.fetch_index("VIX9D", as_of=as_of) if include_vix9d or require_vix9d else None
        nine_day = days.data if days else None
        aligned = align_term_structure(vix.data, months.data, nine_day, require_vix9d=require_vix9d)
        cached = False
        error = None
        if not aligned or not is_fresh(aligned[-1].observation_date, as_of, MAX_AGE_DAYS):
            error = "Cboe 没有满足鲜度门禁的同日观测"
            errors = [feed.health.error for feed in (vix, months, days) if feed and feed.health.error]
            if self.fred is not None:
                backup = self.fred.fetch_many(("VIXCLS", "VXVCLS"), as_of=as_of)
                short, long = backup["VIXCLS"], backup["VXVCLS"]
                fallback = align_term_structure(short.data, long.data, nine_day, require_vix9d=require_vix9d)
                usable = tuple(row for row in fallback if row.observation_date <= as_of)
                if usable and (not aligned or aligned[-1].observation_date > as_of
                               or usable[-1].observation_date > aligned[-1].observation_date):
                    aligned = usable
                    cached = any(feed.status == SourceStatus.CACHED for feed in (short, long))
            if errors:
                error += "；" + "；".join(errors)
        latest = aligned[-1] if aligned else None
        return result(self.health, "cboe:term_structure", aligned or None, frequency=FREQUENCY,
                      max_age_days=MAX_AGE_DAYS, as_of=as_of, cached=cached, error=error,
                      observation_date=latest.observation_date if latest else None,
                      fetched_at=latest.fetched_at if latest else None)
