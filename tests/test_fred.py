import csv
import json
from datetime import date, timedelta
from threading import Lock
from time import sleep
from unittest.mock import MagicMock

import pytest
import requests

from mfc.http_client import HttpClient, redact_secrets
from mfc.models import SourceStatus
from mfc.pipeline import build_fixture_inputs, run_build
from mfc.render import render_dashboard_html
from mfc.sources._series_cache import merge_cache
from mfc.sources.fred import (
    FRED_API_OBSERVATIONS,
    FRED_CSV,
    FredSource,
    parse_fred_csv,
    parse_fred_json,
)
from mfc.sources.fred_catalog import CATALOG, FRED_IDS


def test_catalog_covers_every_listed_identifier():
    assert len(CATALOG) == 60
    assert len(FRED_IDS) == 58
    assert {id for id in CATALOG if id not in FRED_IDS} == {"BGCR", "BGCRVOL"}
    assert {spec.block for spec in CATALOG.values()} == {"funding", "backstop", "fedbs", "credit", "rates", "vol"}
    assert all(spec.name_zh and spec.name_en and spec.max_age_days > 0 for spec in CATALOG.values())
    assert CATALOG["WALCL"].multiplier == 0.001
    assert {id: CATALOG[id].max_age_days for id in (
        "SOFR", "EFFR", "RRPONTSYD", "T10Y2Y", "T10Y3M", "T10YIE",
        "IORB", "DFF", "DCPF3M", "DTB3", "DGS2", "DGS5", "DGS10", "DGS30", "DFII10",
        "DTWEXBGS", "THREEFYTP10", "WALCL", "NFCI", "TASACBW027SBOG",
    )} == {
        "SOFR": 5, "EFFR": 5, "RRPONTSYD": 5, "T10Y2Y": 5, "T10Y3M": 5, "T10YIE": 5,
        "IORB": 10, "DFF": 8, "DCPF3M": 8, "DTB3": 8,
        "DGS2": 8, "DGS5": 8, "DGS10": 8, "DGS30": 8, "DFII10": 8,
        "DTWEXBGS": 14, "THREEFYTP10": 14, "WALCL": 12, "NFCI": 14, "TASACBW027SBOG": 21,
    }
    assert CATALOG["IOER"].discontinued_after == date(2021, 7, 28)


def test_dtwexbgs_freshness_threshold_is_14_days(registry, mock_http):
    payload = "observation_date,DTWEXBGS\n2026-12-11,125.1602\n"
    source = FredSource(mock_http((payload, payload, payload)), registry)
    lag_10 = source.fetch("DTWEXBGS", as_of=date(2026, 12, 21))
    assert lag_10.status == SourceStatus.LIVE
    assert lag_10.health.delay_days == 10

    lag_14 = source.fetch("DTWEXBGS", as_of=date(2026, 12, 25))
    assert lag_14.status == SourceStatus.LIVE
    assert lag_14.health.delay_days == 14

    lag_15 = source.fetch("DTWEXBGS", as_of=date(2026, 12, 26))
    assert lag_15.status == SourceStatus.STALE
    assert lag_15.health.delay_days == 15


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


@pytest.mark.parametrize("series_id", ("DFF", "DCPF3M", "DTB3", "DGS2", "DGS5", "DGS10", "DGS30", "DFII10"))
@pytest.mark.parametrize(("age", "expected"), [(6, SourceStatus.LIVE), (8, SourceStatus.LIVE), (9, SourceStatus.STALE)])
def test_h15_holiday_freshness_window(registry, mock_http, series_id, age, expected):
    observation_date = date(2026, 12, 22)
    payload = f"observation_date,{series_id}\n{observation_date.isoformat()},4.25\n"
    fetched = FredSource(mock_http([payload]), registry).fetch(series_id, as_of=observation_date + timedelta(days=age))
    assert CATALOG[series_id].max_age_days == 8
    assert fetched.status == expected
    assert fetched.health.delay_days == age


@pytest.mark.parametrize(("age", "expected"), [(16, SourceStatus.LIVE), (19, SourceStatus.LIVE), (21, SourceStatus.LIVE), (22, SourceStatus.STALE)])
def test_h8_freshness_window(registry, mock_http, age, expected):
    client = mock_http(["observation_date,TASACBW027SBOG\n2026-12-09,4123\n"])
    observation_date = date(2026, 12, 9)
    fetched = FredSource(client, registry).fetch("TASACBW027SBOG", as_of=observation_date + timedelta(days=age))
    assert CATALOG["TASACBW027SBOG"].max_age_days == 21
    assert fetched.status == expected
    assert fetched.health.delay_days == age


IOER_END = date(2021, 7, 28)
IOER_CSV = "observation_date,IOER\n2021-07-28,0.15\n"


def test_ioer_complete_archive_skips_http_and_respects_forced_cache(registry, mock_http, monkeypatch, stamp):
    path = registry.store.data_dir / "fred-cache" / "IOER.csv"
    merge_cache(path, {"IOER": {IOER_END: 0.15}}, stamp)
    client = mock_http([])
    source = FredSource(client, registry)

    live = source.fetch("IOER", as_of=stamp.date())
    assert live.status == SourceStatus.LIVE
    assert live.health.delay_days is None and live.health.error is None
    assert live.health.fetched_at == stamp

    monkeypatch.setenv("MFCN_FORCE_FRED_CACHE", "1")
    cached = source.fetch("IOER", as_of=stamp.date())
    assert cached.status == SourceStatus.CACHED
    assert cached.health.delay_days is None
    assert cached.data == live.data
    assert client.calls == []


@pytest.mark.parametrize("existing_cache", ["missing", "incomplete", "malformed"])
def test_ioer_fetch_completes_archive(registry, mock_http, stamp, existing_cache):
    path = registry.store.data_dir / "fred-cache" / "IOER.csv"
    if existing_cache == "incomplete":
        merge_cache(path, {"IOER": {date(2021, 6, 1): 0.10}}, stamp)
    elif existing_cache == "malformed":
        path.parent.mkdir()
        path.write_text("observation_date,IOER\ninvalid,0.15\n", encoding="utf-8")
    client = mock_http([IOER_CSV])
    source = FredSource(client, registry)

    fetched = source.fetch("IOER", as_of=stamp.date())
    assert fetched.status == SourceStatus.LIVE
    assert fetched.health.delay_days is None and fetched.health.error is None
    assert fetched.data.observation_date == IOER_END
    assert source.fetch("IOER", as_of=stamp.date()).data == fetched.data
    assert len(client.calls) == 1


@pytest.mark.parametrize(("observation", "expected"), [
    (date(2021, 6, 1), SourceStatus.STALE),
    (date(2021, 7, 27), SourceStatus.CACHED),
])
def test_ioer_incomplete_archive_falls_back_with_actual_delay(registry, mock_http, stamp, observation, expected):
    path = registry.store.data_dir / "fred-cache" / "IOER.csv"
    merge_cache(path, {"IOER": {observation: 0.10}}, stamp)
    client = mock_http([OSError("offline")])
    fetched = FredSource(client, registry).fetch("IOER", as_of=stamp.date())
    assert len(client.calls) == 1
    assert fetched.status == expected
    assert fetched.health.delay_days == (stamp.date() - observation).days


def test_fred_json_api_full_fetch_and_missing_value_filter(registry, mock_http, monkeypatch, stamp):
    secret = "unit_test_fred_key_full_001"
    monkeypatch.setenv("FRED_API_KEY", f"  {secret}  ")
    client = mock_http([
        {
            "observations": [
                {"date": "2026-12-01", "value": "4.10"},
                {"date": "2026-12-02", "value": "."},
                {"date": "2026-12-03", "value": "NaN"},
                {"date": "2026-12-04", "value": "4.15"},
                {"date": "2026-12-04", "value": "4.18"},
            ]
        }
    ])
    fetched = FredSource(client, registry).fetch("EFFR", as_of=stamp.date())
    assert fetched.status == SourceStatus.LIVE
    assert [(p.observation_date, p.value) for p in fetched.data.points] == [
        (date(2026, 12, 1), 4.10),
        (date(2026, 12, 4), 4.18),
    ]
    url, kwargs = client.calls[0]
    assert url == FRED_API_OBSERVATIONS
    assert kwargs["params"] == {
        "series_id": "EFFR",
        "api_key": secret,
        "file_type": "json",
        "sort_order": "asc",
    }
    assert "observation_start" not in kwargs["params"]
    with pytest.raises(ValueError, match="observations"):
        parse_fred_json({"bad": 1}, "EFFR")
    with pytest.raises(ValueError, match="无有效观测"):
        parse_fred_json({"observations": [{"date": "2026-12-01", "value": "."}]}, "EFFR")


def test_fred_json_api_incremental_daily_and_low_freq_lookback(registry, mock_http, monkeypatch, stamp):
    secret = "unit_test_fred_key_inc_002"
    monkeypatch.setenv("FRED_API_KEY", secret)
    daily_path = registry.store.data_dir / "fred-cache" / "DGS10.csv"
    old_stamp = stamp - timedelta(days=1)
    merge_cache(
        daily_path,
        {"DGS10": {date(2026, 11, 20): 4.20, date(2026, 11, 23): 4.25, date(2026, 12, 4): 4.30}},
        old_stamp,
    )
    gdp_path = registry.store.data_dir / "fred-cache" / "GDP.csv"
    merge_cache(
        gdp_path,
        {"GDP": {date(2026, 1, 1): 28000.0, date(2026, 4, 1): 28300.0, date(2026, 7, 1): 28600.0}},
        old_stamp,
    )
    client = mock_http([
        {
            "observations": [
                {"date": "2026-11-23", "value": "4.27"},  # 官方修订覆盖旧值
                {"date": "2026-12-04", "value": "4.30"},
                {"date": "2026-12-07", "value": "4.35"},  # 新增观测
            ]
        },
        {
            "observations": [
                {"date": "2026-07-01", "value": "28650.0"},  # 修订覆盖
                {"date": "2026-10-01", "value": "28900.0"},  # 新增季度
            ]
        },
    ])
    source = FredSource(client, registry)
    daily = source.fetch("DGS10", as_of=stamp.date())
    assert daily.status == SourceStatus.LIVE
    assert client.calls[0][0] == FRED_API_OBSERVATIONS
    assert client.calls[0][1]["params"]["observation_start"] == (date(2026, 12, 4) - timedelta(days=35)).isoformat()
    assert [(p.observation_date, p.value) for p in daily.data.points] == [
        (date(2026, 11, 20), 4.20),
        (date(2026, 11, 23), 4.27),
        (date(2026, 12, 4), 4.30),
        (date(2026, 12, 7), 4.35),
    ]
    with daily_path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert [row["observation_date"] for row in rows] == ["2026-11-20", "2026-11-23", "2026-12-04", "2026-12-07"]
    assert [float(row["DGS10"]) for row in rows] == [4.20, 4.27, 4.30, 4.35]

    gdp = source.fetch("GDP", as_of=stamp.date())
    assert gdp.status == SourceStatus.LIVE
    assert client.calls[1][1]["params"]["observation_start"] == (date(2026, 7, 1) - timedelta(days=180)).isoformat()
    assert [(p.observation_date, p.value) for p in gdp.data.points] == [
        (date(2026, 1, 1), 28000.0),
        (date(2026, 4, 1), 28300.0),
        (date(2026, 7, 1), 28650.0),
        (date(2026, 10, 1), 28900.0),
    ]


def test_fred_blank_api_key_keeps_csv_fallback(registry, mock_http, monkeypatch, stamp):
    monkeypatch.setenv("FRED_API_KEY", "   ")
    client = mock_http(["observation_date,SOFR\n2026-12-04,4.31\n"])
    fetched = FredSource(client, registry).fetch("SOFR", as_of=stamp.date())
    assert fetched.status == SourceStatus.LIVE
    assert client.calls[0][0] == f"{FRED_CSV}?id=SOFR"
    assert client.calls[0][1] == {}


@pytest.mark.parametrize("failure_mode", [400, 403, 429, 500, "timeout"])
def test_fred_json_api_error_never_leaks_key_and_never_hits_csv(
    registry, monkeypatch, stamp, tmp_path, failure_mode,
):
    secret = "unit_test_super_secret_fred_key_xyz987"
    monkeypatch.setenv("FRED_API_KEY", secret)
    cache_path = registry.store.data_dir / "fred-cache" / "EFFR.csv"
    merge_cache(cache_path, {"EFFR": {date(2026, 12, 4): 4.33}}, stamp - timedelta(hours=6))

    leaked_url = f"{FRED_API_OBSERVATIONS}?series_id=EFFR&api_key={secret}&file_type=json&sort_order=asc"
    requested_urls = []

    def fake_get(url, **kwargs):
        requested_urls.append(url)
        if failure_mode == "timeout":
            req = requests.Request("GET", leaked_url).prepare()
            raise requests.Timeout(f"Read timed out requesting {leaked_url}", request=req)
        resp = requests.Response()
        resp.status_code = failure_mode
        resp.reason = "Upstream Error"
        resp.url = leaked_url
        resp.request = requests.Request("GET", leaked_url).prepare()
        return resp

    session = MagicMock()
    session.get.side_effect = fake_get
    client = HttpClient(max_attempts=2, session_factory=lambda: session, sleep_fn=lambda _: None)

    fetched = FredSource(client, registry).fetch("EFFR", as_of=stamp.date())
    assert fetched.status == SourceStatus.CACHED
    assert fetched.data.latest.value == 4.33
    # 绝不再撞 fredgraph.csv
    assert requested_urls and all(url == FRED_API_OBSERVATIONS for url in requested_urls)
    assert all("fredgraph.csv" not in url for url in requested_urls)

    # 1. SourceFetchResult.error 与脱敏函数输出绝不含原始 Key
    assert fetched.health.error is not None
    assert secret not in fetched.health.error
    assert secret not in redact_secrets(leaked_url, secret)

    # 2. health.json 落盘文件绝不含原始 Key
    registry.save()
    health_json_text = registry.store.path("health").read_text(encoding="utf-8")
    assert secret not in health_json_text

    # 3. view_model health 数据结构与前端渲染 HTML 绝不含原始 Key
    inputs = build_fixture_inputs(stamp.date())
    build = run_build(tmp_path / "out.json", registry.store.data_dir, fixture=True, save_state=False,
                      as_of=stamp.date(), inputs=inputs)
    # 将本次含脱敏错误记录注入视图模型再渲染验证
    from mfc.view_model import build_view_model
    merged_health = {**build.health, "fred:EFFR": fetched.health}
    view_model = build_view_model(build.metrics, inputs, merged_health, built_at=stamp, fixture=True)
    vm_text = json.dumps(view_model, ensure_ascii=False)
    html_text = render_dashboard_html(view_model)
    assert secret not in vm_text
    assert secret not in html_text


def test_fred_fetch_many_caps_concurrency_at_two(registry, monkeypatch, stamp):
    monkeypatch.setenv("FRED_API_KEY", "unit_test_concurrency_key")
    active = 0
    peak = 0
    lock = Lock()

    class SlowClient:
        def get(self, url, **kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            sleep(0.03)
            with lock:
                active -= 1
            return type("Response", (), {
                "json": lambda self: {"observations": [{"date": "2026-12-04", "value": "4.0"}]}
            })()

    ids = ("SOFR", "EFFR", "OBFR", "DGS2", "DGS10", "DGS30")
    results = FredSource(SlowClient(), registry).fetch_many(ids, workers=8, as_of=stamp.date())
    assert len(results) == len(ids)
    assert all(item.status == SourceStatus.LIVE for item in results.values())
    assert peak <= 2
