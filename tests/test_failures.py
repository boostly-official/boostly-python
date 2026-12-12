"""Network failures, broken answers, HTTP statuses and retries — sync and async."""

from __future__ import annotations

import logging
import pickle
import socket
import ssl
from typing import Any, List

import httpx
import pytest

import boostly
from boostly import AsyncBoostly, AsyncBoostlyAdvertiser, Boostly, BoostlyAdvertiser
from boostly import _transport as t

from .conftest import ADV_KEY, CONTRACT, KEY, Server, async_client, recorded, sync_client


def ok() -> httpx.Response:
    return httpx.Response(200, json={"readiness": 100, "checks": []})


TASK = CONTRACT["tasks"]["body"]["tasks"][0]["id"]


def connect_error(cause: BaseException | None = None) -> httpx.ConnectError:
    error = httpx.ConnectError("failed")
    if cause is not None:
        error.__cause__ = cause
    return error


# ── network ──────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("failure", "error", "code", "retryable"),
    [
        (connect_error(), boostly.BoostlyConnectionError, "network_error", True),
        (
            connect_error(socket.gaierror(-2, "Name or service not known")),
            boostly.BoostlyConnectionError,
            "dns_error",
            True,
        ),
        (
            connect_error(ssl.SSLCertVerificationError("certificate verify failed")),
            boostly.BoostlyConnectionError,
            "tls_error",
            False,
        ),
        (connect_error(ssl.SSLError("handshake failure")), boostly.BoostlyConnectionError, "tls_error", True),
        (httpx.ConnectTimeout("slow"), boostly.BoostlyTimeoutError, "timeout", True),
        (httpx.ReadTimeout("slow"), boostly.BoostlyTimeoutError, "timeout", True),
        (httpx.PoolTimeout("full"), boostly.BoostlyTimeoutError, "timeout", True),
        (httpx.RemoteProtocolError("server disconnected"), boostly.BoostlyConnectionError, "network_error", True),
        (httpx.ReadError("reset"), boostly.BoostlyConnectionError, "network_error", True),
        (httpx.UnsupportedProtocol("ftp"), boostly.BoostlyConnectionError, "network_error", False),
    ],
)
def test_network_failures_become_sdk_errors(
    failure: Exception, error: type, code: str, retryable: bool, no_sleep: List[float]
) -> None:
    server = Server(lambda request: (_ for _ in ()).throw(failure))
    with sync_client(Boostly, server) as client, pytest.raises(error) as caught:
        client.self_test()
    assert caught.value.code == code and caught.value.retryable is retryable and caught.value.status is None
    assert len(server.requests) == (3 if retryable else 1)  # a safe GET is retried; a bad certificate is not


def test_connection_failure_is_retried_then_succeeds(no_sleep: List[float]) -> None:
    server = Server([httpx.ConnectError("down"), httpx.ReadTimeout("slow"), ok()])
    with sync_client(Boostly, server) as client:
        assert client.self_test().readiness == 100
    assert len(server.requests) == 3 and len(no_sleep) == 2


# ── money is never sent twice by the SDK ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("refused"),  # never sent: still not repeated by the SDK
        httpx.ConnectTimeout("slow connect"),
        httpx.PoolTimeout("pool full"),
        httpx.ReadTimeout("no answer"),
        httpx.RemoteProtocolError("dropped"),
        httpx.WriteTimeout("half sent"),
        httpx.Response(503, json={"error": {"code": "storage_unavailable", "retryable": True}}),
        httpx.Response(502, text="<html>Bad gateway</html>"),
        httpx.Response(429, json={"error": {"code": "rate_limited"}}, headers={"Retry-After": "1"}),
    ],
)
@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.transfer(3, 500),
        lambda c: c.fund_campaign("c" * 32, 500),
        lambda c: c.create_campaign(
            kind="link", link="https://example.com/x", price_minor=100, budget_minor=1000, limit_total=10
        ),
        lambda c: c.set_campaign_state("c" * 32, "closed"),
        lambda c: c.issue_factory_key(),
        lambda c: c.delete_campaign("c" * 32),
    ],
)
def test_money_and_create_operations_are_never_repeated_automatically(
    failure: Any, call: Any, no_sleep: List[float]
) -> None:
    server = Server([failure, recorded("transfer")])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client, pytest.raises(boostly.BoostlyError) as caught:
        call(client)
    assert len(server.requests) == 1 and no_sleep == []
    assert caught.value.retryable  # the caller may repeat: with the same idempotency key for money


@pytest.mark.parametrize("call", [lambda c: c.transfer(3, 500), lambda c: c.fund_campaign("c" * 32, 500)])
def test_money_operation_is_not_retried_even_when_the_connection_never_opened(call: Any, no_sleep: List[float]) -> None:
    """No automatic repeat of a money operation at all. The caller repeats it with the key from the error."""
    answer = recorded("transfer") if call(_Probe()) == "transfer" else recorded("campaign_fund")
    server = Server([httpx.ConnectError("refused"), answer])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        with pytest.raises(boostly.BoostlyConnectionError) as caught:
            call(client)
        assert len(server.requests) == 1 and no_sleep == []
        assert caught.value.sent is False and caught.value.retryable
        key = caught.value.idempotency_key
        assert key and key.startswith("sdk-")
        if call(_Probe()) == "transfer":
            client.transfer(3, 500, idempotency_key=key)
        else:
            client.fund_campaign("c" * 32, 500, idempotency_key=key)
    assert [r.headers["idempotency-key"] for r in server.requests] == [key, key]


UNSAFE_CALLS = [
    ("p", lambda c: c.show_ad(5)),
    ("p", lambda c: c.set_webhook("https://bot.example/hook")),
    ("p", lambda c: c.test_webhook()),
    ("f", lambda c: c.connect("1:" + "a" * 30, consent=True)),
    ("f", lambda c: c.rotate_key(25001)),
    ("a", lambda c: c.transfer(3, 500)),
    ("a", lambda c: c.fund_campaign("c" * 32, 500)),
    (
        "a",
        lambda c: c.create_campaign(
            kind="link", link="https://example.com/x", price_minor=100, budget_minor=1000, limit_total=10
        ),
    ),
    ("a", lambda c: c.delete_campaign("c" * 32)),
    ("a", lambda c: c.set_campaign_state("c" * 32, "closed")),
    ("a", lambda c: c.issue_factory_key()),
]
CLIENTS = {
    "p": (Boostly, AsyncBoostly, "test_platform_key_0000000000000000000000"),
    "f": (boostly.BoostlyFactory, boostly.AsyncBoostlyFactory, "blf_test_factory_key_00000000000000000000"),
    "a": (BoostlyAdvertiser, AsyncBoostlyAdvertiser, ADV_KEY),
}


@pytest.mark.parametrize(("kind", "call"), UNSAFE_CALLS)
@pytest.mark.parametrize("failure", [lambda: httpx.ConnectError("refused"), lambda: httpx.PoolTimeout("full")])
def test_no_state_changing_call_is_repeated_automatically(
    kind: str, call: Any, failure: Any, no_sleep: List[float]
) -> None:
    sync_cls, _, key = CLIENTS[kind]
    server = Server([failure(), failure()])
    with sync_client(sync_cls, server, key, retry=boostly.RetryPolicy(max_attempts=10)) as client:
        with pytest.raises(boostly.BoostlyConnectionError) as caught:
            call(client)
    assert caught.value.sent is False
    assert len(server.requests) == 1 and no_sleep == []


@pytest.mark.parametrize(("kind", "call"), UNSAFE_CALLS)
async def test_no_state_changing_call_is_repeated_automatically_async(
    kind: str, call: Any, no_sleep: List[float]
) -> None:
    _, async_cls, key = CLIENTS[kind]
    server = Server([httpx.ConnectError("refused"), httpx.ConnectError("refused")])
    async with async_client(async_cls, server, key, retry=boostly.RetryPolicy(max_attempts=10)) as client:
        with pytest.raises(boostly.BoostlyConnectionError):
            await call(client)
    assert len(server.requests) == 1 and no_sleep == []


def test_safe_calls_are_still_repeated_after_a_connection_error(no_sleep: List[float]) -> None:
    server = Server([httpx.ConnectError("refused"), httpx.ConnectTimeout("slow"), ok()])
    with sync_client(Boostly, server) as client:
        assert client.self_test().readiness == 100
    assert len(server.requests) == 3 and len(no_sleep) == 2


class _Probe:
    def transfer(self, *a: Any) -> str:
        return "transfer"

    def fund_campaign(self, *a: Any) -> str:
        return "fund"


def test_money_error_carries_the_key_to_repeat_safely(no_sleep: List[float]) -> None:
    server = Server([httpx.ReadTimeout("lost"), recorded("transfer_repeat")])
    with sync_client(BoostlyAdvertiser, server, ADV_KEY) as client:
        with pytest.raises(boostly.BoostlyTimeoutError) as caught:
            client.transfer(3, 5)
        key = caught.value.idempotency_key
        assert key and caught.value.sent is None
        assert client.transfer(3, 5, idempotency_key=key).amount_minor == 5
    assert [r.headers["idempotency-key"] for r in server.requests] == [key, key]


def test_ad_show_and_connect_are_not_repeated(no_sleep: List[float]) -> None:
    server = Server([httpx.Response(503) for _ in range(3)])
    with sync_client(Boostly, server) as client, pytest.raises(boostly.ServerError):
        client.show_ad(5)
    with (
        sync_client(boostly.BoostlyFactory, server, "blf_test_key_000000000000") as factory,
        pytest.raises(boostly.ServerError),
    ):
        factory.connect("1:" + "a" * 30, consent=True)
    with (
        sync_client(boostly.BoostlyFactory, server, "blf_test_key_000000000000") as factory,
        pytest.raises(boostly.ServerError),
    ):
        factory.rotate_key(25001)
    assert len(server.requests) == 3


# ── statuses ─────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "body", "error", "code", "retryable"),
    [
        (400, {"error": {"code": "bad"}}, boostly.BadRequestError, "bad", False),
        (401, {"error": {"code": "unauthorized"}}, boostly.AuthenticationError, "unauthorized", False),
        (
            403,
            {"error": {"code": "direct_access_forbidden"}},
            boostly.PermissionDeniedError,
            "direct_access_forbidden",
            False,
        ),
        (404, {"detail": "Not Found"}, boostly.NotFoundError, "not_found", False),
        (405, {"detail": "Method Not Allowed"}, boostly.BoostlyAPIError, "method_not_allowed", False),
        (408, None, boostly.BoostlyAPIError, "http_408", True),
        (409, {"error": {"code": "insufficient_funds"}}, boostly.InsufficientFundsError, "insufficient_funds", False),
        (409, {"error": {"code": "task_expired"}}, boostly.ConflictError, "task_expired", False),
        (410, {"error": {"code": "gone"}}, boostly.BoostlyAPIError, "gone", False),
        (
            422,
            {"error": {"code": "invalid_request", "fields": [["body", "x"], "junk"]}},
            boostly.ValidationError,
            "invalid_request",
            False,
        ),
        (429, {"error": {"code": "busy"}}, boostly.RateLimitError, "busy", True),
        (500, None, boostly.ServerError, "http_500", True),
        (
            503,
            {"error": {"code": "telegram_temporarily_unavailable", "retryable": True}},
            boostly.ServerError,
            "telegram_temporarily_unavailable",
            True,
        ),
        (503, {"error": {"code": "maintenance", "retryable": False}}, boostly.ServerError, "maintenance", False),
        (522, "<html>Cloudflare</html>", boostly.ServerError, "http_522", True),
        (418, ["unexpected"], boostly.BoostlyAPIError, "http_418", False),
        (409, {"error": "plain text"}, boostly.ConflictError, "http_409", False),
    ],
)
def test_http_statuses(status: int, body: Any, error: type, code: str, retryable: bool) -> None:
    response = (
        httpx.Response(status, text=body)
        if isinstance(body, str)
        else httpx.Response(status)
        if body is None
        else httpx.Response(status, json=body)
    )
    with sync_client(Boostly, Server([response]), retry=False) as client, pytest.raises(error) as caught:
        client.check(5, "abc")
    assert (caught.value.code, caught.value.status, caught.value.retryable) == (code, status, retryable)
    assert caught.value.method == "POST" and caught.value.path == "/v1/tasks/abc/check"
    if error is boostly.ValidationError:
        assert caught.value.fields == (("body", "x"),)


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504, 520, 524])
def test_safe_requests_are_retried_on_temporary_statuses(status: int, no_sleep: List[float]) -> None:
    server = Server([httpx.Response(status), httpx.Response(status), ok()])
    with sync_client(Boostly, server) as client:
        assert client.self_test().readiness == 100
    assert len(server.requests) == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422])
def test_refusals_are_not_retried(status: int, no_sleep: List[float]) -> None:
    server = Server([httpx.Response(status, json={"error": {"code": "x"}})] * 3)
    with sync_client(Boostly, server) as client, pytest.raises(boostly.BoostlyAPIError):
        client.self_test()
    assert len(server.requests) == 1


def test_retries_stop_after_max_attempts_with_growing_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: List[float] = []
    monkeypatch.setattr("boostly._sync.time.sleep", waits.append)
    policy = boostly.RetryPolicy(max_attempts=4, backoff=0.5, max_backoff=1.5, jitter=False)
    server = Server([httpx.Response(503)] * 4)
    with sync_client(Boostly, server, retry=policy) as client, pytest.raises(boostly.ServerError):
        client.self_test()
    assert waits == [0.5, 1.0, 1.5] and len(server.requests) == 4


def test_retry_after_is_honoured_and_a_long_one_is_left_to_the_caller(no_sleep: List[float]) -> None:
    server = Server([httpx.Response(429, headers={"Retry-After": "2"}), ok()])
    with sync_client(Boostly, server) as client:
        client.self_test()
    assert no_sleep == [2.0]
    server = Server([httpx.Response(429, json={"error": {"code": "rate_limited"}}, headers={"Retry-After": "600"})])
    with sync_client(Boostly, server) as client, pytest.raises(boostly.RateLimitError) as caught:
        client.self_test()
    assert caught.value.retry_after == 600 and len(server.requests) == 1 and no_sleep == [2.0]


def test_retry_after_formats() -> None:
    assert t.retry_after({"retry-after": "7"}) == 7
    assert t.retry_after({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}, now=1445412470) == 10
    assert t.retry_after({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}, now=1445412490) == 0
    assert t.retry_after({"retry-after": "soon"}) is None
    assert t.retry_after({"retry-after": "Wed, 21 Oct 2015 07:28:00"}) is None  # no zone
    assert t.retry_after({}) is None
    assert t.retry_after({"retry-after": "999999999"}) == 86400


def test_retry_policy_validation_and_jitter() -> None:
    for bad in (
        {"max_attempts": 0},
        {"max_attempts": 11},
        {"max_attempts": True},
        {"backoff": -1},
        {"max_backoff": float("nan")},
        {"max_retry_after": "1"},
    ):
        with pytest.raises(ValueError):
            boostly.RetryPolicy(**bad)
    policy = boostly.RetryPolicy(backoff=1, max_backoff=8)
    assert all(0.5 <= policy.delay(1) <= 1 for _ in range(50))
    assert all(4 <= policy.delay(4) <= 8 for _ in range(50))
    assert boostly.RetryPolicy(max_retry_after=5).delay(1, retry_after=100) == 5
    assert t.make_retry(None) == boostly.RetryPolicy() and t.make_retry(False) is boostly.NO_RETRY
    assert t.make_retry(5).max_attempts == 5
    with pytest.raises(TypeError):
        t.make_retry("3")  # type: ignore[arg-type]


# ── broken answers ───────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(200, text="<html>maintenance</html>"), "invalid_json"),
        (httpx.Response(200, text='{"readiness": 1'), "invalid_json"),
        (httpx.Response(200), "empty_response"),
        (httpx.Response(204), "empty_response"),
        (httpx.Response(200, json=None), "empty_response"),
        (httpx.Response(200, json=[1, 2]), "invalid_response"),
        (httpx.Response(200, json={"checks": []}), "invalid_response"),
        (httpx.Response(200, json={"readiness": "100", "checks": []}), "invalid_response"),
        (httpx.Response(200, json={"readiness": 1.5, "checks": []}), "invalid_response"),
        (httpx.Response(200, json={"readiness": True, "checks": []}), "invalid_response"),
        (httpx.Response(200, json={"readiness": 1, "checks": [{"id": 5, "state": "ok"}]}), "invalid_response"),
        (httpx.Response(200, json={"readiness": 1, "checks": "none"}), "invalid_response"),
    ],
)
def test_unexpected_answers_raise_a_clear_error(response: httpx.Response, code: str) -> None:
    with sync_client(Boostly, Server([response])) as client, pytest.raises(boostly.UnexpectedResponseError) as caught:
        client.self_test()
    assert caught.value.code == code and not caught.value.retryable and caught.value.path == "/v1/self-test"


def test_huge_answers_are_refused_without_reading_them_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t, "MAX_RESPONSE_BYTES", 1000)
    big = httpx.Response(200, content=b'{"x": "' + b"a" * 5000 + b'"}')
    streamed = httpx.Response(200, content=iter([b"a" * 600, b"a" * 600]))
    with sync_client(Boostly, Server([big, streamed])) as client:
        for _ in range(2):
            with pytest.raises(boostly.UnexpectedResponseError) as caught:
                client.self_test()
            assert caught.value.code == "response_too_large"


def test_failure_while_reading_the_body(no_sleep: List[float]) -> None:
    class Broken(httpx.SyncByteStream):
        def __iter__(self) -> Any:
            yield b'{"readi'
            raise httpx.ReadError("reset")

    server = Server(lambda request: httpx.Response(200, stream=Broken()))
    with sync_client(Boostly, server) as client, pytest.raises(boostly.BoostlyConnectionError):
        client.self_test()
    assert len(server.requests) == 3


def test_a_bad_content_length_is_ignored() -> None:
    response = httpx.Response(200, json={"readiness": 5, "checks": []})
    response.headers["content-length"] = "junk"
    with sync_client(Boostly, Server([response])) as client:
        assert client.self_test().readiness == 5


def test_redirects_are_never_followed_and_the_key_stays_home() -> None:
    server = Server([httpx.Response(302, headers={"Location": "https://evil.example/steal?k=1#x"})])
    with sync_client(Boostly, server) as client, pytest.raises(boostly.UnexpectedRedirectError) as caught:
        client.self_test()
    assert len(server.requests) == 1 and caught.value.location == "https://evil.example/steal"
    assert not caught.value.retryable
    with (
        sync_client(Boostly, Server([httpx.Response(301)])) as client,
        pytest.raises(boostly.UnexpectedRedirectError) as c,
    ):
        client.self_test()
    assert c.value.location is None
    # A Location httpx cannot even parse is reported as a failed exchange; nothing is sent anywhere else.
    server = Server(lambda request: httpx.Response(307, headers={"Location": "http://[::1"}))
    with sync_client(Boostly, server, retry=False) as client, pytest.raises(boostly.BoostlyConnectionError):
        client.self_test()
    assert {r.url.host for r in server.requests} == {"api.boostly.test"}


def test_redirects_are_not_followed_even_by_a_client_that_would() -> None:
    server = Server([httpx.Response(301, headers={"Location": "https://other.example/"}), ok()])
    http = httpx.Client(transport=httpx.MockTransport(server), follow_redirects=True)
    with Boostly("k" * 20, base_url="https://api.boostly.test", http_client=http) as client:
        with pytest.raises(boostly.UnexpectedRedirectError):
            client.self_test()
    assert len(server.requests) == 1


def test_gate_lets_the_user_through_when_boostly_cannot_answer(no_sleep: List[float]) -> None:
    for failure in (httpx.ConnectError("down"), httpx.ReadTimeout("slow"), httpx.Response(429), httpx.Response(503)):
        server = Server([failure])
        with sync_client(Boostly, server) as client:
            result = client.gate(5)
        assert result.access and result.fail_open and result.tasks == [] and len(server.requests) == 1
        assert result["fail_open"] is True
    with (
        sync_client(Boostly, Server([httpx.ConnectError("down")])) as client,
        pytest.raises(boostly.BoostlyConnectionError),
    ):
        client.gate(5, fail_open=False)
    assert no_sleep == []


GATE_ERRORS = [
    (lambda: httpx.Response(401, json={"error": {"code": "unauthorized"}}), boostly.AuthenticationError),
    (lambda: httpx.Response(403, json={"error": {"code": "forbidden"}}), boostly.PermissionDeniedError),
    (lambda: httpx.Response(404, json={"detail": "Not Found"}), boostly.NotFoundError),
    (lambda: httpx.Response(409, json={"error": {"code": "platform_not_active"}}), boostly.ConflictError),
    (lambda: httpx.Response(422, json={"error": {"code": "invalid_request"}}), boostly.ValidationError),
    (lambda: httpx.Response(400, json={"error": {"code": "bad_request"}}), boostly.BadRequestError),
    (lambda: httpx.Response(200, text="<html>proxy page</html>"), boostly.UnexpectedResponseError),
    (lambda: httpx.Response(200, json={"tasks": "not a list"}), boostly.UnexpectedResponseError),
    (lambda: httpx.Response(302, headers={"Location": "https://other.example/"}), boostly.UnexpectedRedirectError),
]


@pytest.mark.parametrize(("answer", "error"), GATE_ERRORS)
def test_gate_lets_the_user_through_on_any_error_of_boostly(
    answer: Any, error: type, caplog: pytest.LogCaptureFixture
) -> None:
    # The API docs for GET /v1/gate: keep access on any error, 429 or timeout, so the bot stays usable.
    with caplog.at_level(logging.WARNING, logger="boostly"), sync_client(Boostly, Server([answer()])) as client:
        result = client.gate(5)
    assert result.access and result.fail_open and result.tasks == []
    # A wrong key or an unexpected answer must still be visible: it is logged, without the key.
    warnings = [r for r in caplog.records if r.name == "boostly" and r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "/v1/gate" in warnings[0].getMessage()
    assert KEY not in caplog.text
    with sync_client(Boostly, Server([answer()])) as client, pytest.raises(error):
        client.gate(5, fail_open=False)


@pytest.mark.parametrize(("answer", "error"), GATE_ERRORS)
async def test_async_gate_lets_the_user_through_on_any_error_of_boostly(answer: Any, error: type) -> None:
    async with async_client(AsyncBoostly, Server([answer()])) as client:
        result = await client.gate(5)
    assert result.access and result.fail_open
    async with async_client(AsyncBoostly, Server([answer()])) as client:
        with pytest.raises(error):
            await client.gate(5, fail_open=False)


def test_gate_still_raises_on_wrong_arguments() -> None:
    # A bug in the calling code is not an error of Boostly: it is not hidden.
    with sync_client(Boostly, Server([])) as client, pytest.raises(TypeError):
        client.gate("5")  # type: ignore[arg-type]


def test_errors_survive_pickling() -> None:
    error = boostly.InsufficientFundsError(
        "insufficient_funds",
        status=409,
        method="POST",
        path="/balance/transfers",
        idempotency_key="sdk-1",
        body={"error": {}},
    )
    copy = pickle.loads(pickle.dumps(error))
    assert type(copy) is boostly.InsufficientFundsError and copy.code == "insufficient_funds"
    assert (
        copy.status == 409
        and copy.idempotency_key == "sdk-1"
        and copy.body == {"error": {}}
        and str(copy) == str(error)
    )
    timeout = pickle.loads(pickle.dumps(boostly.BoostlyTimeoutError(sent=False)))
    assert timeout.sent is False and timeout.retryable
    validation = pickle.loads(pickle.dumps(boostly.ValidationError("invalid_request", fields=[["a"]])))
    assert validation.fields == (("a",),)
    redirect = pickle.loads(pickle.dumps(boostly.UnexpectedRedirectError(location="https://x/")))
    assert redirect.location == "https://x/"


# ── async ────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_async_retries_and_errors(no_sleep: List[float]) -> None:
    server = Server([httpx.ConnectError("down"), httpx.Response(503), ok()])
    async with async_client(AsyncBoostly, server) as client:
        assert (await client.self_test()).readiness == 100
        server.answers = [httpx.Response(302, headers={"Location": "https://x.example/"})]
        with pytest.raises(boostly.UnexpectedRedirectError):
            await client.self_test()
        server.answers = [httpx.Response(200, text="nope")]
        with pytest.raises(boostly.UnexpectedResponseError):
            await client.self_test()
        server.answers = [httpx.ConnectError("down")]
        assert (await client.gate(5)).fail_open
    assert len(no_sleep) == 2


async def test_async_money_is_not_repeated(no_sleep: List[float]) -> None:
    server = Server([httpx.ReadTimeout("lost")])
    async with async_client(AsyncBoostlyAdvertiser, server, ADV_KEY) as client:
        with pytest.raises(boostly.BoostlyTimeoutError) as caught:
            await client.transfer(3, 5)
    assert len(server.requests) == 1 and caught.value.idempotency_key


async def test_async_huge_and_broken_streams(monkeypatch: pytest.MonkeyPatch, no_sleep: List[float]) -> None:
    monkeypatch.setattr(t, "MAX_RESPONSE_BYTES", 100)

    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self) -> Any:
            yield b"{"
            raise httpx.ReadError("reset")

    big = httpx.Response(200, content=b"a" * 500)
    async with async_client(
        AsyncBoostly, Server([big, lambda r: httpx.Response(200, stream=Broken())]), retry=False
    ) as client:
        with pytest.raises(boostly.UnexpectedResponseError):
            await client.self_test()
        with pytest.raises(boostly.BoostlyConnectionError):
            await client.self_test()

    async def chunks() -> Any:
        yield b"a" * 60
        yield b"a" * 60

    async with async_client(AsyncBoostly, Server([httpx.Response(200, content=chunks())])) as client:
        with pytest.raises(boostly.UnexpectedResponseError) as caught:
            await client.self_test()
    assert caught.value.code == "response_too_large"


def test_an_unusual_retryable_status_is_left_to_the_caller(no_sleep: List[float]) -> None:
    # 408 is retryable (repeating later can succeed) but is not in the list the SDK repeats by itself.
    server = Server([httpx.Response(408)])
    with sync_client(Boostly, server) as client, pytest.raises(boostly.BoostlyAPIError) as caught:
        client.self_test()
    assert caught.value.retryable and len(server.requests) == 1 and no_sleep == []
