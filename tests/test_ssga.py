from datetime import date
from io import BytesIO

import pytest
from openpyxl import Workbook

from mfc.models import SourceStatus
from mfc.sources.ssga import SsgaSource, parse_spy_holdings


def holding_workbook(day, *, formatted=False, revision=0):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "holdings"
    sheet.append(["Fund Name:", "State Street SPDR S&P 500 ETF Trust"])
    sheet.append(["Ticker Symbol:", "SPY"])
    sheet.append(["Holdings:", f"As of {day}"])
    sheet.append([])
    sheet.append(["Name", "Ticker", "Identifier", "SEDOL", "Weight", "Sector"])
    weights = [14 + revision, 13, 12, 11, 10, 9 - revision, 8, 7, 6, 5, 4, 1]
    for i, weight in reversed(list(enumerate(weights))):
        sheet.append([f"Company {i}", f"T{i}", f"Identifier{i}", "", weight / 100 if formatted else weight])
        if formatted:
            sheet.cell(sheet.max_row, 5).number_format = "0.000%"
    sheet.append(["Residual cash", "-", "", "", 50])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


@pytest.mark.parametrize("formatted", [False, True])
def test_spy_weights_use_workbook_units_and_order(stamp, formatted):
    row = parse_spy_holdings(holding_workbook("04-Dec-2026", formatted=formatted), stamp)
    assert row.observation_date == date(2026, 12, 4)
    assert row.top5_percent == pytest.approx(60)
    assert row.top10_percent == pytest.approx(95)
    assert row.holdings_count == 12


def test_spy_cache_replaces_same_date_appends_and_falls_back(registry, mock_http, stamp):
    feeds = (
        holding_workbook("03-Dec-2026"), holding_workbook("04-Dec-2026"),
        holding_workbook("04-Dec-2026", revision=1), OSError("offline"),
    )
    source = SsgaSource(mock_http(feeds), registry)
    assert source.fetch(as_of=stamp.date()).data.sample_count == 1
    assert source.fetch(as_of=stamp.date()).data.sample_count == 2
    revised = source.fetch(as_of=stamp.date())
    assert revised.data.sample_count == 2
    assert revised.data.observations[-1].top5_percent == 61
    assert revised.data.insufficient_60_days
    fallback = source.fetch(as_of=stamp.date())
    assert fallback.status == SourceStatus.CACHED
    assert fallback.data == revised.data
    persisted = registry.store.read("spy-concentration-history")
    assert persisted["sample_count"] == 2
    assert persisted["insufficient_60_days"]
    assert [row["observation_date"] for row in persisted["observations"]] == ["2026-12-03", "2026-12-04"]


def test_spy_invalid_history_degrades_safely(registry, mock_http, stamp):
    registry.store.write("spy-concentration-history", {"observations": None})
    response = SsgaSource(mock_http((b"not excel",)), registry).fetch(as_of=stamp.date())
    assert response.status == SourceStatus.UNAVAILABLE
