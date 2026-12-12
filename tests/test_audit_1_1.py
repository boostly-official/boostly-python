"""Regression tests for SDK audit findings."""
import httpx
import pytest

from boostly import AsyncBoostly, Boostly, BoostlyError
from boostly import _endpoints as ep


def test_exclude_keeps_whole_ids_within_limit():
    ids = [f"{i:02d}" + "x" * 250 for i in range(50)]
    call = ep.tasks(1, exclude=ids)
    assert call.params is not None
    joined = call.params["exclude"]
    assert len(joined) <= 2000
    assert joined.split(",") == ids[:7]


def test_batch_read_timeout_is_not_repeated():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("mock timeout", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with Boostly("test-key", http_client=http) as client:
            with pytest.raises(BoostlyError):
                client.check_many(1, ["task"])
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_async_batch_read_timeout_is_not_repeated():
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("mock timeout", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with AsyncBoostly("test-key", http_client=http) as client:
            with pytest.raises(BoostlyError):
                await client.check_many(1, ["task"])
    assert len(calls) == 1
