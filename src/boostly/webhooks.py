"""Webhook signature checks and the reward rule.

Boostly signs every webhook: ``X-Boostly-Signature: sha256=<hex>`` is HMAC-SHA256 of ``"<timestamp>.<raw body>"``
with your ``webhook_secret``; ``X-Boostly-Timestamp`` is Unix seconds. Verify the **raw** body bytes, before any
JSON parsing, and refuse old timestamps so a captured request cannot be replayed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Mapping, Optional, Union

from .errors import UnexpectedResponseError, WebhookSignatureError
from .models import CheckResult, Event

__all__ = ["WEBHOOK_TOLERANCE", "verify_webhook", "parse_webhook", "rewardable"]

WEBHOOK_TOLERANCE = 300  # seconds


def _header(headers: Any, name: str) -> str:
    if headers is None:
        return ""
    getter = getattr(headers, "get", None)
    if getter is not None:
        value = getter(name)
        if value is None:
            value = getter(name.lower())
        if value is not None:
            return str(value)
    try:
        for key, value in dict(headers).items():
            if str(key).lower() == name.lower():
                return str(value)
    except (TypeError, ValueError):
        return ""
    return ""


def verify_webhook(
    body: Union[bytes, bytearray, memoryview, str],
    headers: Any,
    secret: str,
    *,
    now: Optional[float] = None,
    tolerance: float = WEBHOOK_TOLERANCE,
) -> bool:
    """True when the webhook was signed with ``secret`` within ``tolerance`` seconds. Never raises on bad input.

    ``headers`` may be any mapping (header names are matched case-insensitively), e.g. ``request.headers`` of
    aiohttp, FastAPI/Starlette, Flask or Django (``request.headers``).
    """
    if not secret or not isinstance(secret, str):
        return False
    if isinstance(body, str):
        body = body.encode("utf-8")
    if not isinstance(body, (bytes, bytearray, memoryview)):
        return False  # bytes(12) would silently become twelve zero bytes
    raw = bytes(body)
    stamp = _header(headers, "X-Boostly-Timestamp").strip()
    given = _header(headers, "X-Boostly-Signature").strip()
    if not stamp.isascii() or not stamp.isdecimal() or len(stamp) > 12 or not given.isascii():
        return False
    if abs((time.time() if now is None else now) - int(stamp)) > tolerance:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), given.encode())


def parse_webhook(
    body: Union[bytes, bytearray, memoryview, str],
    headers: Any,
    secret: str,
    *,
    now: Optional[float] = None,
    tolerance: float = WEBHOOK_TOLERANCE,
) -> Event:
    """Verify the signature, then return the :class:`Event`. Raises :class:`WebhookSignatureError` otherwise."""
    if not verify_webhook(body, headers, secret, now=now, tolerance=tolerance):
        raise WebhookSignatureError("invalid_signature", "webhook signature or timestamp does not verify")
    try:
        data = json.loads(bytes(body) if isinstance(body, memoryview) else body)
        return Event.parse(data, "webhook")
    except (ValueError, TypeError, UnexpectedResponseError) as error:
        raise WebhookSignatureError("invalid_payload", "signed webhook body is not a Boostly event") from error


def rewardable(result: Union[CheckResult, Mapping[str, Any], Any]) -> bool:
    """May the user get a reward for this check result or event payload? Confirmed, paid, not ОП.

    Reward once per task id: a button press and an event can report the same task twice.
    """
    if isinstance(result, CheckResult):
        return result.rewardable
    if isinstance(result, Event):
        result = result.payload
    if not isinstance(result, Mapping):
        return False
    status = result.get("status")
    if status is None and result.get("event") == "task.confirmed":
        status = "confirmed"  # the event that means the same as a confirmed check
    return status == "confirmed" and result.get("paid") is not False and not result.get("op")
