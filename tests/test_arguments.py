"""Bad arguments fail before any request, with the same limits as the API; good ones are sent exactly."""

from __future__ import annotations

from typing import Any, Callable

import httpx
import pytest

from boostly import Boostly, BoostlyAdvertiser, BoostlyFactory

from .conftest import ADV_KEY, FACTORY_KEY, Server, recorded, sync_client

P = "a" * 32


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.tasks(0),
        lambda c: c.tasks(2**53 + 1),
        lambda c: c.tasks("5"),
        lambda c: c.tasks(True),
        lambda c: c.tasks(5, limit=0),
        lambda c: c.tasks(5, limit=31),
        lambda c: c.tasks(5, limit="5"),
        lambda c: c.tasks(5, kind="video"),
        lambda c: c.tasks(5, gender="x"),
        lambda c: c.tasks(5, age=0),
        lambda c: c.tasks(5, age="c7"),
        lambda c: c.tasks(5, age=1.5),
        lambda c: c.tasks(5, language_code="x" * 17),
        lambda c: c.tasks(5, first_name="x" * 129),
        lambda c: c.tasks(5, username="x" * 65),
        lambda c: c.tasks(5, is_premium="yes"),
        lambda c: c.tasks(5, init_data=""),
        lambda c: c.tasks(5, exclude="abc"),
        lambda c: c.tasks(5, exclude=[""]),
        lambda c: c.tasks(5, exclude=[f"{i:0100d}" for i in range(30)]),
        lambda c: c.tasks(5, language_code=5),
        lambda c: c.check(-1, "a"),
        lambda c: c.check_many(5, "abc"),
        lambda c: c.check_many(5, [None]),
        lambda c: c.gate(0),
        lambda c: c.gate_check("1"),
        lambda c: c.show_ad(5, is_premium=1),
        lambda c: c.events(-1),
        lambda c: c.events(2**62 + 1),
        lambda c: c.events(True),
        lambda c: c.set_webhook("http://example.com/hook"),
        lambda c: c.set_webhook("https://x"),
        lambda c: c.set_webhook(5),
        lambda c: c.set_webhook("https://e.com/" + "a" * 500),
    ],
)
def test_platform_arguments(call: Callable[[Any], Any]) -> None:
    server = Server([])
    with sync_client(Boostly, server) as client, pytest.raises((ValueError, TypeError)):
        call(client)
    assert server.requests == []


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.bots(limit=0),
        lambda c: c.bots(limit=101),
        lambda c: c.bots(offset=-1),
        lambda c: c.bots(status="gone"),
        lambda c: c.bots(activity="busy"),
        lambda c: c.connect("1:" + "a" * 30, consent=False),
        lambda c: c.connect("1:" + "a" * 30, consent="yes"),
        lambda c: c.connect("", consent=True),
        lambda c: c.connect("1: abc", consent=True),
        lambda c: c.connect("1:" + "a" * 30, consent=True, max_tasks=31),
        lambda c: c.connect("1:" + "a" * 30, consent=True, refresh_seconds=59),
        lambda c: c.connect("1:" + "a" * 30, consent=True, op_tasks=11),
        lambda c: c.connect("1:" + "a" * 30, consent=True, min_price=-1),
        lambda c: c.connect("1:" + "a" * 30, consent=True, excluded_topics="crypto"),
        lambda c: c.connect("1:" + "a" * 30, consent=True, excluded_offers=["x"] * 101),
        lambda c: c.connect("1:" + "a" * 30, consent=True, only_channels=1),
        lambda c: c.bot(0),
        lambda c: c.bot("1"),
        lambda c: c.update(1),
        lambda c: c.update(1, is_active="no"),
        lambda c: c.set_bot_source(1, "Sub-Gram", True),
        lambda c: c.set_bot_source(1, "subgram", "on"),
        lambda c: c.set_bot_source(1, 5, True),
        lambda c: c.rotate_key(-5),
    ],
)
def test_factory_arguments(call: Callable[[Any], Any]) -> None:
    server = Server([])
    with sync_client(BoostlyFactory, server, FACTORY_KEY) as client, pytest.raises((ValueError, TypeError)):
        call(client)
    assert server.requests == []


def _campaign(**kwargs: Any) -> Callable[[Any], Any]:
    base = {
        "kind": "link",
        "link": "https://example.com/x",
        "price_minor": 100,
        "budget_minor": 1000,
        "limit_total": 10,
    }
    return lambda c: c.create_campaign(**{**base, **kwargs})


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.transfer(3, 0),
        lambda c: c.transfer(3, -5),
        lambda c: c.transfer(3, 1.5),
        lambda c: c.transfer(3, True),
        lambda c: c.transfer(3, 10**12 + 1),
        lambda c: c.transfer(0, 5),
        lambda c: c.transfer(3, 5, idempotency_key="short"),
        lambda c: c.transfer(3, 5, idempotency_key="ключ-ключ-ключ"),
        lambda c: c.transfer(3, 5, idempotency_key="x" * 129),
        lambda c: c.transfer(3, "5"),
        lambda c: c.transfer_recipient("@ab"),
        lambda c: c.transfer_recipient("a b"),
        lambda c: c.transfer_recipient(None),
        lambda c: c.fund_campaign("c", 0),
        lambda c: c.fund_campaign("../x", 5),
        _campaign(kind="video"),
        _campaign(price_minor=0),
        _campaign(price_minor=0.5),
        _campaign(budget_minor=None),
        _campaign(limit_total=None),
        _campaign(limit_total=10_000_001),
        _campaign(title=""),
        _campaign(topic="x" * 61),
        _campaign(audience="kids"),
        _campaign(link=None),
        _campaign(link="short"),
        _campaign(draft="no"),
        _campaign(kind="channel"),
        _campaign(kind="channel", channel_ref="@chan", channel_id=-100),
        _campaign(kind="channel", channel_id=100),
        _campaign(kind="channel", channel_ref="@c"),
        _campaign(kind="folder", channel_ref="@channel", link=None),
        _campaign(kind="bot"),
        _campaign(kind="bot", bot_token="short"),
        _campaign(kind="bot", bot_token="1:" + "a" * 30, bot_link="x"),
        _campaign(only_platforms=["bad"]),
        _campaign(only_platforms=P),
        _campaign(only_platforms=[P] * 101),
        _campaign(idempotency_key="1234567"),
        lambda c: c.edit_campaign("c"),
        lambda c: c.edit_campaign("c", price_minor=0),
        lambda c: c.edit_campaign("c", title="x" * 121),
        lambda c: c.edit_campaign("c", topic=""),
        lambda c: c.edit_campaign("c", budget_minor=0),
        lambda c: c.edit_campaign("c", budget_minor=1.5),
        lambda c: c.edit_campaign("c", limit_total=0),
        lambda c: c.edit_campaign("c", limit_total=10_000_001),
        lambda c: c.set_campaign_bots("c", ["nope"]),
        lambda c: c.spread_campaign("c", 0),
        lambda c: c.spread_campaign("c", 91),
        lambda c: c.set_campaign_link("c", "x" * 301),
        lambda c: c.set_campaign_state("c", "deleted"),
        lambda c: c.set_catalog_cart([]),
        lambda c: c.campaign(""),
    ],
)
def test_advertiser_arguments(call: Callable[[Any], Any]) -> None:
    server = Server([])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client, pytest.raises((ValueError, TypeError)):
        call(client)
    assert server.requests == []


def test_tasks_sends_the_whole_profile() -> None:
    server = Server([recorded("tasks")])
    with sync_client(Boostly, server) as client:
        client.tasks(
            9,
            language_code="en",
            first_name="Neo",
            username="neo",
            is_premium=True,
            gender="male",
            age=25,
            limit=5,
            kind="channel",
            exclude=["a", "b", "a"],
        )
    assert dict(server.last.url.params) == {
        "telegram_user_id": "9",
        "language_code": "en",
        "first_name": "Neo",
        "username": "neo",
        "is_premium": "true",
        "gender": "male",
        "age": "25",
        "limit": "5",
        "kind": "channel",
        "exclude": "a,b",
    }
    server = Server([recorded("tasks")])
    with sync_client(Boostly, server) as client:
        client.tasks(9, is_premium=False, age="c3", exclude=[])
    assert dict(server.last.url.params) == {"telegram_user_id": "9", "is_premium": "false", "age": "c3"}


def test_gate_and_ad_send_the_profile() -> None:
    server = Server([recorded("gate"), recorded("ads_show")])
    with sync_client(Boostly, server) as client:
        client.gate(9, language_code="ru", first_name="A", username="a", is_premium=False)
        client.show_ad(9, language_code="ru", is_premium=True)
    assert dict(server.requests[0].url.params) == {
        "telegram_user_id": "9",
        "language_code": "ru",
        "first_name": "A",
        "username": "a",
        "is_premium": "false",
    }
    assert server.bodies[1] == {"telegram_user_id": 9, "language_code": "ru", "is_premium": True}


def test_check_many_splits_by_30_and_merges() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        import json

        ids = json.loads(request.content)["task_ids"]
        return httpx.Response(
            200,
            json={
                "results": [{"id": i, "status": "confirmed"} for i in ids],
                "confirmed_ids": ids,
                "unavailable_ids": ids[:1],
                "refresh_tasks": True,
            },
        )

    server = Server(answer)
    ids = [f"t{i}" for i in range(65)] + ["t0", 7]
    with sync_client(Boostly, server) as client:
        result = client.check_many(5, ids)
        assert client.check_many(5, []).results == []
    assert [len(b["task_ids"]) for b in server.bodies] == [30, 30, 6]
    assert len(result.results) == 66 and result.confirmed_ids[-1] == "7" and result.refresh_tasks
    assert result.unavailable_ids == ["t0", "t30", "t60"] and result["confirmed_ids"] == result.confirmed_ids


def test_factory_settings_and_lists_are_sent() -> None:
    server = Server([recorded("factory_connect"), recorded("factory_update"), recorded("factory_sources")])
    with sync_client(BoostlyFactory, server, FACTORY_KEY) as client:
        client.connect(
            "1:" + "a" * 30,
            consent=True,
            max_tasks=5,
            refresh_seconds=600,
            only_channels=True,
            op_tasks=3,
            op_enabled=False,
            min_price=0,
            excluded_topics=["crypto"],
            excluded_offers=[],
            direct_task_links=True,
            smart_order=False,
        )
        client.update(1, is_active=False)
        client.set_bot_source(1, "subgram", False)
    assert server.bodies[0] == {
        "bot_token": "1:" + "a" * 30,
        "consent": True,
        "max_tasks": 5,
        "refresh_seconds": 600,
        "only_channels": True,
        "op_tasks": 3,
        "op_enabled": False,
        "min_price": 0,
        "excluded_topics": ["crypto"],
        "excluded_offers": [],
        "direct_task_links": True,
        "smart_order": False,
    }
    assert server.bodies[1] == {"is_active": False} and server.bodies[2] == {"enabled": False}
    assert server.requests[2].url.path == "/v1/factory/bots/1/sources/subgram"
    assert dict(server.requests[0].url.params) == {}


def test_bots_filters() -> None:
    server = Server([recorded("factory_bots")])
    with sync_client(BoostlyFactory, server, FACTORY_KEY) as client:
        client.bots(offset=20, limit=50, status="active", activity="online")
    assert dict(server.last.url.params) == {"offset": "20", "limit": "50", "status": "active", "activity": "online"}


@pytest.mark.parametrize(
    ("kwargs", "body"),
    [
        (
            {
                "kind": "channel",
                "channel_ref": "@my_channel",
                "price_minor": 140,
                "budget_minor": 14000,
                "limit_total": 100,
                "audience": "premium",
                "topic": "games",
                "only_platforms": [P],
            },
            {
                "kind": "channel",
                "channel_ref": "@my_channel",
                "price_minor": 140,
                "budget_minor": 14000,
                "limit_total": 100,
                "audience": "premium",
                "topic": "games",
                "only_platforms": [P],
            },
        ),
        (
            {"kind": "channel", "channel_id": -1001, "price_minor": 100, "draft": True},
            {"kind": "channel", "channel_id": -1001, "price_minor": 100, "draft": True},
        ),
        (
            {
                "kind": "folder",
                "link": "https://t.me/addlist/abc",
                "channel_ref": "@one",
                "price_minor": 100,
                "budget_minor": 100,
                "limit_total": 1,
            },
            {
                "kind": "folder",
                "link": "https://t.me/addlist/abc",
                "channel_ref": "@one",
                "price_minor": 100,
                "budget_minor": 100,
                "limit_total": 1,
            },
        ),
        (
            {
                "kind": "bot",
                "bot_token": "1:" + "a" * 30,
                "bot_link": "https://t.me/my_bot?start=ad",
                "price_minor": 100,
                "budget_minor": 100,
                "limit_total": 1,
            },
            {
                "kind": "bot",
                "bot_token": "1:" + "a" * 30,
                "bot_link": "https://t.me/my_bot?start=ad",
                "price_minor": 100,
                "budget_minor": 100,
                "limit_total": 1,
            },
        ),
    ],
)
def test_campaign_kinds(kwargs: dict, body: dict) -> None:
    server = Server([recorded("campaign_create")])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        client.create_campaign(**kwargs)
    assert server.bodies[0] == body and server.last.headers["idempotency-key"].startswith("sdk-")


def test_advertiser_small_calls() -> None:
    server = Server(
        [
            recorded("campaign_edit"),
            httpx.Response(200, json={"link": "https://t.me/b?start=x"}),
            httpx.Response(200, json={}),
            recorded("transfer_recipient"),
        ]
    )
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        client.edit_campaign("c1", topic="games", price_minor=170, budget_minor=50_000, limit_total=300)
        assert client.set_campaign_link("c1", "https://t.me/b?start=x") == "https://t.me/b?start=x"
        assert client.set_campaign_link("c1") == ""
        client.transfer_recipient(" @someone ")
    assert server.bodies[0] == {"topic": "games", "price": 170, "budget": 50_000, "limit_total": 300} and server.bodies[
        2
    ] == {"link": ""}
    assert dict(server.requests[3].url.params) == {"recipient": "@someone"}
