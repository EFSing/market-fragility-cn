import json
import socket
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from mfc._temporary import scratch_parent

from mfc.health import HealthRegistry
from mfc.state_store import StateStore


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    resolve = socket.getaddrinfo
    connect = socket.socket.connect

    def local_only(host, *args, **kwargs):
        if host not in {"127.0.0.1", "::1", "localhost"}:
            pytest.fail(f"单元测试尝试访问网络: {host}")
        return resolve(host, *args, **kwargs)

    def local_connect(sock, address):
        if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "::1"}:
            pytest.fail(f"单元测试尝试建立外部连接: {address[0]}")
        return connect(sock, address)

    monkeypatch.setattr(socket, "getaddrinfo", local_only)
    monkeypatch.setattr(socket.socket, "connect", local_connect)
    for setting in ("MFCN_FORCE_FRED_CACHE", "FRED_API_KEY", "MFCN_AI_SUMMARY_ENABLED", "DEEPSEEK_API_KEY",
                    "DEEPSEEK_MODEL", "DEEPSEEK_BASE_URL", "DEEPSEEK_TIMEOUT_SECONDS", "DEEPSEEK_MAX_TOKENS"):
        monkeypatch.delenv(setting, raising=False)


@pytest.fixture
def tmp_path():
    with TemporaryDirectory(prefix="mfcn-pytest-", dir=scratch_parent()) as directory:
        yield Path(directory)


@pytest.fixture
def publish_page(tmp_path):
    from scripts.refresh_guard import MODULE_IDS, TITLE

    def make(*, update_model=None, extra_text="", omit_section=None, literal_json=None):
        model = {
            "title_zh": TITLE, "as_of": "2026-12-07", "mode": "fixture",
            "modules": [{"id": id_} for id_ in sorted(MODULE_IDS)],
            "health": {
                "rows": [
                    {"id": f"测试源:{i}", "status": "cached" if i == 11 else "live",
                     "observation_date": "2026-12-07", "fetched_at": "2026-12-07T01:00:00+00:00"}
                    for i in range(12)
                ],
            },
        }
        if update_model is not None:
            update_model(model)
        payload = json.dumps(model, ensure_ascii=False) if literal_json is None else literal_json
        sections = "".join(f'<section id="{id_}">模块内容</section>'
                           for id_ in sorted(MODULE_IDS) if id_ != omit_section)
        html = (f'<!doctype html><html lang="zh-CN"><head><title>{TITLE}</title></head><body>{sections}'
                f'{extra_text}<script id="mfc-view-model" type="application/json">{payload}</script></body></html>')
        page = tmp_path / "index.html"
        page.write_text(html, encoding="utf-8")
        return page

    return make


@pytest.fixture
def registry(tmp_path):
    return HealthRegistry(StateStore(tmp_path))


@pytest.fixture
def stamp():
    return datetime(2026, 12, 7, 2, tzinfo=UTC)


@pytest.fixture
def mock_http():
    class MockHttp:
        def __init__(self, replies):
            self.replies = list(replies)
            self.calls = []

        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            if not self.replies:
                pytest.fail(f"意外 HTTP 请求 {url}")
            value = self.replies.pop(0)
            if isinstance(value, Exception):
                raise value
            if isinstance(value, str):
                return SimpleNamespace(text=value)
            if isinstance(value, bytes):
                return SimpleNamespace(content=value)
            return SimpleNamespace(json=lambda: value)

    return MockHttp
