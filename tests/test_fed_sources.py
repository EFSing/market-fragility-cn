from datetime import date, timedelta
from io import BytesIO
from zipfile import ZipFile

import requests

from mfc.models import SourceStatus
from mfc.sources.fed_official import (
    BUNDLED_FOMC,
    FedOfficialSource,
    parse_fomc_calendar,
    parse_h41,
    parse_iorb_csv,
    parse_iorb_xml,
)
from mfc.sources.nyfed import NYFedSource


def h41(date_label):
    return f"""
        <table><tr><th>Other table</th></tr><tr><td>Total assets</td><td>99</td></tr></table>
        <table><tr><th>Averages of daily figures</th><th>Wednesday{date_label}</th></tr>
          <tr><th>Week ended<br>{date_label}</th></tr>
          <tr><th>U.S. Treasury, General Account<sup>2</sup></th><td>962,700</td><td>944,665</td></tr>
          <tr><th>Reserve balances with Federal Reserve Banks</th><td>2,905,422</td><td>2,911,233</td></tr>
        </table>
        <table><tr><th>Eliminations from consolidation</th><th>Wednesday{date_label}</th></tr>
          <tr><td>Total assets</td><td>(0)</td><td>6,737,773</td><td>+ 5,729</td></tr>
        </table>
    """


def test_fed_h41_uses_averages_and_same_date_total_and_persists(registry, mock_http, stamp):
    first, second = h41("Nov 25, 2026"), h41("Dec 2, 2026")
    day, values = parse_h41(second)
    assert day == date(2026, 12, 2)
    assert values == {"WALCL": 6737773, "WTREGEN": 962700, "WRESBAL": 2905422}
    source = FedOfficialSource(mock_http((first, second, second, OSError("offline"))), registry)
    source.fetch_h41(as_of=date(2026, 11, 27))
    updated = source.fetch_h41(as_of=stamp.date())
    assert updated["WRESBAL"].status == SourceStatus.LIVE
    assert updated["WTREGEN"].data.latest.value == 962.7
    source.fetch_h41(as_of=stamp.date())
    fallback = source.fetch_h41(as_of=stamp.date())
    assert fallback["WALCL"].status == SourceStatus.CACHED
    assert len(fallback["WALCL"].data.points) == 2
    csv = (registry.store.data_dir / "fred-cache" / "H41_WEEKLY.csv").read_text()
    assert csv.splitlines()[0] == "observation_date,WALCL,WRESBAL,WTREGEN,fetched_at"
    assert [row.split(",")[0] for row in csv.splitlines()[1:]] == ["2026-11-25", "2026-12-02"]


def test_iorb_prefers_prates_xml_and_parses_official_csv(registry, mock_http, stamp):
    xml = b"""<Name xmlns:k="urn:foo" xmlns:f="urn:bar">
      <k:Series SERIES_NAME="RESBME_N.D" UNIT="Percent"><f:Obs TIME_PERIOD="2026-12-07" OBS_VALUE="7" /></k:Series>
      <k:Series SERIES_NAME="RESBM_N.D" UNIT="Percent" UNIT_MULT="1">
        <f:Obs TIME_PERIOD="2026-12-06" OBS_VALUE="" />
        <f:Obs TIME_PERIOD="2026-12-07" OBS_VALUE="3.9" />
      </k:Series></Name>"""
    csv = '"Series Description","IOER","IORB"\n"Time Period","RESBME_N.D","RESBM_N.D"\n2026-12-07,,3.9'
    archive = BytesIO()
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("PRATES_data.xml", xml)
    assert parse_iorb_xml(archive.getvalue()) == parse_iorb_csv(csv) == {stamp.date(): 3.9}
    source = FedOfficialSource(mock_http((archive.getvalue(), OSError("unavailable"), csv)), registry)
    assert source.fetch_iorb(as_of=stamp.date()).data.latest.value == 3.9
    fallback = source.fetch_iorb(as_of=stamp.date())
    assert fallback.status == SourceStatus.LIVE
    assert "PRATES XML 不可用" in fallback.health.error


def test_fomc_parses_decision_days_and_bundled_horizon(registry, mock_http, stamp):
    def section_meeting(month, days):
        detail = "Monetary Policy Strategy Meeting" if month == "October" else ""
        return f"""
        <div class="fomc-meeting__month x"><strong>{month}</strong></div>
        <div class="fomc-meeting__date x">{days}</div>
        <div>{detail}</div>
        """
    entries = "".join(section_meeting(month, label) for month, label in (
        ("Jan/Feb", "31-1"), ("March", "16-17*"), ("April", "27-28"), ("June", "8-9"),
        ("July", "27-28"), ("September", "14-15"), ("October", "26-27"), ("November", "16-17"),
    ))
    html = f"""
      <h4>2027 FOMC Meetings</h4>{entries}
      <p>Note: A two-day meeting is scheduled for January 25-26, 2028.</p>
      <div id="lastUpdate">Last Update: November 18, 2026</div>
    """
    calendar = parse_fomc_calendar(html, stamp)
    assert calendar.meetings[0].decision_date == date(2027, 2, 1)
    assert next(item for item in calendar.meetings if item.end_date.month == 3).economic_projections
    assert next(item for item in calendar.meetings if item.end_date.month == 10).decision_date is None
    assert all(item.end_date.month != 10 for item in calendar.upcoming(date(2027, 10, 1)))
    assert all(item.end_date.month != 10 for item in BUNDLED_FOMC.upcoming(date(2027, 10, 1)))
    assert calendar.coverage_through == date(2028, 1, 26)
    assert BUNDLED_FOMC.coverage_through >= stamp.date() + timedelta(days=120)
    assert BUNDLED_FOMC.coverage_through >= date(2027, 12, 31)
    assert len(BUNDLED_FOMC.upcoming(stamp.date())) >= 3
    source = FedOfficialSource(mock_http((html, OSError("no calendar"), OSError("no calendar"))), registry)
    assert source.fetch_fomc(as_of=stamp.date()).status == SourceStatus.LIVE
    fallback = source.fetch_fomc(as_of=stamp.date())
    assert fallback.status == SourceStatus.CACHED and fallback.data == BUNDLED_FOMC
    assert source.fetch_fomc(as_of=date(2027, 12, 1)).status == SourceStatus.STALE


def test_nyfed_four_endpoints_preserve_dates_and_units(registry, mock_http, stamp):
    sofr = {"refRates": [{"effectiveDate": "2026-12-03", "percentRate": 3.93,
                          "percentPercentile99": 4.02, "volumeInBillions": 3298}]}
    bgcr = {"refRates": [{"effectiveDate": "2026-12-04", "percentRate": 3.9,
                          "volumeInBillions": 1306}]}
    day = "2026-12-04"
    repo = [
        {"operationDate": day, "operationId": "am", "totalAmtAccepted": 1_000_000_000},
        {"operationDate": day, "operationId": "pm", "totalAmtAccepted": 2_000_000_000},
        {"operationDate": day, "operationId": "pm", "totalAmtAccepted": 2_000_000_000},
        {"operationDate": day, "operationId": "draft", "auctionStatus": "Announcement", "totalAmtAccepted": 9},
    ]
    rrp = [
        {"operationDate": day, "operationId": "one", "term": "Overnight", "totalAmtAccepted": 500_000_000},
        {"operationDate": day, "operationId": "two", "term": "Term", "totalAmtAccepted": 9_000_000_000},
    ]
    source = NYFedSource(mock_http((sofr, bgcr, {"repo": {"operations": repo}},
                                    {"repo": {"operations": rrp}})), registry)
    rates = source.fetch_sofr(as_of=stamp.date())
    assert rates["SOFR"].data.latest.value == 3.93
    assert rates["SOFR99"].data.latest.value == 4.02
    assert rates["SOFR1"].status == SourceStatus.UNAVAILABLE
    broad = source.fetch_bgcr(as_of=stamp.date())
    assert broad["BGCR"].data.observation_date == date.fromisoformat(day)
    assert broad["BGCRVOL"].data.latest.value == 1306
    assert source.fetch_repo(as_of=stamp.date()).data.latest.value == 3
    assert source.fetch_on_rrp(as_of=stamp.date()).data.latest.value == 0.5


def test_bgcr_recovers_from_official_last_endpoint_limit(registry, mock_http, stamp):
    response = requests.Response()
    response.status_code = 400
    error = requests.HTTPError("maximum exceeded", response=response)
    bgcr = {"refRates": [{"effectiveDate": "2026-12-04", "percentRate": 3.9,
                          "volumeInBillions": 1306}]}
    client = mock_http((error, bgcr))
    records = NYFedSource(client, registry).fetch_bgcr(as_of=stamp.date())
    assert records["BGCR"].status == SourceStatus.LIVE
    assert records["BGCRVOL"].data.latest.value == 1306
    assert client.calls[0][0].endswith("/last/1000.json")
    assert client.calls[1][0].endswith("/bgcr/search.json")
    assert client.calls[1][1]["params"]["endDate"] == "2026-12-07"


def test_bgcr_archives_both_fields_and_survives_disconnect(registry, mock_http, stamp):
    def feed(day, rate):
        return {"refRates": [{"effectiveDate": day, "percentRate": rate, "volumeInBillions": rate * 100}]}
    client = mock_http((feed("2026-12-03", 4.0), feed("2026-12-04", 3.9), OSError("offline")))
    source = NYFedSource(client, registry)
    source.fetch_bgcr(as_of=stamp.date())
    source.fetch_bgcr(as_of=stamp.date())
    cached = source.fetch_bgcr(as_of=stamp.date())
    assert all(item.status == SourceStatus.CACHED for item in cached.values())
    assert [point.value for point in cached["BGCR"].data.points] == [4, 3.9]
    assert cached["BGCRVOL"].data.latest.value == 390
    assert len(list((registry.store.data_dir / "fred-cache").glob("NYFED_BGCR*.csv"))) == 2
