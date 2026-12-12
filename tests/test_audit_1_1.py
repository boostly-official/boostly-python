"""Regression tests for SDK audit findings."""

import httpx
import pytest

from boostly import AsyncBoostly, Boostly, BoostlyError, CampaignsMeta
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


def test_campaign_metadata_fields():
    meta = CampaignsMeta.parse(
        {
            "price_tiers": [],
            "folder_price_tiers": [{"tier": 1, "price_minor": 100}],
            "min_price_minor_by_kind": {"folder": 100},
            "audiences": {"all": {"multiplier": 1.0, "extra_minor": 0, "title": "All"}},
            "protection": {"freeze_hours": 24, "unsubscribe_check_days": 3, "refund": "Refund"},
        }
    )
    assert meta.folder_price_tiers[0].price_minor == 100
    assert meta.min_price_minor_by_kind == {"folder": 100}
    assert meta.audiences["all"].title == "All"
    assert meta.protection is not None
    assert meta.protection.freeze_hours == 24
    assert CampaignsMeta.parse({"price_tiers": []}).protection is None


def test_new_webhook_routes():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/history"):
            return httpx.Response(200, json={"items": [{"event_id": "e1", "delivered": 1}]})
        return httpx.Response(200, json={"test": True, "delivered": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http, Boostly("test-key", http_client=http) as client:
        assert client.sandbox_run(send_webhook=True)["test"]
        assert client.webhook_history()[0]["event_id"] == "e1"
        assert client.webhook_replay(5)["delivered"]
    assert requests[0].url.params["send_webhook"] == "true"
    assert requests[2].url.path == "/v1/webhook/replay/5"


@pytest.mark.asyncio
async def test_async_webhook_routes():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/history"):
            return httpx.Response(200, json={"items": []})
        return httpx.Response(200, json={"test": True, "delivered": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with AsyncBoostly("test-key", http_client=http) as client:
            assert (await client.sandbox_run())["test"]
            assert await client.webhook_history() == []
            assert (await client.webhook_replay(5))["delivered"]
