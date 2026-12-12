"""Shared helpers: a fake Boostly server on httpx.MockTransport. No test talks to the real network."""

from __future__ import annotations

import json
import socket
import threading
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


# ── no real network ──────────────────────────────────────────────────────────────────────────────────────────
#
# Every test runs with the network blocked: no connection, no DNS lookup, no datagram leaves the machine.
#
# The one exception is socket.socketpair(). asyncio uses it for the event loop's internal wake-up pipe. Where the
# operating system has no native socketpair (Windows), Python builds the pair by connecting two sockets over the
# loopback interface. That connection never leaves the machine, so it is allowed: only to a loopback address and
# only while socket.socketpair() is running.

SOCKETPAIR = socket.socketpair  # the real implementation; a test may replace it to imitate Windows
_inside = threading.local()
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class RealNetworkUsed(AssertionError):
    """A test tried to reach the network."""


def _refuse(what: str) -> RealNetworkUsed:
    return RealNetworkUsed(f"tests must not use the real network ({what})")


def _loopback(address: Any) -> bool:
    if isinstance(address, tuple) and address:
        host = address[0]
        return isinstance(host, str) and host in LOOPBACK_HOSTS
    return False


def _socketpair(*args: Any, **kwargs: Any) -> Any:
    _inside.depth = getattr(_inside, "depth", 0) + 1
    try:
        return SOCKETPAIR(*args, **kwargs)
    finally:
        _inside.depth -= 1


def _in_socketpair() -> bool:
    return getattr(_inside, "depth", 0) > 0


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Connections, DNS lookups and datagrams fail the test, except the loopback pair inside socket.socketpair()."""
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex

    def guarded_connect(self: socket.socket, address: Any) -> None:
        if _in_socketpair() and _loopback(address):
            connect(self, address)
            return
        raise _refuse(f"connect to {address!r}")

    def guarded_connect_ex(self: socket.socket, address: Any) -> int:
        if _in_socketpair() and _loopback(address):
            return connect_ex(self, address)
        raise _refuse(f"connect_ex to {address!r}")

    def refuse_connection(address: Any, *args: Any, **kwargs: Any) -> None:
        raise _refuse(f"create_connection to {address!r}")

    def refuse_lookup(host: Any, *args: Any, **kwargs: Any) -> None:
        raise _refuse(f"DNS lookup of {host!r}")

    def refuse_datagram(self: socket.socket, data: Any, *args: Any) -> None:
        raise _refuse("sendto")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", refuse_datagram)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_lookup)
    monkeypatch.setattr(socket, "gethostbyname", refuse_lookup)
    monkeypatch.setattr(socket, "gethostbyname_ex", refuse_lookup)
    monkeypatch.setattr(socket, "socketpair", _socketpair)
