from datetime import date, timedelta

import pytest

from mfc.models import SourceStatus
from mfc.sources.treasury import (
    AUCTION_PATH,
    AUCTION_V2_PATH,
    UPCOMING_V2_PATH,
    TreasurySource,
    coupon_settlements,
    coupon_supply_13w,
    merge_auctions,
    parse_auctions,
    term_years,
)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch, stamp):
    monkeypatch.setattr("mfc.sources.treasury.utc_now", lambda: stamp + timedelta(seconds=1))


def legacy(cusip, *, kind="Note", amount="20000000000", day="2026-12-03"):
    return {"cusip": cusip, "security_type": kind, "security_term": "5-Year", "auction_date": day,
            "issue_date": "2026-12-04", "announcemt_date": "2026-12-01", "offering_amt": amount}


def direct(cusip, amount):
    return {"cusip": cusip, "securityType": "Bond", "securityTerm": "30-Year",
            "competitiveAuctionCloseDate": "2026-12-03T00:00:00", "issueDate": "2026-12-04T00:00:00",
            "announcementDate": "2026-12-01T00:00:00", "offeringAmount": amount,
            "totalParAwarded": "16000000000"}


def test_dts_uses_closing_balance_and_paginates(registry, mock_http, stamp):
    rows = [
        {"account_type": "Treasury General Account (TGA) Opening Balance", "record_date": "2026-12-04",
         "open_today_bal": "943000"},
        {"account_type": "Treasury General Account (TGA) Closing Balance", "record_date": "2026-12-04",
         "close_today_bal": "null", "open_today_bal": "888126"},
    ]
    older = {"account_type": "TGA Closing Balance", "record_date": "2026-12-03", "close_today_bal": "777888",
             "open_today_bal": "555000"}
    client = mock_http(({"data": rows, "links": {"next": "?page=2"}}, {"data": [older]}))
    fetched = TreasurySource(client, registry).fetch_dts(as_of=stamp.date())
    assert fetched.status == SourceStatus.LIVE
    assert [point.value for point in fetched.data.points] == [777.888, 888.126]
    assert [kwargs["params"]["page[number]"] for _, kwargs in client.calls] == [1, 2]


def test_auction_api_legacy_v2_and_treasury_direct_dedupe_and_filter(registry, mock_http, stamp):
    rows = [legacy("A"), legacy("A"), legacy("C", amount="null"), legacy("BILL", kind="Bill")]
    v2 = dict(legacy("A"))
    v2["comp_auction_close_date"] = v2.pop("auction_date")
    client = mock_http((
        {"data": rows}, {"data": [v2]}, [direct("A", "19000000000"), direct("D", "14000000000")],
    ))
    source = TreasurySource(client, registry)
    fiscal = source.fetch_auctions(as_of=stamp.date(), legacy=True)
    newer = source.fetch_auctions(as_of=stamp.date())
    backup = source.fetch_treasury_direct(as_of=stamp.date())
    assert fiscal.status == newer.status == backup.status == SourceStatus.LIVE
    assert [row.cusip for row in fiscal.data] == ["A", "C"]
    assert client.calls[0][0].endswith(AUCTION_PATH)
    assert client.calls[1][0].endswith(AUCTION_V2_PATH)
    items = merge_auctions(fiscal.data, newer.data, backup.data)
    assert [row.cusip for row in items] == ["A", "C", "D"]
    assert items[0].offering_usd == 20_000_000_000
    assert items[0].accepted_usd == 16_000_000_000
    settlement_day = date(2026, 12, 4)
    assert coupon_settlements(items, settlement_day, settlement_day) == {settlement_day: 34_000_000_000}
    assert not coupon_settlements(items, settlement_day, settlement_day, minimum_usd=35_000_000_000)
    assert coupon_supply_13w(items, stamp.date()) == {settlement_day: 34_000_000_000}


def test_upcoming_includes_only_announced_and_in_window(registry, mock_http, stamp):
    rows = [
        {**legacy("A", day="2026-12-10"), "issue_date": "2026-12-15"},
        {**legacy("P", day="2026-12-14"), "announcemt_date": "2026-12-09"},
        {**legacy("X", day="2027-06-01"), "issue_date": "2027-06-04"},
    ]
    client = mock_http(({"data": rows}, {"data": []}))
    source = TreasurySource(client, registry)
    upcoming = source.fetch_upcoming(as_of=stamp.date())
    assert upcoming.status == SourceStatus.LIVE and [row.cusip for row in upcoming.data] == ["A"]
    assert upcoming.health.observation_date == date(2026, 12, 1)
    assert client.calls[0][0].endswith(UPCOMING_V2_PATH)
    assert "comp_auction_close_date:lte:2027-04-06" in client.calls[0][1]["params"]["filter"]
    empty = source.fetch_upcoming(as_of=stamp.date())
    assert empty.status == SourceStatus.LIVE and empty.data == ()


def test_treasurydirect_keeps_distinct_reopening_dates(stamp):
    row = direct("A", "10000000000")
    earlier = dict(row, competitiveAuctionCloseDate="2026-12-02T00:00:00")
    records = parse_auctions([row, earlier, row], stamp, source="TreasuryDirect")
    assert [item.auction_date.day for item in records] == [2, 3]


def test_duration_coupon_uses_original_tenor_and_excludes_floating_rates(stamp):
    records = parse_auctions([
        {**legacy("FRN"), "security_term": "2-Year", "floating_rate": "Yes"},
        {**legacy("REOPEN"), "security_term": "1-Year", "original_security_term": "2-Year"},
        {**legacy("TIPS", kind="TIPS"), "security_term": "1-Year 10-Month"},
        {**legacy("SHORT"), "security_term": "1-Year"},
    ], stamp, source="fixture")
    assert term_years("1-Year 10-Month") == pytest.approx(1 + 10 / 12)
    assert term_years("2-Year") == 2
    assert {row.cusip for row in records if row.is_duration_coupon} == {"REOPEN", "TIPS"}
    assert next(row for row in records if row.cusip == "FRN").coupon


def test_fiscal_auctions_requests_years_of_history(registry, mock_http, stamp):
    client = mock_http(({"data": [legacy("A")]}, {"data": [legacy("B")]}, OSError("offline")))
    source = TreasurySource(client, registry)
    result = source.fetch_auctions(as_of=stamp.date(), lookback_days=730, max_pages=4)
    assert result.status == SourceStatus.LIVE
    assert "comp_auction_close_date:gte:2024-12-07" in client.calls[0][1]["params"]["filter"]
    assert len(source.fetch_auctions(as_of=stamp.date(), lookback_days=730).data) == 2
    assert "comp_auction_close_date:gte:2026-11-16" in client.calls[1][1]["params"]["filter"]
    cached = source.fetch_auctions(as_of=stamp.date(), lookback_days=730)
    assert cached.status == SourceStatus.CACHED and len(cached.data) == 2
