from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from math import isfinite


class SourceStatus(StrEnum):
    LIVE = "live"
    CACHED = "cached"
    STALE = "stale"
    UNAVAILABLE = "unavailable"

    @property
    def label_zh(self) -> str:
        return {
            self.LIVE: "在线",
            self.CACHED: "缓存",
            self.STALE: "过期",
            self.UNAVAILABLE: "不可用",
        }[self]


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    observation_date: date
    value: float
    fetched_at: datetime

    def __post_init__(self) -> None:
        if not isfinite(self.value):
            raise ValueError("观测值必须是有限数值")
        if self.fetched_at.utcoffset() is None:
            raise ValueError("抓取时间必须包含时区")


@dataclass(frozen=True, slots=True)
class TimeSeries:
    id: str
    points: tuple[SeriesPoint, ...]
    unit: str
    frequency: str
    source: str
    max_age_days: int

    def __post_init__(self) -> None:
        dates = [point.observation_date for point in self.points]
        if dates != sorted(set(dates)):
            raise ValueError("观测日期必须唯一且升序")
        if self.max_age_days < 0:
            raise ValueError("允许的过期天数不得为负")

    @property
    def latest(self) -> SeriesPoint | None:
        return self.points[-1] if self.points else None

    @property
    def observation_date(self) -> date | None:
        return self.latest.observation_date if self.latest else None

    @property
    def fetched_at(self) -> datetime | None:
        return self.latest.fetched_at if self.latest else None


@dataclass(frozen=True, slots=True)
class SourceHealthRecord:
    source: str
    status: SourceStatus
    observation_date: date | None
    fetched_at: datetime | None
    checked_at: datetime
    frequency: str
    delay_days: int | None
    error: str | None = None
    provenance: str | None = None


@dataclass(frozen=True, slots=True)
class FetchResult[T]:
    data: T | None
    health: SourceHealthRecord

    @property
    def status(self) -> SourceStatus:
        return self.health.status


def utc_now() -> datetime:
    return datetime.now(UTC)
