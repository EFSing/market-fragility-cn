from dataclasses import asdict
from datetime import date, datetime
from threading import RLock

from .freshness import is_fresh, observation_age, scheduled_future_window
from .models import FetchResult, SourceHealthRecord, SourceStatus, TimeSeries, utc_now
from .state_store import StateStore


class HealthRegistry:
    def __init__(self, store: StateStore | None = None) -> None:
        self.store = store or StateStore()
        self._records: dict[str, SourceHealthRecord] = {}
        self._lock = RLock()

    def register(self, record: SourceHealthRecord) -> None:
        with self._lock:
            existing = self._records.get(record.source)
            if existing is None or existing.checked_at <= record.checked_at:
                self._records[record.source] = record

    def snapshot(self) -> dict[str, SourceHealthRecord]:
        with self._lock:
            return dict(self._records)

    def save(self) -> None:
        records = {}
        for key, record in sorted(self.snapshot().items()):
            row = asdict(record)
            for field in ("observation_date", "fetched_at", "checked_at"):
                value = row[field]
                row[field] = value.isoformat() if value is not None else None
            records[key] = row
        self.store.write("health", records)

    def load(self) -> None:
        for key, entry in self.store.read("health").items():
            try:
                if not isinstance(entry, dict) or entry["source"] != key:
                    continue
                row = dict(entry)
                row["status"] = SourceStatus(row["status"])
                for field, parser in (
                    ("observation_date", date.fromisoformat),
                    ("fetched_at", datetime.fromisoformat),
                    ("checked_at", datetime.fromisoformat),
                ):
                    if row[field] is not None:
                        row[field] = parser(row[field])
                if row["checked_at"] is not None and row["checked_at"].utcoffset() is not None:
                    self.register(SourceHealthRecord(**row))
            except (KeyError, ValueError, TypeError):
                continue


def result[T](
    registry: HealthRegistry,
    source: str,
    data: T | None,
    *,
    frequency: str,
    max_age_days: int,
    observation_date: date | None = None,
    fetched_at: datetime | None = None,
    checked_at: datetime | None = None,
    as_of: date | None = None,
    cached: bool = False,
    expired: bool = False,
    error: str | None = None,
    discontinued_after: date | None = None,
    provenance: str | None = None,
    max_future_days: int | None = None,
) -> FetchResult[T]:
    checked_at = checked_at or utc_now()
    as_of = as_of or checked_at.date()
    effective_as_of = as_of
    delay = observation_age(observation_date, as_of) if observation_date is not None else None
    if discontinued_after is not None and observation_date is not None:
        effective_as_of = min(as_of, discontinued_after)
        if observation_date >= discontinued_after:
            delay = None
    future_days = max_future_days if max_future_days is not None else scheduled_future_window(source)
    if data is None or observation_date is None or fetched_at is None:
        status = SourceStatus.UNAVAILABLE
    elif expired or not is_fresh(observation_date, effective_as_of, max_age_days, max_future_days=future_days):
        status = SourceStatus.STALE
    else:
        status = SourceStatus.CACHED if cached else SourceStatus.LIVE
    record = SourceHealthRecord(source, status, observation_date, fetched_at, checked_at,
                                frequency, delay, error, provenance)
    registry.register(record)
    return FetchResult(data, record)


def series_result(
    registry: HealthRegistry, source: str, series: TimeSeries | None, *,
    frequency: str, max_age_days: int, as_of: date | None = None,
    cached: bool = False, error: str | None = None, discontinued_after: date | None = None,
    max_future_days: int | None = None,
) -> FetchResult[TimeSeries]:
    return result(
        registry, source, series if series and series.points else None,
        frequency=frequency, max_age_days=max_age_days,
        observation_date=series.observation_date if series else None,
        fetched_at=series.fetched_at if series else None, as_of=as_of,
        cached=cached, error=error or (None if series and series.points else "无有效观测"),
        discontinued_after=discontinued_after, max_future_days=max_future_days,
    )
