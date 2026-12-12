"""Secrets in answers of the server never reach error.code, error.body, error messages, the exception chain,
redirect targets, tracebacks, pickles or logs.

A misconfigured proxy, a debugging backend or an attacker in front of Boostly may echo the key back. The SDK must not
pass it on to the places where errors usually end up: logs, error trackers, chat messages to an administrator.
"""

from __future__ import annotations

import logging
import pickle
import traceback
from typing import Any, Iterator, List

import httpx
import pytest

import boostly
from boostly import AsyncBoostly, Boostly, BoostlyAdvertiser, BoostlyFactory

from .conftest import ADV_KEY, BASE, FACTORY_KEY, KEY, Server, async_client, sync_client

BOT_TOKEN = "1234567890:AAH" + "s" * 32  # the shape of a Telegram bot token
OTHER_FACTORY_KEY = "blf_" + "Q" * 43
INIT_DATA = "query_id=AAE&user=%7B%22id%22%3A1%7D&auth_date=1&hash=" + "f" * 64

ALL_SECRETS = [KEY, ADV_KEY, FACTORY_KEY, BOT_TOKEN, OTHER_FACTORY_KEY, INIT_DATA]


def chain(error: BaseException) -> Iterator[BaseException]:
    seen: List[int] = []
    todo: List[BaseException] = [error]
    while todo:
        item = todo.pop()
        if id(item) in seen:
            continue
        seen.append(id(item))
        yield item
        todo += [x for x in (item.__cause__, item.__context__) if x is not None]


def everything_about(error: BaseException) -> str:
    """Every way an error is usually shown or stored."""
    parts = ["".join(traceback.format_exception(type(error), error, error.__traceback__))]
    for item in chain(error):
        parts += [str(item), repr(item), repr(getattr(item, "__dict__", {}))]
        request = getattr(item, "_request", None)
        if request is not None:
            parts.append(repr(dict(request.headers)))
        parts.append(repr(getattr(item, "args", ())))
    parts.append(repr(pickle.loads(pickle.dumps(error)).__dict__))
    parts.append(str(pickle.dumps(error)))
    return "\n".join(parts)


def assert_clean(text: str, *secrets: str) -> None:
    for secret in secrets or ALL_SECRETS:
        assert secret not in text, f"secret leaked: {secret[:8]}…"


ECHOED = [
    # the key as the error code
    lambda: httpx.Response(401, json={"error": {"code": KEY}}),
    # the key with its header name, inside the code
    lambda: httpx.Response(401, json={"error": {"code": "Bearer " + KEY}}),
    # the key in a message and in named fields
    lambda: httpx.Response(
        403,
        json={
            "error": {"code": "forbidden", "message": f"key {KEY} is blocked", "api_key": KEY},
            "authorization": "Bearer " + KEY,
            "debug": {"headers": {"Authorization": "Bearer " + KEY}, "token": BOT_TOKEN},
        },
    ),
    # validation fields that echo the input
    lambda: httpx.Response(
        422, json={"error": {"code": "invalid_request", "fields": [["body", KEY], ["header", BOT_TOKEN]]}}
    ),
    # other secrets the server may echo: a factory key, a bot token, a webhook secret
    lambda: httpx.Response(
        409,
        json={"error": {"code": "conflict", "factory_key": OTHER_FACTORY_KEY, "hint": f"token {BOT_TOKEN}"}},
    ),
    lambda: httpx.Response(500, json={"error": {"code": "internal", "webhook_secret": "whsec_live_abcdefgh12345678"}}),
    # a proxy error page with the key in it
    lambda: httpx.Response(502, text=f"<html>upstream rejected Authorization: Bearer {KEY}</html>"),
    # the key in a list at the top level
    lambda: httpx.Response(400, json=[KEY, {"key": KEY}]),
]


@pytest.mark.parametrize("answer", ECHOED)
def test_secrets_echoed_by_the_server_do_not_reach_the_error(
    answer: Any, caplog: pytest.LogCaptureFixture, no_sleep: List[float]
) -> None:
    caplog.set_level(logging.DEBUG)
    with sync_client(Boostly, Server([answer() for _ in range(3)])) as client:
        with pytest.raises(boostly.BoostlyAPIError) as caught:
            client.self_test()
    error = caught.value
    assert_clean(
        everything_about(error) + caplog.text, KEY, BOT_TOKEN, OTHER_FACTORY_KEY, "whsec_live_abcdefgh12345678"
    )
    assert error.code and error.code.replace("_", "").isalnum() and len(error.code) <= 64
    assert error.status == answer().status_code


def test_a_redacted_body_keeps_its_shape_and_harmless_values() -> None:
    body = {"error": {"code": "forbidden", "api_key": KEY, "retryable": False, "fields": [["body", "x"]]}, "n": 3}
    with sync_client(Boostly, Server([httpx.Response(403, json=body)])) as client:
        with pytest.raises(boostly.PermissionDeniedError) as caught:
            client.self_test()
    assert caught.value.code == "forbidden"
    assert caught.value.body == {
        "error": {"code": "forbidden", "api_key": "[redacted]", "retryable": False, "fields": [["body", "x"]]},
        "n": 3,
    }


def test_an_ordinary_error_code_is_kept() -> None:
    with sync_client(Boostly, Server([httpx.Response(409, json={"error": {"code": "webhook_not_set"}})])) as client:
        with pytest.raises(boostly.ConflictError) as caught:
            client.test_webhook()
    assert caught.value.code == "webhook_not_set" and "webhook_not_set" in str(caught.value)


def test_secrets_sent_in_the_request_are_not_echoed_back_either() -> None:
    # connect() sends a bot token; the server echoes it in its error.
    answer = httpx.Response(422, json={"error": {"code": "invalid_request", "input": BOT_TOKEN}})
    with sync_client(BoostlyFactory, Server([answer]), FACTORY_KEY) as factory:
        with pytest.raises(boostly.ValidationError) as caught:
            factory.connect(BOT_TOKEN, consent=True)
    assert_clean(everything_about(caught.value), BOT_TOKEN, FACTORY_KEY)


def test_init_data_echoed_by_the_server_is_removed() -> None:
    answer = httpx.Response(400, json={"error": {"code": "bad_init_data", "got": INIT_DATA}})
    with sync_client(Boostly, Server([answer])) as client:
        with pytest.raises(boostly.BadRequestError) as caught:
            client.tasks(5, init_data=INIT_DATA)
    assert_clean(everything_about(caught.value), INIT_DATA, KEY)


@pytest.mark.parametrize(
    "location",
    [
        f"https://user:{KEY}@evil.example/collect",
        f"https://evil.example/{KEY}/collect",
        f"https://evil.example/collect?key={KEY}#{KEY}",
        f"/relative/{KEY}",
    ],
)
def test_redirect_targets_do_not_carry_secrets(location: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    server = Server([httpx.Response(302, headers={"Location": location})])
    with sync_client(Boostly, server) as client:
        with pytest.raises(boostly.UnexpectedRedirectError) as caught:
            client.self_test()
    error = caught.value
    assert error.location and "user:" not in error.location
    assert_clean(everything_about(error) + caplog.text, KEY)
    assert len(server.requests) == 1  # and nothing was sent to the redirect target


@pytest.mark.parametrize(
    "failure",
    [
        lambda: httpx.ConnectError("refused"),
        lambda: httpx.ReadTimeout("slow"),
        lambda: httpx.RemoteProtocolError("dropped"),
        lambda: httpx.ConnectError(f"refused by proxy for Bearer {KEY}"),
    ],
)
def test_the_exception_chain_holds_no_request_and_no_key(failure: Any, no_sleep: List[float]) -> None:
    # httpx exceptions keep the request they failed on, Authorization header included. The SDK error must not
    # carry it in __cause__ or __context__, where error trackers and debuggers find it.
    with sync_client(Boostly, Server([failure() for _ in range(3)])) as client:
        with pytest.raises(boostly.BoostlyConnectionError) as caught:
            client.self_test()
    for item in chain(caught.value):
        request = getattr(item, "_request", None)
        assert request is None or "authorization" not in request.headers
    assert_clean(everything_about(caught.value), KEY)


async def test_async_errors_are_cleaned_too(no_sleep: List[float]) -> None:
    server = Server(
        [httpx.Response(401, json={"error": {"code": KEY, "api_key": KEY}})] + [httpx.ConnectError(KEY)] * 3
    )
    async with async_client(AsyncBoostly, server) as client:
        with pytest.raises(boostly.AuthenticationError) as first:
            await client.self_test()
        with pytest.raises(boostly.BoostlyConnectionError) as second:
            await client.self_test()
    assert_clean(everything_about(first.value) + everything_about(second.value), KEY)


def test_money_errors_are_cleaned_and_keep_their_idempotency_key(no_sleep: List[float]) -> None:
    body = {"error": {"code": "insufficient_funds", "account": ADV_KEY}}
    with sync_client(BoostlyAdvertiser, Server([httpx.Response(409, json=body)]), ADV_KEY) as client:
        with pytest.raises(boostly.InsufficientFundsError) as caught:
            client.transfer(3, 500, idempotency_key="order-12345")
    assert caught.value.idempotency_key == "order-12345" and caught.value.code == "insufficient_funds"
    assert_clean(everything_about(caught.value), ADV_KEY)


def test_redact_helpers() -> None:
    from boostly import _transport as t

    assert t.secret_name("X-Telegram-Init-Data") and t.secret_name("webhook_secret") and t.secret_name("api_key")
    assert not t.secret_name("idempotency_key") and not t.secret_name("code") and not t.secret_name("keyword")
    assert t.redact({"idempotency_key": "order-1", "n": None, "token": ""}) == {
        "idempotency_key": "order-1",
        "n": None,
        "token": "",
    }
    assert t.redact("https://x/a%2Fb%2Bc%3Dd123", ["a/b+c=d123"]) == "https://x/[redacted]"
    assert t.redact("Authorization: bearer abc.def", []) == "Authorization: [redacted]"
    assert t.safe_code("not_found") and not t.safe_code("Not Found") and not t.safe_code(KEY, [KEY])
    call = t.Call("POST", "/x", lambda v: v, json={"bot_token": BOT_TOKEN, "s": [{"secret": "whsec_123456"}]})
    assert set(t.call_secrets(KEY, call)) == {KEY, BOT_TOKEN, "whsec_123456"}
    assert BOT_TOKEN not in repr(call)


def test_an_httpx_error_with_another_constructor_is_replaced_too() -> None:
    from boostly import _transport as t

    request = httpx.Request("GET", BASE + "/x", headers={"Authorization": "Bearer " + KEY})
    response = httpx.Response(500, request=request)
    error = boostly.BoostlyConnectionError("network_error", "x")
    error.__cause__ = httpx.HTTPStatusError(f"failed with {KEY}", request=request, response=response)
    t.detach(error, (KEY,))
    assert type(error.__cause__) is Exception
    assert_clean(everything_about(error), KEY)
