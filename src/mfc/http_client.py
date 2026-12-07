from collections.abc import Callable
from time import sleep
from typing import Any

import requests
from urllib3.util import SKIP_HEADER


class HttpClient:
    """最多四次尝试，分别等待 2、4、8 秒。"""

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

    def get(
        self, url: str, *, omit_user_agent: bool = False, **kwargs: Any
    ) -> requests.Response:
        headers = requests.structures.CaseInsensitiveDict(kwargs.pop("headers", {}) or {})
        timeout = kwargs.pop("timeout", self.timeout)
        if omit_user_agent:
            # Requests 传递此标记，urllib3 在实际发送时省略整个请求头。
            headers["User-Agent"] = SKIP_HEADER
        with self.session_factory() as session:
            for attempt in range(self.max_attempts):
                try:
                    response = session.get(url, headers=headers, timeout=timeout, **kwargs)
                    response.raise_for_status()
                    return response
                except requests.HTTPError as exc:
                    code = exc.response.status_code if exc.response is not None else 0
                    if code not in {408, 429} and not 500 <= code <= 599:
                        raise
                    if attempt == self.max_attempts - 1:
                        raise
                except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
                    if attempt == self.max_attempts - 1:
                        raise
                self.sleep_fn(2 ** (attempt + 1))
        raise RuntimeError("HTTP 重试循环意外结束")
