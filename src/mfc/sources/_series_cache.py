import csv
from datetime import UTC, date, datetime
from pathlib import Path
from threading import RLock

from mfc.models import SeriesPoint
from mfc.state_store import atomic_text

from ._values import iso_date, number

_cache_lock = RLock()


def read_cache(path: Path, ids: tuple[str, ...]) -> dict[str, dict[date, SeriesPoint]]:
    columns: dict[str, dict[date, SeriesPoint]] = {id: {} for id in ids}
    with _cache_lock:
        try:
            with path.open(encoding="utf-8-sig", newline="") as file:
                rows = csv.DictReader(file)
                file_timestamp = datetime.fromtimestamp(path.stat().st_mtime, UTC)
                for row in rows:
                    try:
                        day = iso_date(row.get("observation_date") or row["DATE"])
                        timestamp = (
                            datetime.fromisoformat(row["fetched_at"])
                            if row.get("fetched_at") else file_timestamp
                        )
                        if timestamp.utcoffset() is None:
                            continue
                    except (KeyError, ValueError, TypeError):
                        continue
                    for id in ids:
                        value = number(row.get(id))
                        if value is not None:
                            columns[id][day] = SeriesPoint(day, value, timestamp)
        except FileNotFoundError:
            pass
    return columns


def merge_cache(
    path: Path, updates: dict[str, dict[date, float]], fetched_at: datetime
) -> dict[str, dict[date, SeriesPoint]]:
    ids = tuple(updates)
    with _cache_lock:
        columns = read_cache(path, ids)
        for id, observations in updates.items():
            for day, value in observations.items():
                existing = columns[id].get(day)
                if existing is None or existing.fetched_at <= fetched_at:
                    columns[id][day] = SeriesPoint(day, value, fetched_at)
        dates = sorted({day for column in columns.values() for day in column})
        with atomic_text(path) as file:
            writer = csv.writer(file)
            writer.writerow(("observation_date", *ids, "fetched_at"))
            for day in dates:
                points = [columns[id].get(day) for id in ids]
                timestamps = {point.fetched_at for point in points if point is not None}
                if len(timestamps) != 1 and len(ids) > 1:
                    raise ValueError("多列缓存同日观测必须来自同一份发布")
                writer.writerow((
                    day, *(point.value if point else "" for point in points),
                    max(timestamps).isoformat(),
                ))
    return columns
