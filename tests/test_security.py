"""Keys never leak: not in repr, errors, logs, redirects; TLS is verified; plain HTTP is refused."""

from __future__ import annotations

import logging
from typing import Any, List

import httpx
import pytest

import boostly
from boostly import AsyncBoostly, Boostly, BoostlyAdvertiser, BoostlyFactory

from .conftest import ADV_KEY, BASE, KEY, Server, recorded, sync_client

SECRET_TOKEN = "123456:SECRET-bot-token-AAAAAAAAAAAAAAAA"


def test_repr_and_errors_never_show_keys(caplog: pytest.LogCaptureFixture, no_sleep: List[float]) -> None:
    caplog.set_level(logging.DEBUG, logger="boostly")
    answers = [
        httpx.Response(401, json={"error": {"code": "unauthorized"}}),
        httpx.ConnectError("down"),
        httpx.ConnectError("down"),
        httpx.ConnectError("down"),
        recorded("factory_connect"),
    ]
    server = Server(answers)
    with sync_client(Boostly, server) as client:
        assert KEY not in repr(client) and "***" in repr(client)
        errors: List[BaseException] = []
        for _ in range(2):
            try:
                client.self_test()
            except boostly.BoostlyError as error:
                errors.append(error)
    with sync_client(BoostlyFactory, server, "blf_" + "z" * 30) as factory:
        connected = factory.connect(SECRET_TOKEN, consent=True)
    text = " ".join(str(e) + repr(e) + repr(vars(e)) for e in errors) + caplog.text + repr(connected)
    for secret in (KEY, SECRET_TOKEN, "blf_" + "z" * 30, connected.api_key):
        assert secret and secret not in text
    assert "/v1/self-test" in caplog.text  # the log says what happened, without secrets


def test_logs_do_not_contain_request_bodies_or_user_ids(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="boostly")
    with sync_client(BoostlyAdvertiser, Server([recorded("transfer")]), ADV_KEY) as client:
        client.transfer(987654321, 5)
    assert "987654321" not in caplog.text and "amount" not in caplog.text and ADV_KEY not in caplog.text


@pytest.mark.parametrize(
    "url",
    [
        "http://www.boostlyofficial.online",
        "ftp://x.example",
        "www.example.com",
        "https://user:pass@x.example",
        "https://x.example/?a=1",
        "https://x.example/#f",
        "",
        "   ",
    ],
)
def test_unsafe_base_urls_are_refused(url: str) -> None:
    with pytest.raises(ValueError):
        Boostly("k" * 20, base_url=url)


def test_base_url_accepts_https_and_local_http() -> None:
    for url, expected in (
        ("https://x.example/", "https://x.example"),
        ("https://x.example/api/", "https://x.example/api"),
        ("http://localhost:8000", "http://localhost:8000"),
        ("http://127.0.0.1", "http://127.0.0.1"),
    ):
        with Boostly("k" * 20, base_url=url) as client:
            assert client.base_url == expected
    with pytest.raises(ValueError):
        Boostly("k" * 20, base_url=5)  # type: ignore[arg-type]


@pytest.mark.parametrize("key", ["", "  ", "with space", "line\nbreak", "tab\tkey", "ключ", "k" * 600, None])
def test_malformed_or_missing_keys_are_refused(key: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOOSTLY_API_KEY", raising=False)
    with pytest.raises(ValueError):
        Boostly(key)


def test_base_url_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOOSTLY_BASE_URL", "https://staging.example/")
    with Boostly("k" * 20) as client:
        assert client.base_url == "https://staging.example"
    with Boostly("k" * 20, base_url="https://x.example") as client:
        assert client.base_url == "https://x.example"
    monkeypatch.setenv("BOOSTLY_BASE_URL", "http://evil.example")
    with pytest.raises(ValueError):
        Boostly("k" * 20)
    monkeypatch.delenv("BOOSTLY_BASE_URL")
    with Boostly("k" * 20) as client:
        assert client.base_url == boostly.DEFAULT_BASE_URL


def test_keys_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOOSTLY_API_KEY", " env-platform-key-123 ")
    monkeypatch.setenv("BOOSTLY_FACTORY_KEY", "blf_env_factory_key")
    monkeypatch.setenv("BOOSTLY_ADVERTISER_KEY", "env-advertiser-key")
    server = Server(
        lambda request: httpx.Response(
            200, json={"readiness": 1, "checks": [], "configured": True, "available_minor": 1}
        )
    )
    transport = httpx.MockTransport(server)
    with (
        Boostly(base_url=BASE, http_client=httpx.Client(transport=transport)) as a,
        BoostlyFactory(base_url=BASE, http_client=httpx.Client(transport=transport)) as b,
        BoostlyAdvertiser(base_url=BASE, http_client=httpx.Client(transport=transport)) as c,
    ):
        a.self_test()
        b.bot_self_test(1)
        c.balance()
    assert [r.headers["authorization"] for r in server.requests] == [
        "Bearer env-platform-key-123",
        "Bearer blf_env_factory_key",
        "Bearer env-advertiser-key",
    ]


def test_own_http_client_verifies_tls_and_does_not_follow_redirects() -> None:
    with Boostly("k" * 20) as client:
        http = client._http
        assert http.follow_redirects is False
        assert http._transport._pool._ssl_context.verify_mode.name == "CERT_REQUIRED"  # type: ignore[attr-defined]
        assert http._transport._pool._ssl_context.check_hostname  # type: ignore[attr-defined]


def test_wrong_http_client_type_is_refused() -> None:
    with pytest.raises(TypeError):
        Boostly("k" * 20, http_client=httpx.AsyncClient())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        AsyncBoostly("k" * 20, http_client=httpx.Client())  # type: ignore[arg-type]


@pytest.mark.parametrize("task_id", ["..", ".", "a/b", "a\\b", "", "x" * 300, "a\nb", "a\x00b", True, None, 1.5])
def test_path_ids_cannot_escape_their_route(task_id: Any) -> None:
    with sync_client(Boostly, Server([])) as client, pytest.raises((ValueError, TypeError)):
        client.check(5, task_id)


def test_special_characters_in_ids_are_percent_encoded() -> None:
    server = Server([httpx.Response(200, json={"id": "x", "status": "incomplete"})])
    with sync_client(Boostly, server) as client:
        client.check(5, "ab?c#d%e f")
    assert server.last.url.raw_path == b"/v1/tasks/ab%3Fc%23d%25e%20f/check"


def test_user_agent_and_headers() -> None:
    server = Server([httpx.Response(200, json={"readiness": 1, "checks": []})])
    with sync_client(Boostly, server, user_agent="my-bot/2") as client:
        client.self_test()
    agent = server.last.headers["user-agent"]
    assert agent.startswith(f"boostly-python/{boostly.__version__} python/") and agent.endswith(" my-bot/2")
    assert server.last.headers["accept"] == "application/json" and "idempotency-key" not in server.last.headers


def test_init_data_is_sent_only_as_a_header() -> None:
    server = Server([recorded("tasks")])
    with sync_client(Boostly, server) as client:
        client.tasks(5, init_data="query_id=1&hash=abc")
    assert server.last.headers["x-telegram-init-data"] == "query_id=1&hash=abc"
    assert "hash" not in str(server.last.url)
