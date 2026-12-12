"""Configuration shared by every client."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Union

import httpx

from . import _transport as t


class _Core:
    _key_env = "BOOSTLY_API_KEY"
    _key_name = "api_key"

    def __init__(
        self,
        api_key: Optional[str],
        *,
        base_url: Optional[str],
        timeout: t.TimeoutTypes,
        retry: Union[t.RetryPolicy, int, bool, None],
        user_agent: Optional[str],
        has_client: bool,
    ) -> None:
        self._key = t.check_key(api_key, self._key_env, self._key_name)
        # BOOSTLY_BASE_URL is the variable the Boostly docs use for the API address.
        self.base_url = t.check_base_url(
            base_url if base_url is not None else os.environ.get("BOOSTLY_BASE_URL") or t.DEFAULT_BASE_URL
        )
        # A client you pass keeps its own timeout unless you give one here.
        self._timeout: Any = httpx.USE_CLIENT_DEFAULT if (timeout is None and has_client) else t.make_timeout(timeout)
        self._default_timeout = timeout is None and not has_client
        self.retry = t.make_retry(retry)
        self._headers: Dict[str, str] = {
            "Authorization": "Bearer " + self._key,
            "Accept": "application/json",
            "User-Agent": t.user_agent(user_agent),
        }

    def __repr__(self) -> str:  # never shows the key
        return f"{type(self).__name__}(base_url={self.base_url!r}, api_key='***')"

    def _build(self, http: Any, call: t.Call[Any]) -> httpx.Request:
        request: httpx.Request = http.build_request(
            call.method,
            self.base_url + call.path,
            params=call.params,
            json=call.json,
            headers=t.request_headers(self._headers, call),
            timeout=(
                httpx.Timeout(15.0, connect=5.0)
                if self._default_timeout and call.method == "POST" and call.path.startswith("/v1/tasks/")
                else self._timeout
            ),
        )
        return request

    @staticmethod
    def _content_length(response: httpx.Response) -> int:
        try:
            return int(response.headers.get("content-length") or 0)
        except ValueError:
            return 0
