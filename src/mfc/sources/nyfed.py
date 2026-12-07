from collections import defaultdict
from datetime import date, timedelta

import requests

from mfc.health import HealthRegistry, series_result
from mfc.http_client import HttpClient
from mfc.models import TimeSeries, utc_now

from ._values import iso_date, make_series, number
from ._series_cache import merge_cache, read_cache
from .fred_catalog import CATALOG

MARKETS = "https://markets.newyorkfed.org/api"
SOFR_FIELDS = {
    "SOFR": "percentRate", "SOFR1": "percentPercentile1", "SOFR25": "percentPercentile25",
    "SOFR75": "percentPercentile75", "SOFR99": "percentPercentile99", "SOFRVOL": "volumeInBillions",
}
BGCR_FIELDS = {"BGCR": "percentRate", "BGCRVOL": "volumeInBillions"}


def parse_reference_rates(payload: dict, fields: dict[str, str]) -> dict[str, dict[date, float]]:
    series: dict[str, dict[date, float]] = {id: {} for id in fields}
    for row in payload["refRates"]:
        day = iso_date(row["effectiveDate"])
        for id, field in fields.items():
            value = number(row.get(field))
            if value is not None:
                series[id][day] = value
    return series


def parse_operations(
    payload: dict, *, overnight_only: bool = False, limit: int | None = None,
) -> dict[date, float]:
    totals: dict[date, float] = defaultdict(float)
    operations = {}
    rows = payload.get("repo", payload)["operations"]
    for row in rows:
        if row.get("auctionStatus", "Results").casefold() != "results":
            continue
        if overnight_only and row.get("term", "").casefold() != "overnight":
            continue
        day = iso_date(row["operationDate"])
        amount = number(row.get("totalAmtAccepted"))
        if amount is None or amount < 0:
            continue
        key = (day, row.get("operationId") or (row.get("releaseTime"), row.get("closeTime")))
        updated = row.get("lastUpdated") or ""
        if key not in operations or updated >= operations[key][0]:
            operations[key] = (updated, amount)
    for (day, _), (_, amount) in operations.items():
        totals[day] += amount / 1_000_000_000
    # last/N 按操作记录截取，最早一天的部分操作可能落在窗口以外。
    if limit is not None and len(rows) >= limit and len(totals) > 1:
        del totals[min(totals)]
    return dict(totals)


class NYFedSource:
    def __init__(self, client: HttpClient, health: HealthRegistry):
        self.client = client
        self.health = health

    def fetch_sofr(self, *, as_of: date | None = None):
        return self._rates("/rates/secured/sofr/last/15.json", SOFR_FIELDS, as_of)

    def fetch_bgcr(self, *, as_of: date | None = None):
        return self._rates("/rates/secured/bgcr/last/1000.json", BGCR_FIELDS, as_of,
                           bgcr_fallback=True)

    def fetch_repo(self, *, as_of: date | None = None):
        return self._operations("/rp/repo/all/results/last/40.json", "NYFED_REPO", as_of, limit=40)

    def fetch_on_rrp(self, *, as_of: date | None = None):
        return self._operations("/rp/reverserepo/all/results/last/500.json", "NYFED_ON_RRP", as_of,
                                overnight_only=True)

    def _rates(self, path, fields, as_of, *, bgcr_fallback=False):
        error = None
        try:
            try:
                payload = self.client.get(MARKETS + path).json()
            except requests.HTTPError as exc:
                if not bgcr_fallback or exc.response is None or exc.response.status_code != 400:
                    raise
                end = as_of or utc_now().date()
                start = end - timedelta(days=1700)
                payload = self.client.get(
                    MARKETS + "/rates/secured/bgcr/search.json",
                    params={"startDate": start.isoformat(), "endDate": end.isoformat()},
                ).json()
                payload = {"refRates": sorted(payload["refRates"], key=lambda row: row["effectiveDate"])[-1000:]}
            data = parse_reference_rates(payload, fields)
            fetched_at = utc_now()
        except Exception as exc:
            data = {}
            fetched_at = None
            error = f"{type(exc).__name__}: {exc}"
        if bgcr_fallback:
            return {id: self._bgcr_result(id, data.get(id, {}), fetched_at, as_of, error)
                    for id in fields}
        return {
            id: self._result(id, data.get(id, {}), fetched_at, CATALOG[id].display_unit, as_of, error)
            for id in fields
        }

    def _bgcr_result(self, id, values, fetched_at, as_of, error):
        path = self.health.store.data_dir / "fred-cache" / f"NYFED_{id}.csv"
        spec = CATALOG[id]
        try:
            if values:
                points = merge_cache(path, {id: values}, fetched_at)[id]
            else:
                points = read_cache(path, (id,))[id]
            series = TimeSeries(id, tuple(points[day] for day in sorted(points)),
                                spec.display_unit, spec.frequency, "NY Fed", spec.max_age_days)
            return series_result(self.health, f"nyfed:{id}", series, frequency=spec.frequency,
                                 max_age_days=spec.max_age_days, as_of=as_of,
                                 cached=series.observation_date not in values, error=error)
        except (OSError, ValueError) as exc:
            return self._result(id, values, fetched_at, spec.display_unit, as_of,
                                f"BGCR 缓存不可用: {exc}")

    def _operations(self, path, id, as_of, *, overnight_only=False, limit=None):
        try:
            data = parse_operations(self.client.get(MARKETS + path).json(),
                                    overnight_only=overnight_only, limit=limit)
            return self._result(id, data, utc_now(), "十亿美元", as_of)
        except Exception as exc:
            return self._result(id, {}, None, "十亿美元", as_of, f"{type(exc).__name__}: {exc}")

    def _result(self, id, values, fetched_at, unit, as_of, error=None):
        age = CATALOG[id].max_age_days if id in CATALOG else 5
        series = make_series(id, values, fetched_at, unit=unit, frequency="Daily", source="NY Fed",
                             max_age_days=age) if values else None
        return series_result(self.health, f"nyfed:{id}", series, frequency="Daily", max_age_days=age,
                             as_of=as_of, error=error)
