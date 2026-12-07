import os
import socket
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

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
    monkeypatch.delenv("MFCN_FORCE_FRED_CACHE", raising=False)


@pytest.fixture
def tmp_path():
    root = None
    if os.name == "nt" and Path("D:/").exists():
        root = Path("D:/Temp")
        root.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="mfcn-pytest-", dir=root) as directory:
        yield Path(directory)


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
