"""Every example in examples/ and every Python block of the READMEs is checked here."""

from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List

import httpx
import pytest

import boostly

from .conftest import ADV_KEY, BASE, CONTRACT, KEY, Server, async_client, recorded, sync_client

ROOT = Path(__file__).resolve().parents[1]
TASK = CONTRACT["tasks"]["body"]["tasks"][0]["id"]


@pytest.fixture
def examples(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    monkeypatch.setenv("BOOSTLY_API_KEY", KEY)
    return lambda name: (
        importlib.reload(importlib.import_module(name)) if name in sys.modules else importlib.import_module(name)
    )


@pytest.mark.parametrize("readme", ["README.md", "README.ru.md"])
def test_readme_python_blocks_compile(readme: str) -> None:
    text = (ROOT / readme).read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", text, re.S)
    assert len(blocks) >= 8
    for i, block in enumerate(blocks):
        compile(block, f"{readme}[{i}]", "exec")


def test_readme_quick_start_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first block of README.md, run as written against the recorded answers."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    block = re.findall(r"```python\n(.*?)```", text, re.S)[0]
    server = Server([recorded("tasks"), recorded("check_confirmed")])
    real = boostly.Boostly.__init__

    def patched(self: Any, api_key: Any = None, **kwargs: Any) -> None:
        kwargs.update(base_url=BASE, http_client=httpx.Client(transport=httpx.MockTransport(server)))
        real(self, api_key, **kwargs)

    monkeypatch.setattr(boostly.Boostly, "__init__", patched)
    monkeypatch.setenv("BOOSTLY_API_KEY", KEY)
    rewards: List[Any] = []
    printed: List[Any] = []
    namespace = {
        "user_id": 7301,
        "task_id": TASK,
        "give_reward_once": lambda *a: rewards.append(a),
        "print": lambda *a: printed.append(a),
    }
    exec(compile(block, "README.md[0]", "exec"), namespace)  # noqa: S102 - our own README
    assert rewards == [(7301, TASK)] and len(server.requests) == 2
    assert printed == [("Campaign", "https://t.me/controlled_channel")]


def test_quickstart_sync(examples: Any) -> None:
    module = examples("quickstart_sync")
    rewards: List[Any] = []
    server = Server(
        [
            recorded("tasks"),
            recorded("check_confirmed"),
            recorded("check_incomplete"),
            httpx.Response(429, json={"error": {"code": "rate_limited"}}, headers={"Retry-After": "3"}),
            httpx.Response(200, json={"id": TASK, "status": "verification_error", "retryable": True}),
        ]
    )
    with sync_client(boostly.Boostly, server, retry=False) as client:
        assert module.task_buttons(client, 7301) == [("Campaign", "https://t.me/controlled_channel")]
        assert module.on_check_button(client, 7301, TASK, lambda *a: rewards.append(a)) == "Done! Reward added."
        assert module.on_check_button(client, 7301, TASK, rewards.append).startswith("Not done yet")
        assert "3 s" in module.on_check_button(client, 7301, TASK, rewards.append)
        assert "again in a minute" in module.on_check_button(client, 7301, TASK, rewards.append)
    with sync_client(boostly.Boostly, Server([httpx.ConnectError("down")] * 3)) as client:
        assert "not reachable" in module.on_check_button(client, 7301, TASK, rewards.append)
    assert rewards == [(7301, TASK)]


async def test_quickstart_async(examples: Any) -> None:
    module = examples("quickstart_async")
    server = Server(lambda r: recorded("tasks") if r.url.params["telegram_user_id"] != "2" else httpx.Response(401))
    async with async_client(boostly.AsyncBoostly, server) as client:
        assert await module.tasks_for_many(client, [1, 2, 3]) == {1: 1, 2: 0, 3: 1}


def fake_user(**kw: Any) -> SimpleNamespace:
    base = {"id": 7301, "language_code": "en", "first_name": "A", "username": "a", "is_premium": False}
    return SimpleNamespace(**{**base, **kw})


class Sink:
    def __init__(self) -> None:
        self.sent: List[Any] = []

    async def __call__(self, *args: Any, **kwargs: Any) -> None:
        self.sent.append((args, kwargs))


async def test_aiogram_example(examples: Any) -> None:
    pytest.importorskip("aiogram")
    module = examples("aiogram_bot")
    assert module.build_dispatcher() is not None
    server = Server(
        [
            recorded("gate"),
            recorded("tasks"),
            recorded("check_confirmed"),
            recorded("check_confirmed"),
            recorded("gate_check"),
            httpx.Response(200, json={"access": True}),
            recorded("check_incomplete"),
            httpx.Response(500),
        ]
    )
    module.client = async_client(boostly.AsyncBoostly, server, retry=False)
    answer = Sink()
    message = SimpleNamespace(from_user=fake_user(), chat=SimpleNamespace(type="private"), answer=answer)
    handled: List[Any] = []

    async def handler(event: Any, data: Any) -> str:
        handled.append(event)
        return "ok"

    middleware = module.GateMiddleware()
    assert await middleware(handler, message, {}) is None and handled == []  # ОП shown instead
    assert answer.sent[-1][1]["reply_markup"].inline_keyboard[-1][0].callback_data == "gate"
    group = SimpleNamespace(from_user=fake_user(), chat=SimpleNamespace(type="group"), answer=answer)
    assert await middleware(handler, group, {}) == "ok"
    await module.cmd_tasks(message)
    keyboard = answer.sent[-1][1]["reply_markup"].inline_keyboard
    assert keyboard[0][0].url == "https://t.me/controlled_channel" and keyboard[1][0].callback_data == f"check:{TASK}"
    alert = Sink()
    callback = SimpleNamespace(data=f"check:{TASK}", from_user=fake_user(), answer=alert)
    await module.on_check(callback)
    await module.on_check(callback)  # pressed twice: one reward
    assert [a[0][0] for a in alert.sent] == ["Done! Reward added.", "Already rewarded."]
    gate_cb = SimpleNamespace(data="gate", from_user=fake_user(), answer=alert)
    await module.on_gate_check(gate_cb)
    await module.on_gate_check(gate_cb)
    assert [a[0][0] for a in alert.sent[2:]] == ["Subscribe to all channels first.", "Thank you!"]
    await module.on_check(callback)
    await module.on_check(callback)
    assert [a[0][0] for a in alert.sent[4:]] == ["Not done yet.", "Could not check now, try again in a minute."]
    empty = Server([httpx.Response(200, json={"tasks": []})])
    module.client = async_client(boostly.AsyncBoostly, empty)
    await module.cmd_tasks(message)
    assert answer.sent[-1][0][0].startswith("No tasks")
    await module.client.close()


async def test_aiogram_example_follows_flyer_and_gate_first(examples: Any) -> None:
    """Two documented ОП answers: Flyer has already sent its list (send nothing) and «gate_first» (ask again)."""
    pytest.importorskip("aiogram")
    module = examples("aiogram_bot")
    task = CONTRACT["tasks"]["body"]["tasks"][0]
    server = Server(
        [
            httpx.Response(200, json={"access": False, "tasks": [], "sent_by": "flyer", "text": "Subscribe"}),
            httpx.Response(200, json={"access": False, "tasks": [], "code": "gate_first"}),
            httpx.Response(200, json={"access": False, "tasks": [task], "text": "New sponsors"}),
        ]
    )
    module.client = async_client(boostly.AsyncBoostly, server, retry=False)
    answer = Sink()
    message = SimpleNamespace(from_user=fake_user(), chat=SimpleNamespace(type="private"), answer=answer)

    async def handler(event: Any, data: Any) -> str:
        return "ok"

    assert await module.GateMiddleware()(handler, message, {}) is None
    assert answer.sent == []  # nothing duplicated after Flyer
    alert, shown = Sink(), Sink()
    callback = SimpleNamespace(data="gate", from_user=fake_user(), answer=alert, message=SimpleNamespace(answer=shown))
    await module.on_gate_check(callback)
    assert [r.url.path for r in server.requests] == ["/v1/gate", "/v1/gate/check", "/v1/gate"]
    assert shown.sent[-1][0][0] == "New sponsors"
    assert shown.sent[-1][1]["reply_markup"].inline_keyboard[0][0].url == task["url"]
    assert alert.sent[-1][0][0] == "Subscribe to all channels first."
    await module.client.close()


async def test_ptb_example(examples: Any) -> None:
    pytest.importorskip("telegram")
    module = examples("ptb_bot")
    app = module.build_application("123456:" + "A" * 35)
    assert app.handlers
    server = Server(
        [
            recorded("tasks"),
            recorded("check_confirmed"),
            recorded("check_confirmed"),
            httpx.Response(200, json={"tasks": []}),
            httpx.Response(500),
        ]
    )
    client = async_client(boostly.AsyncBoostly, server, retry=False)
    context = SimpleNamespace(bot_data={"boostly": client}, user_data={})
    reply = Sink()
    update = SimpleNamespace(
        effective_user=fake_user(), effective_message=SimpleNamespace(reply_text=reply), callback_query=None
    )
    await module.tasks(update, context)
    assert reply.sent[-1][1]["reply_markup"].inline_keyboard[1][0].callback_data == f"check:{TASK}"
    alert = Sink()
    query = SimpleNamespace(data=f"check:{TASK}", from_user=fake_user(), answer=alert)
    update_cb = SimpleNamespace(callback_query=query)
    await module.check(update_cb, context)
    await module.check(update_cb, context)
    await module.tasks(update, context)
    assert reply.sent[-1][0][0] == "No tasks right now."
    await module.check(update_cb, context)
    assert [a[0][0] for a in alert.sent] == [
        "Done! Reward added.",
        "Already rewarded.",
        "Could not check now, try again later.",
    ]
    await module.check(SimpleNamespace(callback_query=None), context)
    await module.tasks(SimpleNamespace(effective_user=None, effective_message=None), context)
    fake_app = SimpleNamespace(bot_data={})
    await module.post_init(fake_app)
    assert isinstance(fake_app.bot_data["boostly"], boostly.AsyncBoostly)
    await module.post_shutdown(fake_app)
    await client.close()


async def test_webhook_receiver_example(examples: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    secret = "whsec_test_secret_000000000000000"
    monkeypatch.setenv("BOOSTLY_WEBHOOK_SECRET", secret)
    module = examples("webhook_receiver")
    rewards: List[Any] = []
    body = json.dumps(CONTRACT["events"]["body"][0]).encode()
    stamp = str(int(time.time()))
    signature = "sha256=" + hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    headers = {"X-Boostly-Timestamp": stamp, "X-Boostly-Signature": signature, "Content-Type": "application/json"}
    app = module.create_app(lambda *a: rewards.append(a))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hook") as http:
        assert (await http.post("/boostly", content=body, headers=headers)).status_code == 204
        assert (await http.post("/boostly", content=body, headers=headers)).status_code == 204  # repeated
        assert (await http.post("/boostly", content=body + b" ", headers=headers)).status_code == 400
    assert rewards == [(7301, TASK)]
    module.handle_event(
        boostly.Event.parse({"sequence": 9, "id": "r", "payload": {"event": "task.reverted"}}), rewards.append
    )
    assert len(rewards) == 1


def test_advertiser_example(examples: Any) -> None:
    module = examples("advertiser")
    server = Server([recorded("campaigns_meta"), httpx.ReadTimeout("lost"), recorded("campaign_create")])
    with sync_client(boostly.BoostlyAdvertiser, server, ADV_KEY) as client:
        made = module.create_link_campaign(client, "https://example.com/x", "5.50")
    assert made.status == "pending"
    first, again = server.requests[1], server.requests[2]
    assert first.headers["idempotency-key"] == again.headers["idempotency-key"]
    assert server.bodies[1] == {
        "kind": "link",
        "link": "https://example.com/x",
        "price_minor": 100,
        "budget_minor": 55000,
        "limit_total": 550,
    }


def test_example_mains(examples: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    transport = httpx.MockTransport(
        lambda r: {
            "/v1/tasks": recorded("tasks"),
            "/balance": recorded("balance"),
            "/campaigns": recorded("campaigns"),
        }[r.url.path]
    )
    for name in ("Client", "AsyncClient"):
        original = getattr(httpx, name)
        monkeypatch.setattr(httpx, name, lambda *a, _o=original, **k: _o(transport=transport))
    monkeypatch.setenv("BOOSTLY_ADVERTISER_KEY", ADV_KEY)
    monkeypatch.setattr(sys, "argv", ["x", "7301"])
    examples("quickstart_sync").main()
    examples("advertiser").main()
    import asyncio

    asyncio.run(examples("quickstart_async").main())
    out = capsys.readouterr().out
    assert "Campaign: https://t.me/controlled_channel" in out and "available: $0.90" in out and "{7301: 1}" in out


async def test_aiogram_example_verification_statuses(examples: Any) -> None:
    pytest.importorskip("aiogram")
    module = examples("aiogram_bot")
    responses = [
        {"id": TASK, "status": "incomplete", "code": "open_required"},
        {"id": TASK, "status": "pending"},
        {"id": TASK, "status": "verification_error"},
        {"id": TASK, "status": "unavailable", "refresh_tasks": True},
    ]
    server = Server([httpx.Response(200, json=r) for r in responses] + [httpx.Response(503)])
    module.client = async_client(boostly.AsyncBoostly, server, retry=False)
    alert = Sink()
    callback = SimpleNamespace(data=f"check:{TASK}", from_user=fake_user(), answer=alert)
    for _ in responses:
        await module.on_check(callback)
    await module.on_gate_check(callback)
    assert [a[0][0] for a in alert.sent] == [
        "Open the task using its button first.",
        "Verification pending. Try again later.",
        "Could not verify now. Try again later.",
        "Task list changed. Request /tasks again.",
        "Could not check now, try again later.",
    ]
    await module.client.close()
