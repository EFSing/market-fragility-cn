import csv
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from io import StringIO
from math import isfinite
from pathlib import Path

from mfc.health import HealthRegistry, series_result
from mfc.http_client import HttpClient
from mfc.models import FetchResult, SeriesPoint, TimeSeries, utc_now

from ._series_cache import merge_cache, read_cache
from ._values import iso_date, number
from .fred_catalog import CATALOG, FRED_IDS, SeriesSpec

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"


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


class FredSource:
    def __init__(self, client: HttpClient, health: HealthRegistry, data_dir: Path | str | None = None):
        self.client = client
        self.health = health
        self.cache_dir = Path(data_dir or health.store.data_dir) / "fred-cache"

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
            try:
                archive = read_cache(path, (id,))[id]
            except (OSError, ValueError, csv.Error):
                archive = {}
            if archive and max(archive) >= spec.discontinued_after:
                points = archive
                cached = False
        if force_cache:
            error = "已启用 FRED 离线缓存模式"
        elif cached:
            try:
                # 保持 Requests 原生 User-Agent。当前 FRED 对完全省略该头的请求读超时。
                response = self.client.get(f"{FRED_CSV}?id={id}")
                values = parse_fred_csv(response.text, id)
                fetched_at = utc_now()
            except Exception as exc:
                error = f"FRED 抓取失败 ({type(exc).__name__}): {exc}"
        if values is not None:
            try:
                points = merge_cache(path, {id: values}, fetched_at)[id]
                cached = max(points) not in values
                if cached:
                    error = "FRED 本次响应早于缓存中的最近观测"
            except (OSError, ValueError, csv.Error) as exc:
                points = {day: SeriesPoint(day, value, fetched_at) for day, value in values.items()}
                cached = False
                error = f"FRED 缓存写入失败: {exc}"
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
        self, ids=FRED_IDS, *, workers: int = 6, as_of: date | None = None,
    ) -> dict[str, FetchResult[TimeSeries]]:
        unique_ids = tuple(dict.fromkeys(ids))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = pool.map(lambda id: self.fetch(id, as_of=as_of), unique_ids)
            return dict(zip(unique_ids, results, strict=True))
