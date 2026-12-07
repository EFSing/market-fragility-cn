from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
import json
from threading import RLock

from mfc.health import HealthRegistry, result, series_result
from mfc.http_client import HttpClient
from mfc.models import SourceStatus, utc_now
from mfc.state_store import atomic_text

from ._values import iso_date, make_series, number

FISCAL_API = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting"
DTS_PATH = "/dts/operating_cash_balance"
AUCTION_PATH = "/od/auctions_query"
AUCTION_V2_PATH = "/od/treasury_securities_auctions_v2"
UPCOMING_PATH = "/od/upcoming_auctions"
UPCOMING_V2_PATH = "/od/upcoming_auctions_v2"
TREASURY_DIRECT = "https://www.treasurydirect.gov/TA_WS/securities/auctioned"
_AUCTION_LOCK = RLock()
_DATE_FIELDS = ("auction_date", "issue_date", "announced_date", "observation_date")


def _closing_tga(row: dict) -> bool:
    label = str(row.get("account_type", "")).casefold()
    return ("treasury general account" in label or "tga" in label) and "closing balance" in label


def parse_dts(rows: list[dict]) -> dict[date, float]:
    observations = {}
    for row in rows:
        if not _closing_tga(row):
            continue
        value = number(row.get("close_today_bal"))
        if value is None:
            # 当期接口把标为 Closing Balance 的今日值放在 open_today_bal。
            value = number(row.get("open_today_bal"))
        if value is not None:
            observations[iso_date(row["record_date"])] = value / 1000
    return observations


def _optional_date(value: str | None) -> date | None:
    return iso_date(value) if value and value != "null" else None


def _dollars(value: object) -> int | None:
    if value in (None, "", "null"):
        return None
    try:
        amount = Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        return None
    return int(amount)


def term_years(term: str) -> float | None:
    units = {"year": 1, "month": 1 / 12, "week": 7 / 365, "day": 1 / 365}
    parts = re.findall(r"(\d+)\s*[- ]?\s*(year|month|week|day)s?\b", term.lower())
    return sum(int(value) * units[unit] for value, unit in parts) if parts else None


@dataclass(frozen=True, slots=True)
class Auction:
    cusip: str
    security_type: str
    security_term: str
    auction_date: date
    issue_date: date
    announced_date: date | None
    offering_usd: int | None
    accepted_usd: int | None
    observation_date: date
    fetched_at: datetime
    source: str
    floating_rate: bool = False
    original_term: str | None = None

    @property
    def term_years(self) -> float | None:
        return term_years(self.original_term or self.security_term)

    @property
    def is_duration_coupon(self) -> bool:
        kind = self.security_type.strip().casefold()
        is_frn = self.floating_rate or re.search(r"\bfrn\b|floating.rate", self.security_term, re.I)
        tenor = self.term_years
        return (kind in {"note", "bond", "tips", "treasury inflation-protected securities"}
                and not is_frn and tenor is not None and tenor >= 1.5)

    @property
    def coupon(self) -> bool:
        return self.security_type.casefold() in {
            "note", "bond", "tips", "frn", "floating rate note", "floating rate notes",
        }


def parse_auctions(rows: list[dict], fetched_at: datetime, *, source: str) -> tuple[Auction, ...]:
    records = []
    for row in rows:
        auction = _optional_date(row.get("auction_date") or row.get("comp_auction_close_date")
                                 or row.get("competitiveAuctionCloseDate"))
        issue = _optional_date(row.get("issue_date") or row.get("issueDate"))
        announced = _optional_date(row.get("announcemt_date") or row.get("announcementDate"))
        cusip = str(row.get("cusip") or "").strip().upper()
        if not cusip or cusip == "NULL" or auction is None or issue is None:
            continue
        offering = _dollars(row.get("offering_amt", row.get("offeringAmount")))
        accepted = next((amount for field in ("total_accepted", "total_par_awarded", "grand_total_par_awarded",
                                               "totalParAwarded", "grandTotalParAwarded")
                         if (amount := _dollars(row.get(field))) is not None), None)
        if accepted is not None and auction <= fetched_at.date():
            observation = auction
        else:
            reported = _optional_date(row.get("record_date"))
            observation = next((day for day in (announced, reported, auction)
                                if day is not None and day <= fetched_at.date()), None)
        if observation is None:
            continue
        flags = (row.get("floating_rate"), row.get("floatingRate"), row.get("frn"))
        floating = any(str(flag).strip().casefold() in {"yes", "y", "1", "true"} for flag in flags)
        records.append(Auction(
            cusip, str(row.get("security_type") or row["securityType"]),
            str(row.get("security_term") or row.get("security_desc") or row.get("securityTerm") or ""),
            auction, issue, announced, offering, accepted, observation, fetched_at, source,
            floating, row.get("original_security_term") or row.get("originalSecurityTerm"),
        ))
    return merge_auctions(tuple(records))


def merge_auctions(*feeds: tuple[Auction, ...]) -> tuple[Auction, ...]:
    """按 CUSIP 和拍卖日去重。更早传入的来源字段优先，次源补缺。"""
    merged: dict[tuple[str, date], Auction] = {}
    for feed in feeds:
        for row in feed:
            key = row.cusip, row.auction_date
            primary = merged.get(key)
            if primary is not None:
                merged[key] = replace(
                    primary, announced_date=primary.announced_date or row.announced_date,
                    offering_usd=primary.offering_usd if primary.offering_usd is not None else row.offering_usd,
                    accepted_usd=primary.accepted_usd if primary.accepted_usd is not None else row.accepted_usd,
                    observation_date=max(primary.observation_date, row.observation_date),
                    fetched_at=max(primary.fetched_at, row.fetched_at),
                    floating_rate=primary.floating_rate or row.floating_rate,
                    original_term=primary.original_term or row.original_term,
                )
            else:
                merged[key] = row
    return tuple(sorted(merged.values(), key=lambda row: (row.auction_date, row.cusip)))


def coupon_settlements(
    auctions: tuple[Auction, ...], start: date, end: date, *, minimum_usd: int = 30_000_000_000,
) -> dict[date, int]:
    totals: dict[date, int] = defaultdict(int)
    for row in merge_auctions(auctions):
        if row.coupon and start <= row.issue_date <= end and row.offering_usd is not None:
            totals[row.issue_date] += row.offering_usd
    return {day: amount for day, amount in sorted(totals.items()) if amount >= minimum_usd}


def coupon_supply_13w(auctions: tuple[Auction, ...], as_of: date) -> dict[date, int]:
    return coupon_settlements(auctions, as_of - timedelta(days=90), as_of, minimum_usd=0)


class TreasurySource:
    def __init__(self, client: HttpClient, health: HealthRegistry):
        self.client = client
        self.health = health
        self.archive = health.store.data_dir / "fred-cache" / "TREASURY_AUCTIONS.json"

    def _pages(self, path: str, params: dict, *, page_size: int = 500, max_pages: int = 8):
        for page in range(1, max_pages + 1):
            query = {**params, "page[number]": page, "page[size]": page_size}
            payload = self.client.get(FISCAL_API + path, params=query).json()
            rows = payload["data"]
            if not isinstance(rows, list) or (not rows and page > 1):
                raise ValueError("Fiscal Data 分页结构异常")
            yield from rows
            if not payload.get("links", {}).get("next"):
                return
        raise ValueError(f"Fiscal Data 超过 {max_pages} 页")

    def fetch_dts(self, *, as_of: date | None = None, days: int = 40):
        as_of = as_of or utc_now().date()
        start = as_of - timedelta(days=days)
        params = {"filter": f"record_date:gte:{start},record_date:lte:{as_of}", "sort": "-record_date"}
        try:
            observations = parse_dts(list(self._pages(DTS_PATH, params)))
            series = make_series("TGA_DTS", observations, utc_now(), unit="十亿美元",
                                 frequency="Daily", source="Treasury Fiscal Data DTS", max_age_days=7)
            return series_result(self.health, "treasury:dts", series, frequency="Daily",
                                 max_age_days=7, as_of=as_of)
        except Exception as exc:
            return series_result(self.health, "treasury:dts", None, frequency="Daily",
                                 max_age_days=7, as_of=as_of, error=f"{type(exc).__name__}: {exc}")

    def _auction_result(self, key, data, checked, as_of, error=None, *, allow_empty=False, cached=False):
        observations = [row.observation_date for row in data or () if row.observation_date <= as_of]
        if not observations and not allow_empty:
            data = None
            error = error or "无有效拍卖记录"
        snapshot = checked.date() if allow_empty and data is not None else None
        fetched = max((row.fetched_at for row in data), default=checked) if data is not None else None
        return result(
            self.health, key, data, frequency="拍卖公告／结果", max_age_days=21,
            observation_date=max(observations, default=snapshot), fetched_at=fetched,
            as_of=as_of, error=error, cached=cached,
        )

    def _fiscal_auctions(self, path, start, end, *, upcoming=False, max_pages=8):
        field = "comp_auction_close_date" if path in {AUCTION_V2_PATH, UPCOMING_V2_PATH} else "auction_date"
        date_filters = f"{field}:gte:{start},{field}:lte:{end}"
        if upcoming:
            date_filters += f",announcemt_date:lte:{start}"
        rows = list(self._pages(path, {"filter": date_filters, "sort": f"{field},cusip"},
                                max_pages=max_pages))
        fetched = utc_now()
        return parse_auctions(rows, fetched, source=f"Fiscal Data {path.rsplit('/', 1)[-1]}"), fetched

    def _read_archive(self):
        try:
            payload = json.loads(self.archive.read_text(encoding="utf-8"))
            items = []
            for item in payload["rows"]:
                data = {**item, "fetched_at": datetime.fromisoformat(item["fetched_at"])}
                data.update({key: _optional_date(item[key]) for key in _DATE_FIELDS})
                items.append(Auction(**data))
            return date.fromisoformat(payload["start"]), date.fromisoformat(payload["end"]), tuple(items)
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _archive_auctions(self, start, end, as_of, max_pages):
        with _AUCTION_LOCK:
            archive = self._read_archive()
            refresh = as_of - timedelta(days=21)
            query_start = start
            if archive and archive[0] <= start and archive[1] >= refresh:
                query_start = max(start, refresh)
            elif archive and archive[0] < start:
                query_start = archive[0]
            query_end = max(end, archive[0]) if archive else end
            try:
                rows, fetched = self._fiscal_auctions(AUCTION_V2_PATH, query_start, query_end, max_pages=max_pages)
            except Exception as exc:
                if archive and archive[0] <= start:
                    return archive[2], utc_now(), True, f"Fiscal Data 缓存回退: {exc}"
                raise
            merged = merge_auctions(rows, archive[2] if archive else ())
            dates = (min(start, archive[0]) if archive else start, max(end, archive[1]) if archive else end)
            try:
                with atomic_text(self.archive) as file:
                    json.dump({"start": dates[0], "end": dates[1], "rows": [asdict(row) for row in merged]},
                              file, default=lambda value: value.isoformat(), ensure_ascii=False)
            except OSError as exc:
                return merged, fetched, False, f"Fiscal Data 缓存写入失败: {exc}"
            return merged, fetched, False, None

    def fetch_auctions(self, *, as_of: date | None = None, legacy: bool = False,
                       lookback_days: int = 98, max_pages: int = 8):
        checked = utc_now()
        as_of = as_of or checked.date()
        start, end = as_of - timedelta(days=lookback_days), as_of + timedelta(days=120)
        path = AUCTION_PATH if legacy else AUCTION_V2_PATH
        key = "treasury:auctions_query" if legacy else "treasury:auctions"
        try:
            if lookback_days < 0 or max_pages < 1:
                raise ValueError("拍卖历史窗口与分页上限无效")
            if not legacy and lookback_days > 98:
                rows, fetched, cached, warning = self._archive_auctions(start, end, as_of, max_pages)
            else:
                rows, fetched = self._fiscal_auctions(path, start, end, max_pages=max_pages)
                cached, warning = False, None
            rows = tuple(row for row in rows if row.coupon and row.announced_date is not None
                         and row.announced_date <= as_of and start <= row.auction_date <= end)
            return self._auction_result(key, rows, fetched, as_of, warning, cached=cached)
        except Exception as exc:
            return self._auction_result(key, None, checked, as_of, f"{type(exc).__name__}: {exc}")

    def fetch_upcoming(self, *, as_of: date | None = None, days: int = 120):
        checked = utc_now()
        as_of = as_of or checked.date()
        cutoff = as_of + timedelta(days=days)
        errors = []
        for path in (UPCOMING_V2_PATH, UPCOMING_PATH):
            try:
                rows, fetched = self._fiscal_auctions(path, as_of, cutoff, upcoming=True)
                rows = tuple(row for row in rows if row.announced_date is not None
                             and row.announced_date <= as_of <= row.auction_date <= cutoff)
                return self._auction_result("treasury:upcoming", rows, fetched, as_of,
                                            "；".join(errors) or None, allow_empty=True)
            except Exception as exc:
                errors.append(f"{path}: {type(exc).__name__}: {exc}")
        return self._auction_result("treasury:upcoming", None, checked, as_of, "；".join(errors))

    def fetch_treasury_direct(self, *, as_of: date | None = None):
        checked = utc_now()
        as_of = as_of or checked.date()
        try:
            rows = self.client.get(TREASURY_DIRECT, params={"format": "json"}).json()
            if not isinstance(rows, list):
                raise ValueError("TreasuryDirect 结果必须是数组")
            fetched = utc_now()
            auctions = parse_auctions(rows, fetched, source="TreasuryDirect")
            auctions = tuple(row for row in auctions if row.auction_date <= as_of)
            return self._auction_result("treasury:treasurydirect", auctions, fetched, as_of)
        except Exception as exc:
            return self._auction_result("treasury:treasurydirect", None, checked, as_of,
                                        f"{type(exc).__name__}: {exc}")

    def fetch_coupon_auctions(self, *, as_of: date | None = None,
                              lookback_days: int = 98, max_pages: int = 8):
        checked = utc_now()
        as_of = as_of or checked.date()
        fiscal = self.fetch_auctions(as_of=as_of, lookback_days=lookback_days, max_pages=max_pages)
        if fiscal.status in {SourceStatus.STALE, SourceStatus.UNAVAILABLE}:
            legacy = self.fetch_auctions(as_of=as_of, legacy=True,
                                         lookback_days=lookback_days, max_pages=max_pages)
            if legacy.data and (not fiscal.data or legacy.health.observation_date > fiscal.health.observation_date):
                fiscal = legacy
        direct = self.fetch_treasury_direct(as_of=as_of)
        start = as_of - timedelta(days=lookback_days)
        coupons = tuple(row for row in direct.data or () if row.coupon and row.auction_date >= start)
        rows = merge_auctions(fiscal.data or (), coupons)
        issues = [f"{entry.health.source}: {entry.health.error or entry.status.label_zh}"
                  for entry in (fiscal, direct) if entry.status != SourceStatus.LIVE or entry.health.error]
        return self._auction_result("treasury:coupons", rows, checked, as_of, "；".join(issues) or None)
