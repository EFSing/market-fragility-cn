import json
from dataclasses import replace
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import MagicMock

import pytest
import requests

from mfc.freshness import is_fresh, merge_priority_series, observation_age, splice_series
from mfc.health import HealthRegistry, series_result
from mfc.http_client import HttpClient, redact_secrets
from mfc.models import SeriesPoint, SourceStatus, TimeSeries
from mfc.state_store import STATE_FILES, StateStore


def make_response(code):
    response = requests.Response()
    response.status_code = code
    response.url = "https://example.invalid"
    return response


@pytest.mark.parametrize("code", [408, 429, 500, 503])
def test_http_retries_exponentially(code):
    session = MagicMock()
    session.__enter__.return_value = session
    session.get.side_effect = [make_response(code), requests.Timeout(), make_response(code), make_response(200)]
    waits = []
    client = HttpClient(session_factory=lambda: session, sleep_fn=waits.append)
    assert client.get("https://example.invalid", timeout=2).status_code == 200
    assert waits == [2, 4, 8]
    assert all(call.kwargs["timeout"] == 2 for call in session.get.call_args_list)


@pytest.mark.parametrize("code", [400, 401, 403, 404, 451])
def test_http_does_not_retry_other_client_errors(code):
    session = MagicMock()
    session.__enter__.return_value = session
    session.get.return_value = make_response(code)
    waits = []
    with pytest.raises(requests.HTTPError):
        HttpClient(session_factory=lambda: session, sleep_fn=waits.append).get("https://example.invalid")
    assert session.get.call_count == 1
    assert waits == []


def test_http_sends_no_user_agent_on_wire():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.headers.get("User-Agent"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    def new_session():
        session = requests.Session()
        session.trust_env = False
        return session

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            client = HttpClient(session_factory=new_session)
            url = f"http://127.0.0.1:{server.server_port}"
            client.get(url, headers={"user-agent": "normal"})
            client.get(url, headers={"user-agent": "should disappear"}, omit_user_agent=True)
        finally:
            server.shutdown()
            thread.join(timeout=1)
    assert received == ["normal", None]


def test_http_reuses_session_per_thread_and_isolates_across_threads():
    created = []

    def factory():
        session = MagicMock()
        session.get.return_value = make_response(200)
        created.append(session)
        return session

    client = HttpClient(session_factory=factory)
    client.get("https://example.invalid/1")
    client.get("https://example.invalid/2")
    assert len(created) == 1
    assert created[0].get.call_count == 2

    def worker():
        client.get("https://example.invalid/3")

    t = Thread(target=worker)
    t.start()
    t.join(timeout=2)
    assert len(created) == 2
    assert created[1].get.call_count == 1
    client.close()
    assert all(s.close.call_count == 1 for s in created)


@pytest.mark.parametrize("code", [400, 403, 429, 500])
def test_http_redacts_api_key_in_http_errors(code):
    secret = "test_secret_fred_key_99887766"
    leaked_url = f"https://api.stlouisfed.org/fred/series/observations?series_id=SOFR&api_key={secret}&file_type=json"
    response = requests.Response()
    response.status_code = code
    response.reason = "Error"
    response.url = leaked_url
    response.request = requests.Request("GET", leaked_url).prepare()

    session = MagicMock()
    session.get.return_value = response
    client = HttpClient(max_attempts=2, session_factory=lambda: session, sleep_fn=lambda _: None)
    with pytest.raises(requests.HTTPError) as exc_info:
        client.get(
            "https://api.stlouisfed.org/fred/series/observations",
            params={"series_id": "SOFR", "api_key": secret, "file_type": "json"},
        )
    assert secret not in str(exc_info.value)
    assert "api_key=***" in str(exc_info.value)
    assert secret not in exc_info.value.response.url
    assert secret not in exc_info.value.request.url


def test_http_redacts_api_key_in_timeout_errors():
    secret = "test_secret_timeout_key_112233"
    leaked_url = f"https://api.stlouisfed.org/fred/series/observations?api_key={secret}&series_id=EFFR"
    req = requests.Request("GET", leaked_url).prepare()
    timeout_exc = requests.Timeout(f"Read timed out for {leaked_url}", request=req)

    session = MagicMock()
    session.get.side_effect = timeout_exc
    client = HttpClient(max_attempts=1, session_factory=lambda: session, sleep_fn=lambda _: None)
    with pytest.raises(requests.Timeout) as exc_info:
        client.get(
            "https://api.stlouisfed.org/fred/series/observations",
            params={"api_key": secret, "series_id": "EFFR"},
        )
    assert secret not in str(exc_info.value)
    assert "api_key=***" in str(exc_info.value)
    assert secret not in exc_info.value.request.url
    assert redact_secrets(f"url={leaked_url}", secret) == (
        "url=https://api.stlouisfed.org/fred/series/observations?api_key=***&series_id=EFFR"
    )


def test_observation_freshness_uses_calendar_days():
    friday, monday = date(2026, 12, 4), date(2026, 12, 7)
    assert observation_age(friday, monday) == 3
    assert is_fresh(friday, monday, 3)
    assert not is_fresh(friday, monday, 2)
    assert not is_fresh(monday, friday, 3)


def test_splice_only_extends_by_real_dates_without_displacing_primary(stamp):
    def point(day, value, stamp=stamp):
        return SeriesPoint(date(2026, 12, day), value, stamp)

    series = TimeSeries("rate", (point(1, 10), point(3, 30)), "%", "Daily", "priority", 7)
    later = stamp + timedelta(hours=1)
    alternate = replace(series, points=(point(2, 20), point(3, 99, later), point(6, 60, later)))
    data = splice_series(series, alternate)
    assert [(p.observation_date.day, p.value) for p in data.points] == [(1, 10), (3, 30), (6, 60)]
    assert data.latest.fetched_at == later
    with pytest.raises(ValueError, match="单位"):
        splice_series(series, replace(alternate, unit="基点"))


def test_merge_priority_preserves_real_prefix_and_tail(stamp):
    anchor = TimeSeries("IORB", (SeriesPoint(date(2021, 7, 29), .15, stamp),),
                        "%", "Daily", "official", 10)
    fallback = replace(anchor, points=tuple(
        SeriesPoint(date(2021, 7, day), .2, stamp) for day in (28, 29, 31)
    ))
    assert [(point.observation_date.day, point.value) for point in merge_priority_series(anchor, fallback).points] == [
        (28, .2), (29, .15), (31, .2),
    ]


def test_state_files_initialize_and_replace_atomically(tmp_path):
    store = StateStore(tmp_path)
    for key, filename in STATE_FILES.items():
        assert store.read(key) == {}
        store.write(key, {"状态": "正常"})
        assert json.loads((tmp_path / filename).read_text(encoding="utf-8")) == {"状态": "正常"}
    old = store.path("dash-state").read_bytes()
    with pytest.raises(ValueError):
        store.write("dash-state", {"bad": float("nan")})
    assert store.path("dash-state").read_bytes() == old
    assert not list(tmp_path.glob("*.tmp"))
    store.path("chain-state").write_text("{", encoding="utf-8")
    assert store.read("chain-state") == {}
    assert store.update("chain-state", lambda old: {**old, "version": 1}, {}) == {"version": 1}
    assert store.read("chain-state", []) == []


def test_health_serialization_and_degradation(registry, stamp):
    point = SeriesPoint(date(2026, 12, 4), 3, stamp)
    series = TimeSeries("rate", (point,), "%", "Daily", "test", 3)
    for id, age, data, cached, expected in (
        ("normal", 3, series, False, SourceStatus.LIVE),
        ("backup", 3, series, True, SourceStatus.CACHED),
        ("expired", 2, series, True, SourceStatus.STALE),
        ("missing", 3, None, False, SourceStatus.UNAVAILABLE),
    ):
        item = series_result(registry, id, data, frequency="Daily", max_age_days=age,
                             as_of=stamp.date(), cached=cached, error="测试")
        assert item.status == expected
        assert item.health.status.label_zh in {"在线", "缓存", "过期", "不可用"}
        assert item.health.delay_days == (3 if data else None)
    registry.save()
    copy = HealthRegistry(registry.store)
    copy.load()
    assert copy.snapshot() == registry.snapshot()
    payload = registry.store.read("health")
    payload["broken"] = {"source": "broken", "status": "unknown"}
    registry.store.write("health", payload)
    copy.load()
    assert "broken" not in copy.snapshot()


def test_scheduled_policy_rate_future_freshness_window(registry, stamp):
    from mfc.view_model import _issue_label

    as_of = date(2026, 12, 25)
    for source in ("fed:iorb", "fred:IORB"):
        series_ok = TimeSeries("IORB", (SeriesPoint(as_of + timedelta(days=3), 4.0, stamp),),
                               "%", "Daily, 7-Day", "test", 10)
        res_ok = series_result(registry, source, series_ok, frequency="Daily, 7-Day", max_age_days=10, as_of=as_of)
        assert res_ok.status == SourceStatus.LIVE
        assert res_ok.health.delay_days == -3
        assert _issue_label(res_ok.health) == "已排期生效"

        series_far = TimeSeries("IORB", (SeriesPoint(as_of + timedelta(days=8), 4.0, stamp),),
                                "%", "Daily, 7-Day", "test", 10)
        res_far = series_result(registry, source, series_far, frequency="Daily, 7-Day", max_age_days=10, as_of=as_of)
        assert res_far.status == SourceStatus.STALE
        assert res_far.health.delay_days == -8
        assert _issue_label(res_far.health) == "未来生效日超出前瞻窗口"

    for offset in (1, 3):
        series_bad = TimeSeries("SOFR", (SeriesPoint(as_of + timedelta(days=offset), 4.0, stamp),),
                                "%", "Daily", "test", 5)
        res_bad = series_result(registry, "fred:SOFR", series_bad, frequency="Daily", max_age_days=5, as_of=as_of)
        assert res_bad.status == SourceStatus.STALE
        assert res_bad.health.delay_days == -offset
        assert _issue_label(res_bad.health) == "异常未来观测日"
