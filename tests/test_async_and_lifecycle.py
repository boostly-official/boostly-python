"""Concurrency, cancellation, connection reuse, closing, iterators and long-running use."""

from __future__ import annotations

import asyncio
import gc
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Any, List

import httpx
import pytest

import boostly
from boostly import AsyncBoostly, AsyncBoostlyFactory, Boostly, BoostlyFactory

from .conftest import BASE, FACTORY_KEY, KEY, Server, async_client, recorded, sync_client


def self_test_answer(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"readiness": 100, "checks": []})


async def test_many_concurrent_async_requests_share_one_client() -> None:
    server = Server(self_test_answer)
    async with async_client(AsyncBoostly, server) as client:
        results = await asyncio.gather(*(client.self_test() for _ in range(500)))
    assert len(results) == 500 and all(r.readiness == 100 for r in results) and len(server.requests) == 500


def test_one_sync_client_is_safe_across_threads() -> None:
    lock = threading.Lock()
    seen: List[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        with lock:
            seen.append(request.headers["authorization"])
        return httpx.Response(200, json={"readiness": 1, "checks": []})

    with sync_client(Boostly, Server(answer)) as client, ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: client.self_test().readiness, range(300)))
    assert results == [1] * 300 and set(seen) == {"Bearer " + KEY}


async def test_cancellation_propagates_and_frees_the_connection() -> None:
    started = asyncio.Event()

    async def slow(request: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.sleep(30)
        return httpx.Response(200, json={"readiness": 1, "checks": []})  # pragma: no cover

    async with AsyncBoostly(
        KEY, base_url=BASE, http_client=httpx.AsyncClient(transport=httpx.MockTransport(slow))
    ) as client:
        task = asyncio.create_task(client.self_test())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # the client keeps working after a cancelled request
        client._http._transport = httpx.MockTransport(self_test_answer)
        assert (await client.self_test()).readiness == 100


async def test_cancellation_during_a_retry_wait_is_not_swallowed() -> None:
    server = Server(lambda request: httpx.Response(503))
    policy = boostly.RetryPolicy(max_attempts=5, backoff=10, jitter=False)
    async with async_client(AsyncBoostly, server, retry=policy) as client:
        task = asyncio.create_task(client.self_test())
        for _ in range(20):
            await asyncio.sleep(0)
            if server.requests:
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert len(server.requests) == 1


async def test_timeouts_with_asyncio_wait_for() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)  # pragma: no cover

    async with AsyncBoostly(
        KEY, base_url=BASE, http_client=httpx.AsyncClient(transport=httpx.MockTransport(slow))
    ) as client:
        with pytest.raises((asyncio.TimeoutError, TimeoutError)):
            await asyncio.wait_for(client.self_test(), 0.05)


def test_own_clients_close_and_cannot_be_used_after() -> None:
    client = Boostly(KEY, base_url=BASE)
    http = client._http
    client.close()
    client.close()  # twice is fine
    assert http.is_closed
    with pytest.raises(RuntimeError):
        client.self_test()


async def test_own_async_client_closes() -> None:
    client = AsyncBoostly(KEY, base_url=BASE)
    http = client._http
    async with client:
        pass
    await client.close()
    assert http.is_closed
    with pytest.raises(RuntimeError):
        await client.self_test()


def test_a_client_you_pass_is_not_closed_by_the_sdk() -> None:
    http = httpx.Client(transport=httpx.MockTransport(self_test_answer))
    with Boostly(KEY, base_url=BASE, http_client=http) as client:
        client.self_test()
    assert not http.is_closed
    with Boostly(KEY, base_url=BASE, http_client=http) as client:  # and can be used again
        client.self_test()
    http.close()


async def test_an_async_client_you_pass_is_not_closed() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(self_test_answer))
    async with AsyncBoostly(KEY, base_url=BASE, http_client=http) as client:
        await client.self_test()
    assert not http.is_closed
    await http.aclose()


def test_timeout_settings() -> None:
    with Boostly(KEY, base_url=BASE) as client:
        assert client._timeout == httpx.Timeout(10.0, connect=5.0)
    with Boostly(KEY, base_url=BASE, timeout=3) as client:
        assert client._timeout == httpx.Timeout(3.0, connect=3.0)
    custom = httpx.Timeout(20, connect=2)
    with Boostly(KEY, base_url=BASE, timeout=custom) as client:
        assert client._timeout is custom
    http = httpx.Client(timeout=42)
    with Boostly(KEY, base_url=BASE, http_client=http) as client:
        assert client._timeout is httpx.USE_CLIENT_DEFAULT
    http.close()
    for bad in (0, -1, 601, "10", True):
        with pytest.raises(ValueError):
            Boostly(KEY, base_url=BASE, timeout=bad)  # type: ignore[arg-type]


def test_timeout_is_sent_with_each_request() -> None:
    seen: List[Any] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, json={"readiness": 1, "checks": []})

    with sync_client(Boostly, Server(answer), timeout=2.5) as client:
        client.self_test()
    assert seen[0]["read"] == 2.5


def test_no_resource_warnings_after_many_requests() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", ResourceWarning)
        for _ in range(3):
            with sync_client(Boostly, Server(self_test_answer)) as client:
                for _ in range(200):
                    client.self_test()
        gc.collect()


def test_iter_events_pages_until_empty_and_never_loops_forever() -> None:
    def page(start: int, n: int) -> httpx.Response:
        return httpx.Response(
            200, json=[{"sequence": start + i, "id": f"e{start + i}", "payload": {}} for i in range(n)]
        )

    server = Server([page(1, 100), page(101, 3), httpx.Response(200, json=[])])
    with sync_client(Boostly, server) as client:
        events = list(client.iter_events(0))
    assert [e.sequence for e in events][-1] == 103 and len(events) == 103
    assert [r.url.params["after_sequence"] for r in server.requests] == ["0", "100", "103"]
    stuck = Server([page(5, 1)])
    with sync_client(Boostly, stuck) as client:
        assert len(list(client.iter_events(10))) == 1 and len(stuck.requests) == 1


async def test_async_iterators() -> None:
    server = Server(
        [
            httpx.Response(200, json=[{"sequence": 1, "id": "a", "payload": {}}]),
            httpx.Response(200, json=[]),
            httpx.Response(200, json=[{"sequence": 0, "id": "z", "payload": {}}]),
        ]
    )
    async with async_client(AsyncBoostly, server) as client:
        assert [e.id async for e in client.iter_events()] == ["a"]
        assert [e.id async for e in client.iter_events(0)] == ["z"]
    bots = recorded("factory_bots").json()
    two = {**bots, "total": 2, "limit": 1}
    server = Server([httpx.Response(200, json=two), httpx.Response(200, json={**two, "offset": 1})])
    async with async_client(AsyncBoostlyFactory, server, FACTORY_KEY) as factory:
        assert len([b async for b in factory.iter_bots(page_size=1, status="pending")]) == 2


def test_iter_bots_pages() -> None:
    bots = recorded("factory_bots").json()
    server = Server(
        [
            httpx.Response(200, json={**bots, "total": 3}),
            httpx.Response(200, json={**bots, "total": 3}),
            httpx.Response(200, json={**bots, "bots": [], "total": 3}),
        ]
    )
    with sync_client(BoostlyFactory, server, FACTORY_KEY) as factory:
        assert len(list(factory.iter_bots(page_size=1))) == 2
    assert [r.url.params["offset"] for r in server.requests] == ["0", "1", "2"]


async def test_async_check_many_and_gate_fail_closed() -> None:
    server = Server(lambda r: httpx.Response(200, json={"results": [], "confirmed_ids": []}))
    async with async_client(AsyncBoostly, server) as client:
        assert (await client.check_many(5, [])).results == []
        assert (await client.check_many(5, [str(i) for i in range(31)])).confirmed_ids == []
    assert len(server.requests) == 2
    async with async_client(AsyncBoostly, Server([httpx.Response(401), httpx.Response(401)])) as client:
        assert (await client.gate(5)).fail_open  # the API asks to keep access on any error
        with pytest.raises(boostly.AuthenticationError):
            await client.gate(5, fail_open=False)
