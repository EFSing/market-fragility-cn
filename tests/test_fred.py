import csv
from datetime import date

import pytest

from mfc.models import SourceStatus
from mfc.sources.fred import FredSource, parse_fred_csv
from mfc.sources.fred_catalog import CATALOG, FRED_IDS


def test_catalog_covers_every_listed_identifier():
    assert len(CATALOG) == 57
    assert len(FRED_IDS) == 55
    assert {id for id in CATALOG if id not in FRED_IDS} == {"BGCR", "BGCRVOL"}
    assert {spec.block for spec in CATALOG.values()} == {"funding", "backstop", "fedbs", "credit", "rates", "vol"}
    assert all(spec.name_zh and spec.name_en and spec.max_age_days > 0 for spec in CATALOG.values())
    assert CATALOG["WALCL"].multiplier == 0.001
    assert {id: CATALOG[id].max_age_days for id in (
        "SOFR", "IORB", "DCPF3M", "DTB3", "DTWEXBGS", "THREEFYTP10", "WALCL", "NFCI", "TASACBW027SBOG"
    )} == {"SOFR": 5, "IORB": 10, "DCPF3M": 7, "DTB3": 7, "DTWEXBGS": 8,
           "THREEFYTP10": 14, "WALCL": 12, "NFCI": 14, "TASACBW027SBOG": 14}


def test_parse_missing_duplicate_and_bom():
    text = "\ufeffDATE,SOFR\n2026-12-04,.\n2026-12-03,3.91\n2026-12-03,3.93\n"
    assert parse_fred_csv(text, "SOFR") == {date(2026, 12, 3): 3.93}
    with pytest.raises(ValueError, match="缺少"):
        parse_fred_csv("date,wrong\n2026-12-01,2\n", "SOFR")


def test_cache_appends_revises_and_falls_back(registry, mock_http, monkeypatch, stamp):
    client = mock_http((
        "observation_date,SOFR\n2026-12-01,3.5\n2026-12-02,3.6\n2026-12-04,3.8\n",
        "observation_date,SOFR\n2026-12-02,3.7\n2026-12-03,3.75\n",
        OSError("offline"),
    ))
    source = FredSource(client, registry)
    first = source.fetch("SOFR", as_of=stamp.date())
    assert first.status == SourceStatus.LIVE
    assert client.calls[0][0].endswith("?id=SOFR")
    assert client.calls[0][1] == {}
    updated = source.fetch("SOFR", as_of=stamp.date())
    assert updated.status == SourceStatus.CACHED
    assert [p.value for p in updated.data.points] == [3.5, 3.7, 3.75, 3.8]
    assert updated.data.latest.fetched_at == first.data.latest.fetched_at
    cache = registry.store.data_dir / "fred-cache" / "SOFR.csv"
    with cache.open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["observation_date"] for row in rows] == [f"2026-12-0{i}" for i in (1, 2, 3, 4)]
    assert source.fetch("SOFR", as_of=stamp.date()).status == SourceStatus.CACHED
    monkeypatch.setenv("MFCN_FORCE_FRED_CACHE", "1")
    assert source.fetch("SOFR", as_of=stamp.date()).data == updated.data
    assert source.fetch("SOFR", as_of=date(2027, 1, 4)).status == SourceStatus.STALE
    assert source.fetch("IORB", as_of=stamp.date()).status == SourceStatus.UNAVAILABLE
    assert len(client.calls) == 3


def test_concurrent_series_isolation(registry, stamp):
    class Client:
        def get(self, url, **kwargs):
            if url.endswith("WALCL"):
                return type("Response", (), {"text": "DATE,WALCL\n2026-12-02,6789000"})
            raise TimeoutError("fixture")

    data = FredSource(Client(), registry).fetch_many(("SOFR", "WALCL", "SOFR", "BGCR"), as_of=stamp.date())
    assert tuple(data) == ("SOFR", "WALCL", "BGCR")
    assert data["WALCL"].data.latest.value == 6789
    assert data["SOFR"].status == data["BGCR"].status == SourceStatus.UNAVAILABLE
