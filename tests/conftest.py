"""Shared helpers: a fake Boostly server on httpx.MockTransport. No test talks to the real network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx
import pytest

import boostly

BASE = "https://api.boostly.test"
KEY = "test_platform_key_0000000000000000000000"
FACTORY_KEY = "blf_test_factory_key_00000000000000000000"
ADV_KEY = "test_advertiser_key_00000000000000000000"
CONTRACT: Dict[str, Dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "contract.json").read_text(encoding="utf-8")
)

Handler = Callable[[httpx.Request], httpx.Response]


def recorded(name: str) -> httpx.Response:
    """The answer the real Boostly backend gave for this call (recorded on a local test database)."""
    item = CONTRACT[name]
    if item["body"] == "":
        return httpx.Response(item["status"])
    headers = {"Retry-After": item["retry_after"]} if item.get("retry_after") else {}
    return httpx.Response(item["status"], json=item["body"], headers=headers)


class Server:
    """Records every request and answers from a list of responses or a function."""

    def __init__(self, answer: Any = None) -> None:
        self.requests: List[httpx.Request] = []
        self.bodies: List[Any] = []
        self.answers: List[Any] = list(answer) if isinstance(answer, list) else []
        self.func: Optional[Handler] = answer if callable(answer) else None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        content = request.read()
        self.bodies.append(json.loads(content) if content else None)
        if self.func is not None:
            return self.func(request)
        if not self.answers:
            raise AssertionError(f"unexpected request {request.method} {request.url}")
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            return answer(request)  # type: ignore[no-any-return]
        return answer  # type: ignore[no-any-return]

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


FAST = boostly.RetryPolicy(max_attempts=3, backoff=0, max_backoff=0, jitter=False)


def sync_client(cls: type, server: Server, key: str = KEY, **kwargs: Any) -> Any:
    kwargs.setdefault("retry", FAST)
    return cls(key, base_url=BASE, http_client=httpx.Client(transport=httpx.MockTransport(server)), **kwargs)


def async_client(cls: type, server: Server, key: str = KEY, **kwargs: Any) -> Any:
    kwargs.setdefault("retry", FAST)
    return cls(key, base_url=BASE, http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)), **kwargs)


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> List[float]:
    """Retries without waiting; the waits are recorded."""
    waits: List[float] = []
    monkeypatch.setattr("boostly._sync.time.sleep", waits.append)

    async def fake(delay: float) -> None:
        waits.append(delay)

    monkeypatch.setattr("boostly._async.asyncio.sleep", fake)
    return waits


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any attempt to open a real socket fails the test."""
    import socket

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("tests must not use the real network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
