import csv
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from io import StringIO
from math import isfinite
from pathlib import Path
from statistics import median
from threading import Semaphore

from mfc.health import HealthRegistry, series_result
from mfc.http_client import HttpClient, redact_secrets
from mfc.models import FetchResult, SeriesPoint, TimeSeries, utc_now

from ._series_cache import merge_cache, read_cache
from ._values import iso_date, number
from .fred_catalog import CATALOG, FRED_IDS, SeriesSpec

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_API_OBSERVATIONS = "https://api.stlouisfed.org/fred/series/observations"
FRED_MAX_WORKERS = 2
DAILY_WEEKLY_LOOKBACK_DAYS = 35
LOW_FREQ_LOOKBACK_DAYS = 180
LOW_FREQ_MEDIAN_GAP_DAYS = 20


def parse_fred_csv(text: str, id: str) -> dict[date, float]:
    rows = csv.DictReader(StringIO(text.lstrip("\ufeff")))
    fields = rows.fieldnames or []
    date_field = next((field for field in fields if field.lower() in {"date", "observation_date"}), None)
    if date_field is None or id not in fields:
        raise ValueError(f"FRED CSV 缺少日期或 {id} 列")
    values = {}
    for row in rows:
        value = number(row.get(id))
        if value is not None:
            values[iso_date(row[date_field])] = value
    if not values:
        raise ValueError(f"FRED {id} 无有效观测")
    return values


def parse_fred_json(payload: object, id: str, *, allow_empty: bool = False) -> dict[date, float]:
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise ValueError(f"FRED JSON 缺少 observations 字段 ({id})")
    values: dict[date, float] = {}
    for row in payload["observations"]:
        if not isinstance(row, dict) or "date" not in row:
            continue
        value = number(row.get("value"))
        if value is not None:
            values[iso_date(row["date"])] = value
    if not values and not allow_empty:
        raise ValueError(f"FRED {id} 无有效观测")
    return values


def _incremental_start(existing: dict[date, SeriesPoint], spec: SeriesSpec) -> date | None:
    if not existing:
        return None
    dates = sorted(existing)
    last_date = dates[-1]
    if len(dates) >= 2:
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        lookback = LOW_FREQ_LOOKBACK_DAYS if median(gaps) > LOW_FREQ_MEDIAN_GAP_DAYS else DAILY_WEEKLY_LOOKBACK_DAYS
    else:
        freq = spec.frequency.lower()
        lookback = LOW_FREQ_LOOKBACK_DAYS if ("month" in freq or "quarter" in freq) else DAILY_WEEKLY_LOOKBACK_DAYS
    return last_date - timedelta(days=lookback)


class FredSource:
    def __init__(
        self,
        client: HttpClient,
        health: HealthRegistry,
        data_dir: Path | str | None = None,
        *,
        api_key: str | None = None,
        max_concurrency: int = FRED_MAX_WORKERS,
    ):
        self.client = client
        self.health = health
        self.cache_dir = Path(data_dir or health.store.data_dir) / "fred-cache"
        self._api_key = api_key
        self._semaphore = Semaphore(max(1, min(max_concurrency, FRED_MAX_WORKERS)))

    def _resolve_api_key(self) -> str:
        raw = self._api_key if self._api_key is not None else os.getenv("FRED_API_KEY", "")
        return raw.strip()

    def _read_existing_cache(self, path: Path, id: str) -> dict[date, SeriesPoint]:
        try:
            return read_cache(path, (id,))[id]
        except (OSError, ValueError, csv.Error):
            return {}

    def fetch(self, id: str, *, as_of: date | None = None) -> FetchResult[TimeSeries]:
        name = f"fred:{id}"
        spec = CATALOG.get(id)
        if spec is None or spec.provider != "FRED":
            return series_result(self.health, name, None, frequency="未知", max_age_days=0,
                                 as_of=as_of, error=f"{id} 不在 FRED 目录")
        path = self.cache_dir / f"{id}.csv"
        cached = True
        error = None
        points = {}
        values = None
        force_cache = os.getenv("MFCN_FORCE_FRED_CACHE") == "1"
        if spec.discontinued_after is not None and not force_cache:
            archive = self._read_existing_cache(path, id)
            if archive and max(archive) >= spec.discontinued_after:
                points = archive
                cached = False
        if force_cache:
            error = "已启用 FRED 离线缓存模式"
        elif cached:
            api_key = self._resolve_api_key()
            try:
                if api_key:
                    existing = self._read_existing_cache(path, id)
                    obs_start = _incremental_start(existing, spec)
                    params = {
                        "series_id": id,
                        "api_key": api_key,
                        "file_type": "json",
                        "sort_order": "asc",
                    }
                    if obs_start is not None:
                        params["observation_start"] = obs_start.isoformat()
                    with self._semaphore:
                        response = self.client.get(FRED_API_OBSERVATIONS, params=params)
                    values = parse_fred_json(response.json(), id, allow_empty=obs_start is not None)
                else:
                    # 保持 Requests 原生 User-Agent。当前 FRED 对完全省略该头的请求读超时。
                    with self._semaphore:
                        response = self.client.get(f"{FRED_CSV}?id={id}")
                    values = parse_fred_csv(response.text, id)
                fetched_at = utc_now()
            except Exception as exc:
                error = redact_secrets(f"FRED 抓取失败 ({type(exc).__name__}): {exc}", api_key)
        if values is not None:
            try:
                points = merge_cache(path, {id: values}, fetched_at)[id]
                cached = max(points) not in values
                if cached:
                    error = "FRED 本次响应早于缓存中的最近观测"
            except (OSError, ValueError, csv.Error) as exc:
                points = {day: SeriesPoint(day, value, fetched_at) for day, value in values.items()}
                cached = False
                error = redact_secrets(f"FRED 缓存写入失败: {exc}")
        elif cached:
            try:
                points = read_cache(path, (id,))[id]
                if not points:
                    error = f"{error}；缓存无有效观测"
            except (OSError, ValueError, csv.Error) as exc:
                error = f"{error}；FRED 缓存读取失败: {exc}"
        return series_result(self.health, name, self._series(spec, points), frequency=spec.frequency,
                             max_age_days=spec.max_age_days, as_of=as_of, cached=cached, error=error,
                             discontinued_after=spec.discontinued_after)

    @staticmethod
    def _series(spec: SeriesSpec, points: dict[date, SeriesPoint]) -> TimeSeries:
        converted = []
        for _, point in sorted(points.items()):
            value = point.value * spec.multiplier
            if isfinite(value):
                converted.append(replace(point, value=value))
        return TimeSeries(spec.id, tuple(converted), spec.display_unit, spec.frequency,
                          spec.provider, spec.max_age_days)

    def fetch_many(
        self, ids=FRED_IDS, *, workers: int = FRED_MAX_WORKERS, as_of: date | None = None,
    ) -> dict[str, FetchResult[TimeSeries]]:
        unique_ids = tuple(dict.fromkeys(ids))
        capped_workers = max(1, min(workers, FRED_MAX_WORKERS))
        with ThreadPoolExecutor(max_workers=capped_workers) as pool:
            results = pool.map(lambda id: self.fetch(id, as_of=as_of), unique_ids)
            return dict(zip(unique_ids, results, strict=True))
