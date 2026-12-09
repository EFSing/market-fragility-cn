from datetime import date, timedelta

import pytest
import requests

from mfc.models import SourceStatus
from mfc.sources.squeezemetrics import DIX_HISTORY_LIMIT, DIX_SOURCE_ID, DIX_URL, SqueezeMetricsSource, parse_dix_csv

CSV = "date,price,dix,gex\n2026-12-04,4960,0.4419845,2669326855.58\n"


def test_csv_filters_invalid_rows_sorts_and_converts_units(stamp):
    rows = parse_dix_csv("\ufeffdate,price,dix,gex\n2026-12-04,4960,0.49,4\n"
                         "\n,,,\n2026-11-31,4970,0.44,3\n2026-12-01,nan,0.44,3\n"
                         "2026-12-01,4999,inf,3\n2026-12-01,4999,1e308,3\n2026-12-01,4999,0.44,-inf\n"
                         "2026-12-03,4900,0.401,-1200000000\n2026-12-06,4999,0.44\n"
                         "2026-12-04,4960,0.4419845,2669326855.58\n", stamp)
    assert [row.observation_date for row in rows] == [date(2026, 12, 3), date(2026, 12, 4)]
    assert rows[-1].fetched_at == stamp and rows[-1].spx == 4960
    assert rows[-1].dix_pct == pytest.approx(44.19845)
    assert rows[-1].gex_bn == pytest.approx(2.66932685558)
    assert rows[0].gex_bn == -1.2


def test_csv_history_limit_applies_after_filtering_future_dates(stamp):
    start = date(2020, 1, 1)
    csv = "date,price,dix,gex\n" + "".join(f"{start + timedelta(days=i)},5000,0.43,10\n" for i in range(1201))
    cutoff = start + timedelta(days=1190)
    rows = parse_dix_csv(csv, stamp, as_of=cutoff)
    assert len(rows) == DIX_HISTORY_LIMIT and rows[-1].observation_date == cutoff
    assert rows[0].observation_date == cutoff - timedelta(days=1099)


def test_save_state_and_cache_fallback_preserve_the_observation_and_timestamp(registry, mock_http):
    http = mock_http([CSV, CSV, requests.Timeout("offline"), "unexpected response"])
    source = SqueezeMetricsSource(http, registry)
    day = date(2026, 12, 7)
    first = source.fetch(as_of=day, save_state=False)
    assert first.status == SourceStatus.LIVE
    assert not registry.store.path("dix-history").exists()
    fresh = source.fetch(as_of=day)
    saved = registry.store.path("dix-history").read_bytes()
    assert http.calls[0][0] == DIX_URL and http.calls[0][1]["timeout"] == 20
    assert "market-fragility-cn" in http.calls[0][1]["headers"]["User-Agent"]
    for _ in range(2):
        cached = source.fetch(as_of=day)
        assert cached.status == SourceStatus.CACHED and cached.data == fresh.data
        assert cached.health.fetched_at == fresh.health.fetched_at
        assert registry.snapshot()[DIX_SOURCE_ID] == cached.health
        assert registry.store.path("dix-history").read_bytes() == saved


def test_max_age_and_unavailable_when_cache_cannot_be_read(registry, mock_http):
    source = SqueezeMetricsSource(mock_http([CSV, CSV, requests.ConnectionError(), requests.Timeout()]), registry)
    assert source.fetch(as_of=date(2026, 12, 12)).status == SourceStatus.LIVE
    assert source.fetch(as_of=date(2026, 12, 13)).status == SourceStatus.STALE
    stale = source.fetch(as_of=date(2026, 12, 13))
    assert stale.status == SourceStatus.STALE and stale.data and stale.health.delay_days == 9
    registry.store.path("dix-history").write_text("[{}]", encoding="utf-8")
    unavailable = source.fetch(as_of=date(2026, 12, 13))
    assert unavailable.status == SourceStatus.UNAVAILABLE and unavailable.data is None
