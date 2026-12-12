"""Typed models, exact money helpers and webhook signatures."""

from __future__ import annotations

import decimal
import hashlib
import hmac
import json
import time
from decimal import Decimal
from typing import Any

import pytest

import boostly
from boostly import models as m

from .conftest import CONTRACT

# ── models ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_new_fields_are_kept_and_old_dict_access_works() -> None:
    data = {"id": "t1", "url": "https://t.me/x", "title": "X", "future_field": {"a": 1}, "paid": False}
    task = m.Task.parse(data)
    assert task.raw["future_field"] == {"a": 1} and task["future_field"] == {"a": 1} and "future_field" in task
    assert task.get("missing", 5) == 5 and task.to_dict() == data and task.to_dict() is not data and not task.paid
    assert "future_field" not in repr(task)


def test_models_are_immutable_and_compare_by_fields() -> None:
    a = m.CheckResult.parse({"id": "1", "status": "confirmed", "x": 1})
    b = m.CheckResult.parse({"id": "1", "status": "confirmed", "x": 2})
    assert a == b
    with pytest.raises(AttributeError):
        a.status = "rejected"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("status", "paid", "op", "expected"),
    [
        ("confirmed", None, False, True),
        ("confirmed", True, False, True),
        ("confirmed", False, False, False),
        ("confirmed", True, True, False),
        ("incomplete", True, False, False),
        ("pending", None, False, False),
        ("rejected", None, False, False),
        ("verification_error", None, False, False),
    ],
)
def test_reward_rule(status: str, paid: Any, op: bool, expected: bool) -> None:
    data = {"id": "1", "status": status, "op": op, **({} if paid is None else {"paid": paid})}
    assert m.CheckResult.parse(data).rewardable is expected
    assert boostly.rewardable(data) is expected and boostly.rewardable(m.CheckResult.parse(data)) is expected


def test_reward_rule_for_events_and_junk() -> None:
    event = m.Event.parse(CONTRACT["events"]["body"][0])
    assert boostly.rewardable(event) and boostly.rewardable(event.payload)
    for name in ("task.paid", "task.reverted", "task.not_counted", "webhook.test"):
        assert not boostly.rewardable({"event": name, "task_id": "1"})
    assert not boostly.rewardable({"event": "task.confirmed", "op": True})
    assert not boostly.rewardable(None) and not boostly.rewardable("confirmed") and not boostly.rewardable([])
    assert m.Event.parse({"sequence": 1, "id": "e", "payload": {"event": 5, "task_id": 7}}).type is None
    assert m.Event.parse({"sequence": 1, "id": "e", "payload": {}}).task_id is None


def test_verification_error_is_marked_retryable() -> None:
    result = m.CheckResult.parse({"id": "1", "status": "verification_error", "retryable": True})
    assert result.retryable and not result.rewardable


def test_every_model_parses_its_recorded_answer() -> None:
    assert m.TaskList.parse(CONTRACT["tasks"]["body"]).tasks
    assert m.GateResult.parse(CONTRACT["gate"]["body"]).tasks[0].kind == "subscribe channel"
    assert m.FactoryBotPage.parse(CONTRACT["factory_bots"]["body"]).bots[0].op_tasks == 3
    assert m.SelfTest.parse(CONTRACT["factory_self_test"]["body"]).checks
    assert m.Campaign.parse_list(CONTRACT["campaigns"]["body"])[0].limit_total == 1000
    assert m.WebhookStatus.parse(CONTRACT["webhook_status"]["body"]).retry_at is None


def test_catalog_item_from_the_backend_shape() -> None:
    """The recorded catalog is empty; this item has the fields the backend's catalog code builds."""
    item = {
        "id": "a" * 32,
        "username": "some_bot",
        "kind": "bot",
        "category": "games",
        "formats": ["shows"],
        "audience": 1200,
        "audience_exact": False,
        "verified": True,
        "new": False,
        "quality": {"score": 80, "level": "high"},
        "price_cpm": 1500,
        "price_mailing": None,
        "mailing_letter_rub": None,
        "mailing_recipients": None,
        "mailing_estimate": None,
    }
    parsed = m.CatalogItem.parse_list({"items": [item]})[0]
    assert parsed.formats == ["shows"] and parsed.audience == 1200 and parsed.verified and parsed.price_cpm == 1500
    assert parsed["quality"]["level"] == "high"


def test_onboarding_flag() -> None:
    page = m.TaskList.parse({"tasks": [{"id": "j", "url": "https://t.me/b?start=x"}], "onboarding_required": True})
    assert page.onboarding_required and page.tasks[0].title == ""


@pytest.mark.parametrize(
    ("model", "data", "field"),
    [
        (m.TaskList, {}, "tasks.tasks"),
        (m.TaskList, {"tasks": [{"id": "1"}]}, "tasks.tasks[0].url"),
        (m.Task, {"id": 1, "url": "u"}, "task.id"),
        (m.Task, {"id": "1", "url": "u", "paid": "yes"}, "task.paid"),
        (m.Task, {"id": "1", "url": "u", "publisher_minor": 1.5}, "task.publisher_minor"),
        (m.CheckResult, {"id": "1"}, "check.status"),
        (m.GateResult, {"access": "true"}, "gate.access"),
        (m.GateResult, {"access": True, "results": {"a": 1}}, "gate.results.a"),
        (m.GateResult, {"access": True, "results": []}, "gate.results"),
        (m.Balance, {"available_minor": None}, "balance.available_minor"),
        (m.Balance, {"available_minor": "100"}, "balance.available_minor"),
        (m.FactoryBot, {"id": "x", "bot_id": 1, "status": "a", "excluded_topics": [1]}, "bot.excluded_topics[0]"),
        (m.Event, {"sequence": 1, "id": "e", "payload": []}, "event.payload"),
        (m.HistoryEntry, {"id": 1, "kind": "k"}, "entry.delta"),
        (m.Campaign, "nope", "campaign"),
    ],
)
def test_structure_changes_raise_a_clear_error(model: Any, data: Any, field: str) -> None:
    with pytest.raises(boostly.UnexpectedResponseError) as caught:
        model.parse(data)
    assert field in str(caught.value) and caught.value.code == "invalid_response"


def test_float_fields_accept_numbers_only() -> None:
    from boostly import _parse

    assert _parse.opt({"x": 1}, "x", float, "w") == 1.0
    with pytest.raises(boostly.UnexpectedResponseError):
        _parse.opt({"x": True}, "x", float, "w")
    assert _parse.opt({"x": [1]}, "x", list, "w") == [1]


def test_connect_without_bot_object() -> None:
    with pytest.raises(boostly.UnexpectedResponseError):
        m.ConnectResult.parse({"created": True})
    with pytest.raises(boostly.UnexpectedResponseError):
        m.FactoryBot.wrapped({"bot": None})


# ── money ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_money_conversions_are_exact() -> None:
    assert boostly.minor_to_usd(12345) == Decimal("1.2345") and boostly.minor_to_usd(-1) == Decimal("-0.0001")
    assert boostly.usd_to_minor("0.1") + boostly.usd_to_minor("0.2") == boostly.usd_to_minor("0.3") == 3000
    assert boostly.usd_to_minor(Decimal("1.2345")) == 12345 and boostly.usd_to_minor(" 2 ") == 20000
    assert boostly.usd_to_minor(3) == 30000 and boostly.usd_to_minor("1e-4") == 1
    assert boostly.usd_to_minor("123456789.9999") == 1234567899999
    big = 10**15 + 1
    assert boostly.usd_to_minor(str(boostly.minor_to_usd(big))) == big  # no float rounding at any size
    assert boostly.format_usd(12345) == "$1.2345" and boostly.format_usd(500) == "$0.05"
    assert boostly.format_usd(-500) == "-$0.05" and boostly.format_usd(0) == "$0.00"
    assert boostly.format_usd(10000) == "$1.00" and boostly.format_usd(10) == "$0.001"


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (0.1, TypeError),
        (True, TypeError),
        (None, TypeError),
        ("abc", ValueError),
        ("1.23456", ValueError),
        ("NaN", ValueError),
        ("Infinity", ValueError),
        (Decimal("0.00001"), ValueError),
    ],
)
def test_money_refuses_floats_and_hidden_rounding(value: Any, error: type) -> None:
    with pytest.raises(error):
        boostly.usd_to_minor(value)


@pytest.mark.parametrize("precision", [1, 3, 6, 28])
@pytest.mark.parametrize("rounding", [decimal.ROUND_DOWN, decimal.ROUND_HALF_EVEN, decimal.ROUND_UP])
def test_money_does_not_depend_on_the_callers_decimal_context(precision: int, rounding: str) -> None:
    with decimal.localcontext() as context:
        context.prec, context.rounding = precision, rounding
        assert boostly.usd_to_minor("123.4567") == 1234567
        assert boostly.usd_to_minor("-0.0001") == -1 and boostly.usd_to_minor("5.50") == 55000
        assert boostly.usd_to_minor("1.2E+3") == 12_000_000 and boostly.usd_to_minor("0.00010") == 1
        assert boostly.usd_to_minor(Decimal("123456789.9999")) == 1234567899999
        with pytest.raises(ValueError):
            boostly.usd_to_minor("123.45678")  # five decimals are refused in any context
        assert boostly.minor_to_usd(1234567) == Decimal("123.4567") and str(boostly.minor_to_usd(-1)) == "-0.0001"
        assert boostly.format_usd(1234567) == "$123.4567" and boostly.format_usd(0) == "$0.00"
    with pytest.raises(ValueError):
        boostly.usd_to_minor("1e100")


def test_amount_checks() -> None:
    from boostly.money import check_amount

    assert check_amount(1) == 1 and check_amount(10**12) == 10**12
    for bad, error in ((0, ValueError), (10**12 + 1, ValueError), (1.0, TypeError), (False, TypeError)):
        with pytest.raises(error):
            check_amount(bad)
    with pytest.raises(TypeError):
        boostly.minor_to_usd(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        boostly.format_usd(Decimal("1"))  # type: ignore[arg-type]


# ── webhooks ─────────────────────────────────────────────────────────────────────────────────────────────────

SECRET = "whsec_test_secret_000000000000000"
BODY = json.dumps(CONTRACT["events"]["body"][0], separators=(",", ":")).encode()


def signed(body: bytes = BODY, secret: str = SECRET, stamp: Any = None) -> dict:
    stamp = str(int(time.time()) if stamp is None else stamp)
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"X-Boostly-Timestamp": stamp, "X-Boostly-Signature": "sha256=" + digest}


class Headers:
    """Like Starlette/aiohttp headers: get() is case-insensitive, iteration gives the original names."""

    def __init__(self, data: dict) -> None:
        self.data = {k.lower(): v for k, v in data.items()}

    def get(self, name: str) -> Any:
        return self.data.get(name.lower())


def test_signed_webhook_verifies_in_any_header_style() -> None:
    headers = signed()
    assert boostly.verify_webhook(BODY, headers, SECRET)
    assert boostly.verify_webhook(BODY.decode(), {k.lower(): v for k, v in headers.items()}, SECRET)
    assert boostly.verify_webhook(bytearray(BODY), Headers(headers), SECRET)
    assert boostly.verify_webhook(memoryview(BODY), list(headers.items()), SECRET)
    event = boostly.parse_webhook(memoryview(BODY), headers, SECRET)
    assert event.type == "task.confirmed" and event.sequence == 1
    assert boostly.Boostly.verify_webhook is boostly.verify_webhook


@pytest.mark.parametrize(
    "change",
    [
        lambda b, h, s: (b + b" ", h, s),
        lambda b, h, s: (b, h, s + "x"),
        lambda b, h, s: (b, h, ""),
        lambda b, h, s: (b, {**h, "X-Boostly-Signature": "sha256=" + "0" * 64}, s),
        lambda b, h, s: (b, {**h, "X-Boostly-Signature": "sha256=ыы"}, s),
        lambda b, h, s: (b, {"X-Boostly-Signature": h["X-Boostly-Signature"]}, s),
        lambda b, h, s: (b, {**h, "X-Boostly-Timestamp": "-5"}, s),
        lambda b, h, s: (b, {**h, "X-Boostly-Timestamp": "١٢٣"}, s),
        lambda b, h, s: (b, {**h, "X-Boostly-Timestamp": "9" * 13}, s),
        lambda b, h, s: (b, None, s),
        lambda b, h, s: (b, 5, s),
        lambda b, h, s: (12, h, s),
        lambda b, h, s: (b, h, None),
    ],
)
def test_tampered_or_malformed_webhooks_are_refused(change: Any) -> None:
    body, headers, secret = change(BODY, signed(), SECRET)
    assert not boostly.verify_webhook(body, headers, secret)


def test_old_webhooks_are_refused() -> None:
    old = signed(stamp=int(time.time()) - 301)
    assert not boostly.verify_webhook(BODY, old, SECRET)
    assert boostly.verify_webhook(BODY, old, SECRET, tolerance=600)
    assert boostly.verify_webhook(BODY, signed(stamp=1000), SECRET, now=1100)
    with pytest.raises(boostly.WebhookSignatureError) as caught:
        boostly.parse_webhook(BODY, old, SECRET)
    assert caught.value.code == "invalid_signature"


def test_signed_but_unexpected_body() -> None:
    for body in (b"not json", b"[]", b'{"sequence": 1}'):
        with pytest.raises(boostly.WebhookSignatureError) as caught:
            boostly.parse_webhook(body, signed(body), SECRET)
        assert caught.value.code == "invalid_payload"


def test_verify_webhook_refuses_a_body_that_is_not_bytes() -> None:
    # bytes(12) is twelve zero bytes: a number must never be verified as if it were that body
    zeros = bytes(12)
    headers = signed(zeros)
    assert boostly.verify_webhook(zeros, headers, SECRET)
    for body in (12, None, {"a": 1}, [1, 2], 1.5):
        assert not boostly.verify_webhook(body, headers, SECRET)  # type: ignore[arg-type]
        with pytest.raises(boostly.WebhookSignatureError):
            boostly.parse_webhook(body, headers, SECRET)  # type: ignore[arg-type]
