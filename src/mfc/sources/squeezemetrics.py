"""SqueezeMetrics 暗池指数及配套的日频标普数据。"""
import csv
from dataclasses import asdict, dataclass
from datetime import date, datetime
from io import StringIO

import requests

from mfc.health import HealthRegistry, result
from mfc.http_client import HttpClient
from mfc.models import FetchResult, utc_now

from ._values import number

DIX_URL = "https://squeezemetrics.com/monitor/static/DIX.csv"
DIX_SOURCE_ID = "squeezemetrics:DIX"
DIX_MAX_AGE_DAYS = 8
DIX_HISTORY_LIMIT = 1100


@dataclass(frozen=True, slots=True)
class DixObservation:
    observation_date: date
    fetched_at: datetime
    dix_pct: float
    gex_bn: float
    spx: float


def parse_dix_csv(csv_text: str, fetched_at: datetime, *, as_of: date | None = None) -> tuple[DixObservation, ...]:
    reader = csv.DictReader(StringIO(csv_text.lstrip("\ufeff")))
    if not {"date", "price", "dix", "gex"}.issubset(reader.fieldnames or ()):
        raise ValueError("SqueezeMetrics CSV 列名不完整")
    rows = {}
    for row in reader:
        try:
            day = date.fromisoformat((row.get("date") or "").strip())
        except ValueError:
            continue
        if as_of is not None and day > as_of:
            continue
        spx, dix, gex = (number(row.get(key)) for key in ("price", "dix", "gex"))
        if None in (spx, dix, gex):
            continue
        dix_pct = number(dix * 100.0)
        if dix_pct is not None:
            rows[day] = DixObservation(day, fetched_at, dix_pct, gex / 1e9, spx)
    return tuple(rows[day] for day in sorted(rows)[-DIX_HISTORY_LIMIT:])


def _read_history(registry: HealthRegistry, as_of: date) -> tuple[DixObservation, ...]:
    rows = {}
    for entry in registry.store.read("dix-history", []):
        try:
            day = date.fromisoformat(entry["observation_date"])
            stamp = datetime.fromisoformat(entry["fetched_at"])
            values = [number(entry[key]) for key in ("dix_pct", "gex_bn", "spx")]
        except (KeyError, TypeError, ValueError):
            continue
        if day <= as_of and stamp.utcoffset() is not None and None not in values:
            rows[day] = DixObservation(day, stamp, *values)
    return tuple(rows[day] for day in sorted(rows)[-DIX_HISTORY_LIMIT:])


def _save_history(registry: HealthRegistry, rows: tuple[DixObservation, ...]) -> None:
    payload = [{**asdict(row), "observation_date": row.observation_date.isoformat(),
                "fetched_at": row.fetched_at.isoformat()} for row in rows]

    def keep_newest(existing):
        # 避免历史回放和较晚完成的并发请求替换更新的缓存。
        current = existing[-1] if existing and isinstance(existing[-1], dict) else {}
        latest = payload[-1]
        if (str(current.get("observation_date", "")), str(current.get("fetched_at", ""))) > (
            latest["observation_date"], latest["fetched_at"],
        ):
            return existing
        return payload

    registry.store.update("dix-history", keep_newest, [])


class SqueezeMetricsSource:
    def __init__(self, client: HttpClient, health: HealthRegistry) -> None:
        self.client, self.health = client, health

    def fetch(self, *, as_of: date, save_state: bool = True) -> FetchResult[tuple[DixObservation, ...]]:
        error = None
        cached = False
        try:
            response = self.client.get(DIX_URL, timeout=20, headers={"User-Agent": "market-fragility-cn/0.1"})
            rows = parse_dix_csv(response.text, utc_now(), as_of=as_of)
            if not rows:
                raise ValueError("SqueezeMetrics CSV 缺少有效观测")
        except (requests.RequestException, OSError, ValueError, csv.Error) as exc:
            error = f"SqueezeMetrics 采集失败（{type(exc).__name__}），已检查本地缓存"
            rows = _read_history(self.health, as_of)
            cached = bool(rows)
        else:
            if save_state:
                try:
                    _save_history(self.health, rows)
                except OSError:
                    error = "SqueezeMetrics 缓存无法写入"
        latest = rows[-1] if rows else None
        return result(
            self.health, DIX_SOURCE_ID, rows or None, frequency="日频", max_age_days=DIX_MAX_AGE_DAYS,
            observation_date=latest.observation_date if latest else None,
            fetched_at=latest.fetched_at if latest else None, as_of=as_of, cached=cached, error=error,
        )
