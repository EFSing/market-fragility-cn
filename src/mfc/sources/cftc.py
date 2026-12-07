from collections import defaultdict
from datetime import date, datetime, timedelta

from mfc.health import HealthRegistry, result
from mfc.http_client import HttpClient
from mfc.models import TimeSeries, utc_now

from ._values import iso_date, make_series, number

CFTC_API = "https://publicreporting.cftc.gov/resource"
TFF = "gpe5-46if"
DISAGGREGATED = "72hh-3qpy"
DATE_FIELD = "report_date_as_yyyy_mm_dd"
CODE_FIELD = "cftc_contract_market_code"
TFF_MARKETS = {
    "042601": "UST2Y", "044601": "UST5Y", "043602": "UST10Y",
    "20974+": "NDX", "13874+": "SP500",
}
DISAGGREGATED_MARKETS = {"067651": "WTI", "088691": "GOLD", "023651": "NATGAS", "085692": "COPPER"}
TFF_FIELDS = {
    "leveraged_funds": ("lev_money_positions_long", "lev_money_positions_short"),
    "asset_managers": ("asset_mgr_positions_long", "asset_mgr_positions_short"),
}
DISAGGREGATED_FIELDS = {"managed_money": ("m_money_positions_long_all", "m_money_positions_short_all")}
_REPORTS = {
    TFF: ("tff", TFF_MARKETS, TFF_FIELDS),
    DISAGGREGATED: ("disaggregated", DISAGGREGATED_MARKETS, DISAGGREGATED_FIELDS),
}
MAX_AGE_DAYS = 15
FREQUENCY = "Weekly, As of Tuesday"


def parse_positions(
    rows: list[dict], dataset: str, fetched_at: datetime,
) -> dict[str, TimeSeries]:
    name, markets, fields = _REPORTS[dataset]
    observations: dict[str, dict[date, float]] = defaultdict(dict)
    for row in rows:
        market = markets.get(str(row.get(CODE_FIELD, "")).strip())
        if market is None:
            continue
        day = iso_date(row[DATE_FIELD])
        for category, (long_field, short_field) in fields.items():
            long, short = number(row.get(long_field)), number(row.get(short_field))
            if long is None or short is None or not (long.is_integer() and short.is_integer()):
                continue
            if min(long, short) < 0:
                continue
            for side, value in (("long", long), ("short", short), ("net", long - short)):
                observations[f"{market}.{category}.{side}"][day] = value
    return {
        id: make_series(id, data, fetched_at, unit="合约张数", frequency=FREQUENCY,
                        source=f"CFTC {name}", max_age_days=MAX_AGE_DAYS)
        for id, data in sorted(observations.items())
    }


class CftcSource:
    def __init__(self, client: HttpClient, health: HealthRegistry):
        self.client = client
        self.health = health

    def fetch_tff(self, *, as_of: date | None = None, weeks: int = 312):
        return self._fetch(TFF, as_of=as_of, weeks=weeks)

    def fetch_disaggregated(self, *, as_of: date | None = None, weeks: int = 312):
        return self._fetch(DISAGGREGATED, as_of=as_of, weeks=weeks)

    def _fetch(self, dataset, *, as_of, weeks):
        name, markets, _ = _REPORTS[dataset]
        as_of = as_of or utc_now().date()
        points = {}
        error = None
        try:
            if not 1 <= weeks <= 1040:
                raise ValueError("CFTC 周数应在 1 至 1040 之间")
            codes = ",".join(f"'{code}'" for code in markets)
            start = as_of - timedelta(weeks=weeks)
            params = {
                "$where": f"{CODE_FIELD} in ({codes}) AND {DATE_FIELD} >= '{start}T00:00:00'"
                          f" AND {DATE_FIELD} <= '{as_of}T23:59:59'",
                "$order": f"{DATE_FIELD},{CODE_FIELD}",
                "$limit": len(markets) * (weeks + 2),
            }
            rows = self.client.get(f"{CFTC_API}/{dataset}.json", params=params).json()
            if not isinstance(rows, list):
                raise ValueError("CFTC 响应必须是数组")
            points = parse_positions(rows, dataset, utc_now())
            present = {id.split(".")[0] for id in points}
            missing = sorted(set(markets.values()) - present)
            if missing:
                error = f"缺少品种: {', '.join(missing)}"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        for id, series in points.items():
            result(self.health, f"cftc:{id}", series, frequency=FREQUENCY, max_age_days=MAX_AGE_DAYS,
                   observation_date=series.observation_date, fetched_at=series.fetched_at, as_of=as_of)
        first = min(points.values(), key=lambda series: series.observation_date) if points else None
        return result(self.health, f"cftc:{name}", points or None, frequency=FREQUENCY,
                      max_age_days=MAX_AGE_DAYS, error=error, as_of=as_of,
                      observation_date=first.observation_date if first else None,
                      fetched_at=first.fetched_at if first else None)
