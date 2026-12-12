"""Request building, retry policy and answer handling shared by the sync and async clients."""

from __future__ import annotations

import email.utils
import logging
import os
import platform
import random
import re
import socket
import ssl
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Generic, List, Mapping, Optional, Set, TypeVar, Union
from urllib.parse import quote

import httpx

from . import _parse
from ._version import __version__
from .errors import (
    AuthenticationError,
    BadRequestError,
    BoostlyAPIError,
    BoostlyConnectionError,
    BoostlyError,
    BoostlyTimeoutError,
    ConflictError,
    IdempotencyConflictError,
    InsufficientFundsError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
    UnexpectedRedirectError,
    UnexpectedResponseError,
    ValidationError,
)

logger = logging.getLogger("boostly")

DEFAULT_BASE_URL = "https://www.boostlyofficial.online"
DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
DEFAULT_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=30.0)
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
TELEGRAM_ID_MAX = 2**53
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504, 520, 521, 522, 523, 524})

T = TypeVar("T")
TimeoutTypes = Union[float, httpx.Timeout, None]


@dataclass(frozen=True)
class RetryPolicy:
    """When and how the SDK repeats a failed request by itself.

    Only requests that cannot change anything twice are repeated: reads (GET), task and gate checks, and webhook
    removal. Money operations, campaign creation, ad shows and other changes are **never** repeated automatically,
    except when the connection could not even be opened (then the request certainly did not reach Boostly).

    Args:
        max_attempts: attempts in total, the first one included (1 turns retries off).
        backoff: first delay in seconds; it doubles each attempt (exponential backoff), with random jitter.
        max_backoff: the longest delay between attempts.
        max_retry_after: a ``Retry-After`` longer than this is not waited for: the error is raised at once with
            ``retry_after`` set, so your code decides.
    """

    max_attempts: int = 3
    backoff: float = 0.5
    max_backoff: float = 8.0
    max_retry_after: float = 30.0
    jitter: bool = True

    def __post_init__(self) -> None:
        if (
            isinstance(self.max_attempts, bool)
            or not isinstance(self.max_attempts, int)
            or not 1 <= self.max_attempts <= 10
        ):
            raise ValueError("max_attempts must be an int between 1 and 10")
        for name in ("backoff", "max_backoff", "max_retry_after"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0 or value != value:
                raise ValueError(f"{name} must be a non-negative number")

    def delay(self, attempt: int, retry_after: Optional[float] = None) -> float:
        """Seconds to wait before attempt number ``attempt + 1`` (``attempt`` counts from 1)."""
        if retry_after is not None:
            return float(min(retry_after, self.max_retry_after))
        base = float(min(self.max_backoff, self.backoff * (2 ** (attempt - 1))))
        if self.jitter:
            base = random.uniform(base / 2, base)  # noqa: S311 - jitter, not security
        return base


NO_RETRY = RetryPolicy(max_attempts=1)


@dataclass
class Call(Generic[T]):
    """One API request, described once and executed by either client."""

    method: str
    path: str
    parse: Callable[[Any], T]
    params: Optional[Dict[str, Any]] = None
    json: Any = None
    headers: Dict[str, str] = field(default_factory=dict)
    safe: bool = False  # repeating it cannot change anything twice
    idempotency_key: Optional[str] = None
    empty_ok: bool = False  # 204 / empty body is the normal answer


# ── Arguments ────────────────────────────────────────────────────────────────────────────────────────────────


def check_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string")
    url = httpx.URL(base_url.strip())
    host = (url.host or "").lower()
    if url.scheme not in ("https", "http") or not host:
        raise ValueError("base_url must be an absolute https:// URL")
    if url.scheme == "http" and host not in LOCAL_HOSTS:
        raise ValueError("base_url must use https:// (plain http is allowed only for localhost)")
    if url.query or url.fragment or url.userinfo:
        raise ValueError("base_url must not contain credentials, a query or a fragment")
    return str(url).rstrip("/")


def check_key(key: Optional[str], env: str, what: str) -> str:
    if key is None:
        key = os.environ.get(env)
    if not key or not isinstance(key, str):
        raise ValueError(f"{what} is required: pass it or set the {env} environment variable")
    key = key.strip()
    if not key or any(ch.isspace() or ord(ch) < 33 or ord(ch) > 126 for ch in key) or len(key) > 512:
        raise ValueError(f"{what} looks malformed (it must be one printable token without spaces)")
    return key


def telegram_id(value: Any, name: str = "user_id") -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int Telegram ID, got {type(value).__name__}")
    if not 0 < value <= TELEGRAM_ID_MAX:
        raise ValueError(f"{name} must be a positive Telegram ID")
    return value


def path_id(value: Any, name: str) -> str:
    """An id put into a URL path: text without slashes and not a dot segment, then percent-encoded."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TypeError(f"{name} must be a string")
    text = str(value)
    if (
        not text
        or len(text) > 256
        or text in (".", "..")
        or "/" in text
        or "\\" in text
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in text)
    ):
        raise ValueError(f"{name} is not a valid id")
    return quote(text, safe="")


def bot_id(value: Any) -> int:
    return telegram_id(value, "bot_id")


_PROVIDER = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def provider_id(value: Any) -> str:
    if not isinstance(value, str) or not _PROVIDER.match(value):
        raise ValueError("provider must be a network id such as 'subgram' (see bot_sources())")
    return value


def idempotency_key(value: Optional[str]) -> str:
    if value is None:
        return "sdk-" + uuid.uuid4().hex
    if not isinstance(value, str) or not 8 <= len(value) <= 128 or not value.isascii() or not value.isprintable():
        raise ValueError("idempotency_key must be 8-128 printable ASCII characters")
    return value


def user_agent(extra: Optional[str] = None) -> str:
    agent = f"boostly-python/{__version__} python/{platform.python_version()} httpx/{httpx.__version__}"
    return f"{agent} {extra}" if extra else agent


def make_timeout(timeout: TimeoutTypes) -> httpx.Timeout:
    if timeout is None:
        return DEFAULT_TIMEOUT
    if isinstance(timeout, httpx.Timeout):
        return timeout
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 600:
        raise ValueError("timeout must be more than 0 and at most 600 seconds, or an httpx.Timeout")
    return httpx.Timeout(float(timeout), connect=min(5.0, float(timeout)))


def make_retry(retry: Union[RetryPolicy, int, bool, None]) -> RetryPolicy:
    if retry is None or retry is True:
        return RetryPolicy()
    if retry is False:
        return NO_RETRY
    if isinstance(retry, RetryPolicy):
        return retry
    if isinstance(retry, int):
        return RetryPolicy(max_attempts=retry)
    raise TypeError("retry must be a RetryPolicy, an int number of attempts, True or False")


# ── Failures ─────────────────────────────────────────────────────────────────────────────────────────────────


def _cause_chain(error: BaseException) -> List[BaseException]:
    seen: Set[int] = set()
    chain: List[BaseException] = []
    current: Optional[BaseException] = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def transport_error(error: httpx.TransportError, call: Call[Any]) -> BoostlyConnectionError:
    """Turn an httpx failure into an SDK error. ``sent=False`` only when the request surely never left."""
    where = {"method": call.method, "path": call.path, "idempotency_key": call.idempotency_key}
    if isinstance(error, (httpx.ConnectTimeout, httpx.PoolTimeout)):
        return BoostlyTimeoutError("timeout", "connection to Boostly timed out", sent=False, **where)
    if isinstance(error, httpx.TimeoutException):
        return BoostlyTimeoutError("timeout", "Boostly did not answer in time", sent=None, **where)
    if isinstance(error, httpx.ConnectError):
        chain = _cause_chain(error)
        if any(isinstance(e, ssl.SSLCertVerificationError) for e in chain):
            # A certificate that does not verify will not verify on the next attempt either.
            return BoostlyConnectionError(
                "tls_error", "TLS certificate of the server could not be verified", sent=False, retryable=False, **where
            )
        if any(isinstance(e, ssl.SSLError) for e in chain):
            return BoostlyConnectionError("tls_error", "TLS connection to Boostly failed", sent=False, **where)
        if any(isinstance(e, socket.gaierror) for e in chain):
            return BoostlyConnectionError(
                "dns_error", "the Boostly host name could not be resolved", sent=False, **where
            )
        return BoostlyConnectionError("network_error", "could not connect to Boostly", sent=False, **where)
    if isinstance(error, httpx.UnsupportedProtocol):
        return BoostlyConnectionError("network_error", "unsupported URL protocol", sent=False, retryable=False, **where)
    return BoostlyConnectionError("network_error", "the connection to Boostly failed", sent=None, **where)


def retry_after(headers: Mapping[str, str], now: Optional[float] = None) -> Optional[float]:
    value = headers.get("retry-after")
    if not value:
        return None
    value = value.strip()
    if value.isdecimal():
        return float(min(int(value), 86400))
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None or when.tzinfo is None:
        return None
    return max(0.0, min(86400.0, when.timestamp() - (time.time() if now is None else now)))


_STATUS_ERRORS: Dict[int, type] = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    422: ValidationError,
    429: RateLimitError,
}
_CODE_ERRORS: Dict[str, type] = {
    "insufficient_funds": InsufficientFundsError,
    "idempotency_conflict": IdempotencyConflictError,
}
_DETAIL_CODES = {404: "not_found", 405: "method_not_allowed"}


def api_error(status: int, body: Any, headers: Mapping[str, str], call: Call[Any]) -> BoostlyAPIError:
    code: Optional[str] = None
    fields: Any = ()
    server_retryable: Optional[bool] = None
    if isinstance(body, Mapping):
        error = body.get("error")
        if isinstance(error, Mapping):
            if isinstance(error.get("code"), str) and error["code"]:
                code = error["code"]
            if isinstance(error.get("fields"), list):
                fields = [f for f in error["fields"] if isinstance(f, list)]
            if isinstance(error.get("retryable"), bool):
                server_retryable = error["retryable"]
        elif "detail" in body:
            code = _DETAIL_CODES.get(status)
    code = code or f"http_{status}"
    cls = _CODE_ERRORS.get(code) or _STATUS_ERRORS.get(status) or (ServerError if status >= 500 else BoostlyAPIError)
    kwargs: Dict[str, Any] = dict(
        status=status,
        body=body,
        retry_after=retry_after(headers),
        method=call.method,
        path=call.path,
        idempotency_key=call.idempotency_key,
    )
    if server_retryable is not None:
        kwargs["retryable"] = server_retryable
    elif cls is BoostlyAPIError:
        kwargs["retryable"] = status == 408
    if cls is ValidationError:
        kwargs["fields"] = fields
    return cls(code, **kwargs)  # type: ignore[no-any-return]


def redirect_error(response: httpx.Response, call: Call[Any]) -> UnexpectedRedirectError:
    location = response.headers.get("location")
    # httpx already refused a Location it cannot parse; show only scheme, host and path of the target.
    shown = str(response.url.join(location).copy_with(query=None, fragment=None)) if location else None
    return UnexpectedRedirectError(
        "unexpected_redirect",
        "Boostly answered with a redirect; check base_url",
        location=shown,
        status=response.status_code,
        method=call.method,
        path=call.path,
        idempotency_key=call.idempotency_key,
    )


def decode(status: int, content: bytes, headers: Mapping[str, str], call: Call[Any]) -> Any:
    """Parse a complete answer, or raise the matching error."""
    body: Any = None
    if content.strip():
        try:
            import json

            body = json.loads(content)
        except ValueError:
            if 200 <= status < 300:
                raise UnexpectedResponseError(
                    "invalid_json",
                    "Boostly's answer is not valid JSON",
                    status=status,
                    method=call.method,
                    path=call.path,
                    idempotency_key=call.idempotency_key,
                ) from None
            body = None  # an HTML error page of a proxy: the status says enough
    if 200 <= status < 300:
        if body is None and not call.empty_ok:
            raise UnexpectedResponseError(
                "empty_response",
                "Boostly sent an empty answer",
                status=status,
                method=call.method,
                path=call.path,
                idempotency_key=call.idempotency_key,
            )
        try:
            return call.parse(body)
        except UnexpectedResponseError as error:
            error.status, error.method, error.path = status, call.method, call.path
            error.idempotency_key = call.idempotency_key
            raise
    raise api_error(status, body, headers, call)


def should_retry(error: BoostlyError, call: Call[Any], attempt: int, policy: RetryPolicy) -> Optional[float]:
    """Seconds to wait before repeating, or None to give up and raise."""
    if attempt >= policy.max_attempts or not error.retryable:
        return None
    if isinstance(error, BoostlyConnectionError):
        if not (call.safe or error.sent is False):
            return None
    elif not (isinstance(error, BoostlyAPIError) and call.safe and error.status in RETRY_STATUSES):
        return None
    if error.retry_after is not None and error.retry_after > policy.max_retry_after:
        return None
    return policy.delay(attempt, error.retry_after)


def request_headers(base: Mapping[str, str], call: Call[Any]) -> Dict[str, str]:
    headers = dict(base)
    headers.update(call.headers)
    if call.idempotency_key:
        headers["Idempotency-Key"] = call.idempotency_key
    return headers


def log_result(call: Call[Any], attempt: int, started: float, outcome: str) -> None:
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(
            "%s %s -> %s in %.0f ms (attempt %d)",
            call.method,
            call.path,
            outcome,
            (time.monotonic() - started) * 1000,
            attempt,
        )


def too_large(call: Call[Any]) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        "response_too_large",
        "Boostly's answer is larger than the SDK accepts",
        method=call.method,
        path=call.path,
        idempotency_key=call.idempotency_key,
    )


__all__ = ["RetryPolicy", "NO_RETRY", "DEFAULT_BASE_URL", "Call", "_parse"]
