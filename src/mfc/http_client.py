from collections.abc import Callable
import re
import threading
from time import sleep
from typing import Any

import requests
from urllib3.util import SKIP_HEADER

_SECRET_PARAM_RE = re.compile(
    r"(?i)(api_key|apikey)(\s*(?:=|%3d)\s*)([^&\s'\"\)\],}]+)"
)


def redact_secrets(text: str, *secrets: str) -> str:
    """移除 URL/日志/异常文本中的敏感查询参数与显式密钥。"""
    sanitized = _SECRET_PARAM_RE.sub(r"\1\2***", text)
    for secret in secrets:
        if secret:
            sanitized = sanitized.replace(secret, "***")
    return sanitized


def _sanitize_exception(exc: BaseException, secrets: tuple[str, ...]) -> None:
    """就地脱敏异常消息及关联的 requests 请求/响应 URL，保留原异常类型。"""
    if getattr(exc, "args", None):
        exc.args = tuple(
            redact_secrets(arg, *secrets) if isinstance(arg, str) else arg
            for arg in exc.args
        )
    for attr in ("request", "response"):
        obj = getattr(exc, attr, None)
        if obj is not None:
            url = getattr(obj, "url", None)
            if isinstance(url, str) and url:
                obj.url = redact_secrets(url, *secrets)
            path_url = getattr(obj, "path_url", None)
            if isinstance(path_url, str) and path_url:
                try:
                    obj.path_url = redact_secrets(path_url, *secrets)
                except AttributeError:
                    pass


def _extract_param_secrets(kwargs: dict[str, Any]) -> tuple[str, ...]:
    params = kwargs.get("params")
    secrets: list[str] = []
    if isinstance(params, dict):
        for key, value in params.items():
            if str(key).lower() in {"api_key", "apikey"} and value:
                secrets.append(str(value))
    return tuple(secrets)


class HttpClient:
    """最多四次尝试，分别等待 2、4、8 秒。每线程复用 Session。"""

    def __init__(
        self,
        *,
        timeout: float | tuple[float, float] = (4, 10),
        max_attempts: int = 4,
        sleep_fn: Callable[[float], None] = sleep,
        session_factory: Callable[[], requests.Session] = requests.Session,
    ) -> None:
        if not 1 <= max_attempts <= 4:
            raise ValueError("HTTP 尝试次数必须在 1 至 4 之间")
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.sleep_fn = sleep_fn
        self.session_factory = session_factory
        self._local = threading.local()
        self._sessions: list[requests.Session] = []
        self._sessions_lock = threading.Lock()

    def _get_session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = self.session_factory()
            self._local.session = session
            with self._sessions_lock:
                self._sessions.append(session)
        return session

    def close(self) -> None:
        with self._sessions_lock:
            sessions, self._sessions = self._sessions, []
        for session in sessions:
            close = getattr(session, "close", None)
            if callable(close):
                close()
        if hasattr(self._local, "session"):
            delattr(self._local, "session")

    def get(
        self, url: str, *, omit_user_agent: bool = False, **kwargs: Any
    ) -> requests.Response:
        headers = requests.structures.CaseInsensitiveDict(kwargs.pop("headers", {}) or {})
        timeout = kwargs.pop("timeout", self.timeout)
        secrets = _extract_param_secrets(kwargs)
        if omit_user_agent:
            # Requests 传递此标记，urllib3 在实际发送时省略整个请求头。
            headers["User-Agent"] = SKIP_HEADER
        session = self._get_session()
        for attempt in range(self.max_attempts):
            try:
                response = session.get(url, headers=headers, timeout=timeout, **kwargs)
                response.raise_for_status()
                return response
            except requests.HTTPError as exc:
                code = exc.response.status_code if exc.response is not None else 0
                if code not in {408, 429} and not 500 <= code <= 599:
                    _sanitize_exception(exc, secrets)
                    raise
                if attempt == self.max_attempts - 1:
                    _sanitize_exception(exc, secrets)
                    raise
            except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
                if attempt == self.max_attempts - 1:
                    _sanitize_exception(exc, secrets)
                    raise
            except Exception as exc:
                _sanitize_exception(exc, secrets)
                raise
            self.sleep_fn(2 ** (attempt + 1))
        raise RuntimeError("HTTP 重试循环意外结束")
