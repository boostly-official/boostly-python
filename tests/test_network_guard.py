"""The test suite's network guard: real network blocked, asyncio still working on every platform.

Regression: on Windows, asyncio's event loop builds its internal wake-up pipe with socket.socketpair(), which Python
implements there by connecting two sockets over 127.0.0.1. The first guard refused every connect(), so every async test
failed at setup on Windows. These tests imitate that implementation on any platform.
"""

from __future__ import annotations

import asyncio
import socket
from typing import Any, Callable, List

import httpx
import pytest

import boostly

from . import conftest
from .conftest import Server, async_client, recorded


def loopback_socketpair(calls: List[int], host: str = "127.0.0.1") -> Callable[..., Any]:
    """socket.socketpair() the way Python builds it where the OS has none (Windows): listen, connect, accept."""

    def pair(family: int = socket.AF_INET, type: int = socket.SOCK_STREAM, proto: int = 0) -> Any:
        calls.append(1)
        listener = socket.socket(socket.AF_INET, type, proto)
        try:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            client = socket.socket(socket.AF_INET, type, proto)
            try:
                client.connect((host, port))
                server, _ = listener.accept()
            except BaseException:
                client.close()
                raise
        finally:
            listener.close()
        return server, client

    return pair


def test_socketpair_over_loopback_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: List[int] = []
    monkeypatch.setattr(conftest, "SOCKETPAIR", loopback_socketpair(calls))
    first, second = socket.socketpair()
    with first, second:
        first.sendall(b"ping")
        assert second.recv(4) == b"ping"
    assert calls == [1]


def test_an_event_loop_starts_when_socketpair_uses_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: List[int] = []
    monkeypatch.setattr(conftest, "SOCKETPAIR", loopback_socketpair(calls))

    async def main() -> str:
        server = Server([recorded("tasks")])
        async with async_client(boostly.AsyncBoostly, server) as client:
            page = await client.tasks(7301)
        return page.tasks[0].title

    loop = asyncio.new_event_loop()  # the event loop's wake-up pipe is a socketpair()
    try:
        assert loop.run_until_complete(main()) == "Campaign"
    finally:
        loop.close()
    assert calls, "the event loop did not build its pipe through socket.socketpair()"


def test_socketpair_may_not_reach_a_non_loopback_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conftest, "SOCKETPAIR", loopback_socketpair([], host="192.0.2.1"))
    with pytest.raises(conftest.RealNetworkUsed):
        socket.socketpair()


def _tcp(action: Callable[[socket.socket], Any]) -> Callable[[], Any]:
    def run() -> Any:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            return action(sock)

    return run


def _udp_send() -> Any:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        return sock.sendto(b"x", ("192.0.2.1", 53))


def _sync_http() -> Any:
    with httpx.Client(trust_env=False) as client:  # no proxy from the environment: the lookup itself is tried
        return client.get("https://www.boostlyofficial.online/v1/self-test")


def _async_http() -> Any:
    async def main() -> Any:
        async with httpx.AsyncClient(trust_env=False) as client:
            return await client.get("https://www.boostlyofficial.online/v1/self-test")

    return asyncio.run(main())


def _sdk_call() -> Any:
    with boostly.Boostly("test_platform_key_0000000000000000000000", retry=False) as client:
        return client.self_test()


@pytest.mark.parametrize(
    "attempt",
    [
        _tcp(lambda s: s.connect(("192.0.2.1", 443))),
        _tcp(lambda s: s.connect(("127.0.0.1", 9))),  # loopback outside socketpair() is refused as well
        _tcp(lambda s: s.connect_ex(("192.0.2.1", 443))),
        lambda: socket.create_connection(("192.0.2.1", 443)),
        lambda: socket.getaddrinfo("www.boostlyofficial.online", 443),
        lambda: socket.gethostbyname("www.boostlyofficial.online"),
        lambda: socket.gethostbyname_ex("www.boostlyofficial.online"),
        _udp_send,
        _sync_http,
        _async_http,
    ],
    ids=[
        "connect",
        "connect-loopback",
        "connect_ex",
        "create_connection",
        "getaddrinfo",
        "gethostbyname",
        "gethostbyname_ex",
        "sendto",
        "httpx",
        "httpx-async",
    ],
)
def test_the_real_network_stays_blocked(attempt: Callable[[], Any]) -> None:
    with pytest.raises(BaseException) as caught:
        attempt()
    assert _guard_error_in(caught.value), f"not stopped by the guard: {caught.value!r}"


def _guard_error_in(error: BaseException) -> bool:
    """The guard's error, possibly wrapped (anyio's happy eyeballs raise an exception group)."""
    seen: List[BaseException] = []
    todo = [error]
    while todo:
        item = todo.pop()
        if item in seen:
            continue
        seen.append(item)
        if isinstance(item, conftest.RealNetworkUsed):
            return True
        todo += list(getattr(item, "exceptions", ()))
        todo += [x for x in (item.__cause__, item.__context__) if x is not None]
    return False


def test_the_sdk_cannot_reach_the_real_api() -> None:
    # The SDK maps transport failures to its own errors; the guard's error must not be swallowed or retried.
    with pytest.raises(conftest.RealNetworkUsed):
        _sdk_call()
