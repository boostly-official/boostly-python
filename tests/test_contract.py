"""Contract tests: every public method against answers recorded from the real Boostly backend.

``fixtures/contract.json`` holds real answers of the Boostly server code, recorded on a local test database
with synthetic users (no production data). Each test checks both directions: the SDK sends the method, path and
body the API expects, and it reads the API's real answer into the typed model.
"""

from __future__ import annotations

import inspect
import re
from typing import Any, Callable, Dict, List, Optional, Tuple, Type

import httpx
import pytest

import boostly
from boostly import (
    AsyncBoostly,
    AsyncBoostlyAdvertiser,
    AsyncBoostlyFactory,
    Boostly,
    BoostlyAdvertiser,
    BoostlyFactory,
)

from .conftest import ADV_KEY, CONTRACT, FACTORY_KEY, KEY, Server, async_client, recorded, sync_client

TASK = CONTRACT["tasks"]["body"]["tasks"][0]["id"]
CAMPAIGN = CONTRACT["campaign"]["body"]["id"]
NEW_CAMPAIGN = CONTRACT["campaign_create"]["body"]["id"]
PLATFORM = CONTRACT["child_stats"]["body"]["id"]


def _path(name: str) -> str:
    return CONTRACT[name]["path"]


# (fixture, client, method, args, kwargs, sent body or None, check of the result)
Spec = Tuple[str, str, str, tuple, dict, Optional[dict], Callable[[Any], None]]


def _tasks(r: boostly.TaskList) -> None:
    assert isinstance(r, boostly.TaskList) and len(r) == 1 and r.tasks[0].id == TASK
    t = r.tasks[0]
    assert t.url.startswith("https://t.me/") and t.title == "Campaign" and t.paid and t.publisher_minor == 70
    assert t.source == "own" and t.currency == "USD" and isinstance(t.expires_at, int) and r.empty_reason is None
    assert list(r)[0] is t and r["tasks"][0]["id"] == TASK


def _incomplete(r: boostly.CheckResult) -> None:
    assert r.status == "incomplete" and not r.rewardable and r.credited is False


def _confirmed(r: boostly.CheckResult) -> None:
    assert r.status == "confirmed" and r.rewardable and r.payout == "held" and r.publisher_minor == 70
    assert isinstance(r.release_at, int) and boostly.rewardable(r)


def _batch(r: boostly.BatchCheckResult) -> None:
    assert r.confirmed_ids == [TASK] and r.unavailable_ids == ["f" * 32] and r.refresh_tasks
    assert [x.status for x in r.results] == ["confirmed", "not_found"] and r.results[1].refresh_tasks


def _gate(r: boostly.GateResult) -> None:
    assert r.access is False and r.tasks and r.text and not r.fail_open


def _gate_check(r: boostly.GateResult) -> None:
    assert r.access is False and list(r.results.values()) == ["incomplete"]


def _events(r: List[boostly.Event]) -> None:
    assert len(r) == 1 and r[0].sequence == 1 and r[0].type == "task.confirmed" and r[0].task_id == TASK
    assert boostly.rewardable(r[0])


def _self_test(r: boostly.SelfTest) -> None:
    assert 0 <= r.readiness <= 100 and {c.state for c in r.checks} <= {"ok", "warn", "fail", "skip"} and r.checks[0].id


def _stats(r: boostly.BotStats) -> None:
    assert r.id == PLATFORM and r.held_minor == 70 and r.earned_minor == 0 and r.own_confirmed == 1


def _balance(r: boostly.Balance) -> None:
    assert r.available_minor == 9000 and r.campaign_reserved_minor == 99900 and r.currency == "USD"


def _history(r: List[boostly.HistoryEntry]) -> None:
    assert [e.delta_minor for e in r] == [-1000, 10000] and r[0].kind == "campaign_reserve"


def _campaign(r: boostly.Campaign) -> None:
    assert r.id == CAMPAIGN and r.status == "active" and r.price_minor == 100 and r.budget_minor == 100000
    assert r.spent_minor == 100 and r.left_minor == 99900 and len(r.last_7_days) == 7 and r.today == 1
    assert r.last_7_days[-1].spent_minor == 100


def _meta(r: boostly.CampaignsMeta) -> None:
    assert [t.price_minor for t in r.price_tiers] == [100, 140, 170, 200, 300] and "channel" in r.kinds
    assert r.limit_max == 10_000_000 and r.min_price_minor == 1


def _bot(r: boostly.FactoryBot) -> None:
    assert r.bot_id == 25001 and r.username == "factory_25001_bot" and r.api_key is None


def _connect(r: boostly.ConnectResult) -> None:
    assert r.created and r.bot.status == "pending" and r.api_key and r.bot.max_tasks == 4
    assert r.api_key not in repr(r)


def _status(expected: str) -> Callable[[Any], None]:
    def check(r: boostly.Status) -> None:
        assert r.status == expected

    return check


def _is(value: Any) -> Callable[[Any], None]:
    def check(r: Any) -> None:
        assert r == value

    return check


SPECS: List[Spec] = [
    ("tasks", "p", "tasks", (7301,), {"language_code": "ru", "limit": 5}, None, _tasks),
    ("check_incomplete", "p", "check", (7301, TASK), {}, {"telegram_user_id": 7301}, _incomplete),
    ("check_confirmed", "p", "check", (7301, TASK), {}, {"telegram_user_id": 7301}, _confirmed),
    (
        "check_batch",
        "p",
        "check_many",
        (7301, [TASK, "f" * 32]),
        {},
        {"telegram_user_id": 7301, "task_ids": [TASK, "f" * 32]},
        _batch,
    ),
    ("gate", "p", "gate", (7306,), {}, None, _gate),
    ("gate_check", "p", "gate_check", (7306,), {}, {"telegram_user_id": 7306}, _gate_check),
    (
        "ads_show",
        "p",
        "show_ad",
        (7301,),
        {},
        {"telegram_user_id": 7301},
        lambda r: (r.shown is False and r.reason == "no_ad") or pytest.fail("unexpected result"),
    ),
    ("events", "p", "events", (0,), {}, None, _events),
    (
        "webhook_set",
        "p",
        "set_webhook",
        ("https://example.com/boostly-hook",),
        {},
        {"url": "https://example.com/boostly-hook"},
        lambda r: (
            (r.webhook_secret.startswith("whsec_") and r.webhook_secret not in repr(r))
            or pytest.fail("unexpected result")
        ),
    ),
    (
        "webhook_status",
        "p",
        "webhook_status",
        (),
        {},
        None,
        lambda r: (r.waiting == 0 and r.failures == 0 and r.webhook_url) or pytest.fail("unexpected result"),
    ),
    ("webhook_test", "p", "test_webhook", (), {}, None, lambda r: r.delivered or pytest.fail("unexpected result")),
    (
        "webhook_delete",
        "p",
        "delete_webhook",
        (),
        {},
        None,
        lambda r: (r.webhook_url is None) or pytest.fail("unexpected result"),
    ),
    ("self_test", "p", "self_test", (), {}, None, _self_test),
    ("child_stats", "p", "stats", (), {}, None, _stats),
    # advertiser
    ("balance", "a", "balance", (), {}, None, _balance),
    ("history", "a", "history", (), {}, None, _history),
    (
        "transfer_recipient",
        "a",
        "transfer_recipient",
        ("3",),
        {},
        None,
        lambda r: (r.telegram_id == 3 and r.available_minor == 9000) or pytest.fail("unexpected result"),
    ),
    (
        "transfer",
        "a",
        "transfer",
        (3, 5),
        {"idempotency_key": "contract-transfer-0001"},
        {"recipient_telegram_id": 3, "amount_minor": 5},
        lambda r: (r.amount_minor == 5 and r.journal_id == 5) or pytest.fail("unexpected result"),
    ),
    ("campaigns_meta", "a", "campaigns_meta", (), {}, None, _meta),
    ("campaigns", "a", "campaigns", (), {}, None, lambda r: (r[0].id == CAMPAIGN) or pytest.fail("unexpected result")),
    ("campaign", "a", "campaign", (CAMPAIGN,), {}, None, _campaign),
    (
        "campaign_create",
        "a",
        "create_campaign",
        (),
        {
            "kind": "link",
            "link": "https://example.com/landing",
            "title": "Contract",
            "price_minor": 100,
            "budget_minor": 1000,
            "limit_total": 10,
            "idempotency_key": "contract-campaign-0001",
        },
        {
            "kind": "link",
            "link": "https://example.com/landing",
            "title": "Contract",
            "price_minor": 100,
            "budget_minor": 1000,
            "limit_total": 10,
        },
        lambda r: (r.id == NEW_CAMPAIGN and r.status == "pending") or pytest.fail("unexpected result"),
    ),
    (
        "campaign_create_draft",
        "a",
        "create_campaign",
        (),
        {"kind": "link", "link": "https://example.com/draft", "price_minor": 100, "draft": True},
        {"kind": "link", "link": "https://example.com/draft", "price_minor": 100, "draft": True},
        lambda r: (r.status == "draft") or pytest.fail("unexpected result"),
    ),
    (
        "campaign_edit",
        "a",
        "edit_campaign",
        (NEW_CAMPAIGN,),
        {"title": "Contract 2"},
        {"title": "Contract 2"},
        _status("updated"),
    ),
    (
        "campaign_bots",
        "a",
        "set_campaign_bots",
        (NEW_CAMPAIGN, [PLATFORM]),
        {},
        {"only_platforms": [PLATFORM]},
        _is([PLATFORM]),
    ),
    ("campaign_delete", "a", "delete_campaign", (NEW_CAMPAIGN,), {}, None, _status("deleted")),
    ("campaign_spread", "a", "spread_campaign", (CAMPAIGN, 3), {}, {"days": 3}, _is(333)),
    (
        "campaign_fund",
        "a",
        "fund_campaign",
        (CAMPAIGN, 10),
        {"idempotency_key": "contract-fund-0001"},
        {"amount_minor": 10},
        lambda r: (r.budget_minor == 100010 and r.status == "active") or pytest.fail("unexpected result"),
    ),
    ("campaign_pause", "a", "set_campaign_state", (CAMPAIGN, "paused"), {}, {"status": "paused"}, _status("paused")),
    ("campaign_activate", "a", "set_campaign_state", (CAMPAIGN, "active"), {}, {"status": "active"}, _status("active")),
    ("campaign_close", "a", "set_campaign_state", (CAMPAIGN, "closed"), {}, {"status": "closed"}, _status("closed")),
    ("catalog", "a", "catalog", (), {}, None, _is([])),
    ("catalog_cart", "a", "set_catalog_cart", ([PLATFORM],), {}, {"platforms": [PLATFORM]}, _is([PLATFORM])),
    (
        "factory_key_status",
        "a",
        "factory_key_status",
        (),
        {},
        None,
        lambda r: (r.configured is False) or pytest.fail("unexpected result"),
    ),
    (
        "factory_key_issue",
        "a",
        "issue_factory_key",
        (),
        {},
        None,
        lambda r: (
            (r.factory_key.startswith("blf_") and r.factory_key not in repr(r)) or pytest.fail("unexpected result")
        ),
    ),
    ("factory_key_revoke", "a", "revoke_factory_key", (), {}, None, _is(None)),
    # factory
    (
        "factory_connect",
        "f",
        "connect",
        ("25001:" + "a" * 28,),
        {"consent": True, "max_tasks": 4},
        {"bot_token": "25001:" + "a" * 28, "consent": True, "max_tasks": 4},
        _connect,
    ),
    (
        "factory_connect_again",
        "f",
        "connect",
        ("25001:" + "a" * 28,),
        {"consent": True},
        None,
        lambda r: (r.created is False and r.api_key is None) or pytest.fail("unexpected result"),
    ),
    (
        "factory_bots",
        "f",
        "bots",
        (),
        {"limit": 20},
        None,
        lambda r: (r.total == 1 and r.bots[0].bot_id == 25001) or pytest.fail("unexpected result"),
    ),
    ("factory_bot", "f", "bot", (25001,), {}, None, _bot),
    (
        "factory_update",
        "f",
        "update",
        (25001,),
        {"max_tasks": 6, "is_active": True},
        {"max_tasks": 6, "is_active": True},
        lambda r: (r.bot_id == 25001) or pytest.fail("unexpected result"),
    ),
    (
        "factory_sources",
        "f",
        "bot_sources",
        (25001,),
        {},
        None,
        lambda r: (r[0].id == "flyer" and r[0].status == "off") or pytest.fail("unexpected result"),
    ),
    (
        "factory_stats",
        "f",
        "bot_stats",
        (25001,),
        {},
        None,
        lambda r: (r.bot_id == 25001) or pytest.fail("unexpected result"),
    ),
    ("factory_self_test", "f", "bot_self_test", (25001,), {}, None, _self_test),
    (
        "factory_rotate",
        "f",
        "rotate_key",
        (25001,),
        {},
        None,
        lambda r: (r.api_key and r.api_key not in repr(r)) or pytest.fail("unexpected result"),
    ),
]

ERRORS = [
    ("check_not_found", "p", "check", (7302, TASK), {}, boostly.NotFoundError, "not_found"),
    ("webhook_test_not_set", "p", "test_webhook", (), {}, boostly.ConflictError, "webhook_not_set"),
    ("unauthorized", "p", "tasks", (1,), {}, boostly.AuthenticationError, "unauthorized"),
    ("no_auth", "p", "self_test", (), {}, boostly.AuthenticationError, "unauthorized"),
    ("invalid_request", "p", "events", (), {}, boostly.ValidationError, "invalid_request"),
    ("unknown_route", "p", "self_test", (), {}, boostly.NotFoundError, "not_found"),
    ("method_not_allowed", "p", "self_test", (), {}, boostly.BoostlyAPIError, "method_not_allowed"),
    ("transfer_conflict", "a", "transfer", (3, 6), {}, boostly.IdempotencyConflictError, "idempotency_conflict"),
    ("transfer_insufficient", "a", "transfer", (3, 10**11), {}, boostly.InsufficientFundsError, "insufficient_funds"),
    ("transfer_no_key", "a", "transfer", (3, 5), {}, boostly.ValidationError, "invalid_request"),
    ("campaign_not_found", "a", "campaign", ("0" * 32,), {}, boostly.NotFoundError, "not_found"),
    (
        "campaign_create_conflict",
        "a",
        "create_campaign",
        (),
        {
            "kind": "link",
            "link": "https://example.com/other",
            "price_minor": 100,
            "budget_minor": 1000,
            "limit_total": 10,
        },
        boostly.IdempotencyConflictError,
        "idempotency_conflict",
    ),
    (
        "campaign_link_wrong_kind",
        "a",
        "set_campaign_link",
        (NEW_CAMPAIGN,),
        {},
        boostly.ConflictError,
        "invalid_campaign_status",
    ),
    (
        "factory_update_pending",
        "f",
        "update",
        (25001,),
        {"is_active": True},
        boostly.ConflictError,
        "invalid_platform_status",
    ),
    (
        "factory_source_unknown",
        "f",
        "set_bot_source",
        (25001, "nonexistent", False),
        {},
        boostly.ConflictError,
        "source_not_connected",
    ),
    ("factory_bot_missing", "f", "bot", (99999,), {}, boostly.NotFoundError, "not_found"),
    ("factory_revoked", "f", "bots", (), {}, boostly.AuthenticationError, "unauthorized"),
]

SYNC: Dict[str, Tuple[Type[Any], str]] = {
    "p": (Boostly, KEY),
    "f": (BoostlyFactory, FACTORY_KEY),
    "a": (BoostlyAdvertiser, ADV_KEY),
}
ASYNC: Dict[str, Tuple[Type[Any], str]] = {
    "p": (AsyncBoostly, KEY),
    "f": (AsyncBoostlyFactory, FACTORY_KEY),
    "a": (AsyncBoostlyAdvertiser, ADV_KEY),
}


def _check_request(server: Server, name: str, body: Optional[dict], key: str) -> None:
    sent = server.last
    assert (sent.method, sent.url.path) == (CONTRACT[name]["method"], _path(name).split("?")[0])
    assert sent.headers["authorization"] == "Bearer " + key
    if body is not None:
        assert server.bodies[-1] == body


def test_every_recorded_answer_is_covered() -> None:
    used = (
        {s[0] for s in SPECS}
        | {e[0] for e in ERRORS}
        | {"transfer_repeat", "campaign_create_repeat", "campaign_fund_repeat"}
    )
    assert set(CONTRACT) == used


@pytest.mark.parametrize("spec", SPECS, ids=[s[0] for s in SPECS])
def test_sync_method_matches_the_api(spec: Spec) -> None:
    name, kind, method, args, kwargs, body, check = spec
    server = Server([recorded(name)])
    cls, key = SYNC[kind]
    with sync_client(cls, server, key) as client:
        check(getattr(client, method)(*args, **kwargs))
    _check_request(server, name, body, key)


@pytest.mark.parametrize("spec", SPECS, ids=[s[0] for s in SPECS])
async def test_async_method_matches_the_api(spec: Spec) -> None:
    name, kind, method, args, kwargs, body, check = spec
    server = Server([recorded(name)])
    cls, key = ASYNC[kind]
    async with async_client(cls, server, key) as client:
        check(await getattr(client, method)(*args, **kwargs))
    _check_request(server, name, body, key)


@pytest.mark.parametrize("spec", ERRORS, ids=[e[0] for e in ERRORS])
def test_sync_errors_of_the_api(spec: tuple) -> None:
    name, kind, method, args, kwargs, error, code = spec
    cls, key = SYNC[kind]
    with sync_client(cls, Server([recorded(name)]), key) as client:
        with pytest.raises(error) as caught:
            getattr(client, method)(*args, **kwargs)
    assert caught.value.code == code and caught.value.status == CONTRACT[name]["status"]
    assert not caught.value.retryable


@pytest.mark.parametrize("spec", ERRORS, ids=[e[0] for e in ERRORS])
async def test_async_errors_of_the_api(spec: tuple) -> None:
    name, kind, method, args, kwargs, error, code = spec
    cls, key = ASYNC[kind]
    async with async_client(cls, Server([recorded(name)]), key) as client:
        with pytest.raises(error) as caught:
            await getattr(client, method)(*args, **kwargs)
    assert caught.value.code == code


def test_validation_error_names_the_field() -> None:
    with sync_client(Boostly, Server([recorded("invalid_request")])) as client:
        with pytest.raises(boostly.ValidationError) as caught:
            client.events(0)
    assert caught.value.fields == (("query", "telegram_user_id"),)


@pytest.mark.parametrize(
    ("method", "kwargs", "name"),
    [
        ("transfer", {"recipient_telegram_id": 3, "amount_minor": 5}, "transfer_repeat"),
        ("fund_campaign", {"campaign_id": CAMPAIGN, "amount_minor": 10}, "campaign_fund_repeat"),
    ],
)
def test_repeating_a_money_call_with_its_key_gets_the_first_result(method: str, kwargs: dict, name: str) -> None:
    """The documented recovery: the same Idempotency-Key returns the first result, money moves once."""
    server = Server([recorded(name.replace("_repeat", "")), recorded(name)])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        first = getattr(client, method)(**kwargs, idempotency_key="contract-key-0001")
        again = getattr(client, method)(**kwargs, idempotency_key="contract-key-0001")
    assert first == again
    assert [r.headers["idempotency-key"] for r in server.requests] == ["contract-key-0001"] * 2


def test_campaign_repeat_with_the_same_key_returns_the_same_campaign() -> None:
    server = Server([recorded("campaign_create"), recorded("campaign_create_repeat")])
    args = {
        "kind": "link",
        "link": "https://example.com/landing",
        "price_minor": 100,
        "budget_minor": 1000,
        "limit_total": 10,
        "idempotency_key": "contract-campaign-0001",
    }
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        assert client.create_campaign(**args).id == client.create_campaign(**args).id == NEW_CAMPAIGN


def _public(cls: type) -> Dict[str, inspect.Signature]:
    return {
        name: inspect.signature(getattr(cls, name))
        for name in dir(cls)
        if not name.startswith("_") and callable(getattr(cls, name))
    }


@pytest.mark.parametrize(
    ("sync_cls", "async_cls"),
    [(Boostly, AsyncBoostly), (BoostlyFactory, AsyncBoostlyFactory), (BoostlyAdvertiser, AsyncBoostlyAdvertiser)],
)
def test_sync_and_async_clients_have_the_same_methods(sync_cls: type, async_cls: type) -> None:
    sync_methods, async_methods = _public(sync_cls), _public(async_cls)
    assert set(sync_methods) == set(async_methods)
    for name, signature in sync_methods.items():
        other = async_methods[name]
        assert list(signature.parameters) == list(other.parameters), name
        if name in ("rewardable", "verify_webhook", "parse_webhook"):
            continue
        assert inspect.iscoroutinefunction(getattr(async_cls, name)) or inspect.isasyncgenfunction(
            getattr(async_cls, name)
        ), name


def test_every_documented_route_has_a_method() -> None:
    """The public API has 45 operations (OpenAPI tags «API площадки», «Фабрика ботов», «API рекламодателя»)."""
    count = sum(len(_public(c)) for c in (Boostly, BoostlyFactory, BoostlyAdvertiser))
    helpers = {"close", "rewardable", "verify_webhook", "parse_webhook", "iter_events", "iter_bots", "check_many"}
    routes = count - sum(1 for c in (Boostly, BoostlyFactory, BoostlyAdvertiser) for n in _public(c) if n in helpers)
    assert routes + 1 == 45  # check_many is POST /v1/tasks/check


# Every method of the SDK and the one route it calls: a renamed method or a wrong path fails here, not only a count.
ROUTE_OF = {
    "Boostly": {
        "tasks": ("GET", "/v1/tasks", lambda c: c.tasks(1)),
        "sandbox_run": ("POST", "/v1/sandbox/run", lambda c: c.sandbox_run()),
        "webhook_history": ("GET", "/v1/webhook/history", lambda c: c.webhook_history()),
        "webhook_replay": ("POST", "/v1/webhook/replay/5", lambda c: c.webhook_replay(5)),
        "check": ("POST", "/v1/tasks/t1/check", lambda c: c.check(1, "t1")),
        "check_many": ("POST", "/v1/tasks/check", lambda c: c.check_many(1, ["t1"])),
        "gate": ("GET", "/v1/gate", lambda c: c.gate(1, fail_open=False)),
        "gate_check": ("POST", "/v1/gate/check", lambda c: c.gate_check(1)),
        "show_ad": ("POST", "/v1/ads/show", lambda c: c.show_ad(1)),
        "events": ("GET", "/v1/events", lambda c: c.events()),
        "iter_events": ("GET", "/v1/events", lambda c: list(c.iter_events())),
        "set_webhook": ("PUT", "/v1/webhook", lambda c: c.set_webhook("https://bot.example/hook")),
        "webhook_status": ("GET", "/v1/webhook", lambda c: c.webhook_status()),
        "delete_webhook": ("DELETE", "/v1/webhook", lambda c: c.delete_webhook()),
        "test_webhook": ("POST", "/v1/webhook/test", lambda c: c.test_webhook()),
        "self_test": ("GET", "/v1/self-test", lambda c: c.self_test()),
        "stats": ("GET", "/v1/factory/child/stats", lambda c: c.stats()),
    },
    "BoostlyFactory": {
        "bots": ("GET", "/v1/factory/bots", lambda c: c.bots()),
        "iter_bots": ("GET", "/v1/factory/bots", lambda c: list(c.iter_bots())),
        "connect": ("POST", "/v1/factory/bots", lambda c: c.connect("1:" + "A" * 35, consent=True)),
        "bot": ("GET", "/v1/factory/bots/5", lambda c: c.bot(5)),
        "update": ("PATCH", "/v1/factory/bots/5", lambda c: c.update(5, is_active=True)),
        "bot_sources": ("GET", "/v1/factory/bots/5/sources", lambda c: c.bot_sources(5)),
        "set_bot_source": ("PATCH", "/v1/factory/bots/5/sources/flyer", lambda c: c.set_bot_source(5, "flyer", True)),
        "bot_stats": ("GET", "/v1/factory/bots/5/stats", lambda c: c.bot_stats(5)),
        "bot_self_test": ("GET", "/v1/factory/bots/5/self-test", lambda c: c.bot_self_test(5)),
        "rotate_key": ("POST", "/v1/factory/bots/5/api-key", lambda c: c.rotate_key(5)),
    },
    "BoostlyAdvertiser": {
        "balance": ("GET", "/balance", lambda c: c.balance()),
        "history": ("GET", "/history", lambda c: c.history()),
        "transfer_recipient": ("GET", "/balance/transfer-recipient", lambda c: c.transfer_recipient("@someone")),
        "transfer": ("POST", "/balance/transfers", lambda c: c.transfer(7, 100, idempotency_key="k" * 16)),
        "campaigns_meta": ("GET", "/campaigns/meta", lambda c: c.campaigns_meta()),
        "campaigns": ("GET", "/campaigns", lambda c: c.campaigns()),
        "campaign": ("GET", "/campaigns/c1", lambda c: c.campaign("c1")),
        "create_campaign": (
            "POST",
            "/campaigns",
            lambda c: c.create_campaign(
                kind="link", link="https://example.com/x", price_minor=100, budget_minor=1000, limit_total=10
            ),
        ),
        "edit_campaign": ("PATCH", "/campaigns/c1", lambda c: c.edit_campaign("c1", title="New")),
        "delete_campaign": ("DELETE", "/campaigns/c1", lambda c: c.delete_campaign("c1")),
        "set_campaign_bots": ("POST", "/campaigns/c1/bots", lambda c: c.set_campaign_bots("c1", ["a" * 32])),
        "spread_campaign": ("POST", "/campaigns/c1/spread", lambda c: c.spread_campaign("c1", 3)),
        "fund_campaign": ("POST", "/campaigns/c1/fund", lambda c: c.fund_campaign("c1", 100, idempotency_key="k" * 16)),
        "set_campaign_link": ("POST", "/campaigns/c1/link", lambda c: c.set_campaign_link("c1")),
        "set_campaign_state": ("POST", "/campaigns/c1/state", lambda c: c.set_campaign_state("c1", "paused")),
        "catalog": ("GET", "/catalog", lambda c: c.catalog()),
        "set_catalog_cart": ("POST", "/catalog/cart", lambda c: c.set_catalog_cart(["a" * 32])),
        "factory_key_status": ("GET", "/factory/key", lambda c: c.factory_key_status()),
        "issue_factory_key": ("POST", "/factory/key", lambda c: c.issue_factory_key()),
        "revoke_factory_key": ("DELETE", "/factory/key", lambda c: c.revoke_factory_key()),
    },
}
NOT_ROUTES = {"close", "rewardable", "verify_webhook", "parse_webhook"}


@pytest.mark.parametrize("cls", [Boostly, BoostlyFactory, BoostlyAdvertiser], ids=lambda c: c.__name__)
def test_every_method_calls_its_own_route(cls: type) -> None:
    table = ROUTE_OF[cls.__name__]
    assert set(_public(cls)) - NOT_ROUTES == set(table)  # a new or renamed method must be added to the table
    for name, (verb, path, call) in table.items():
        server = Server(lambda request: httpx.Response(418, json={"error": {"code": "teapot"}}))
        client = sync_client(cls, server, retry=False)
        try:
            call(client)
        except boostly.BoostlyError:
            pass
        finally:
            client.close()
        assert server.requests, name
        request = server.requests[0]
        assert (request.method, request.url.path) == (verb, path), name


def test_the_route_table_covers_the_45_public_operations() -> None:
    operations = {
        (verb, re.sub(r"/(t1|5|c1|flyer)(?=/|$)", "/{}", path))
        for table in ROUTE_OF.values()
        for verb, path, _ in table.values()
    }
    assert len(operations) == 45
