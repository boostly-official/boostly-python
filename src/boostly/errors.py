"""Errors raised by the Boostly SDK.

Every error is a :class:`BoostlyError`. Catch the narrow classes when you need to react differently::

    try:
        result = client.check(user_id, task_id)
    except boostly.RateLimitError as error:
        await asyncio.sleep(error.retry_after or 1)
    except boostly.BoostlyConnectionError:
        ...  # Boostly is unreachable: try again later
    except boostly.BoostlyError as error:
        log.warning("Boostly refused: %s", error.code)

Error messages and attributes never contain API keys, request headers or request bodies.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Type

__all__ = [
    "BoostlyError",
    "BoostlyConnectionError",
    "BoostlyTimeoutError",
    "BoostlyAPIError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "InsufficientFundsError",
    "IdempotencyConflictError",
    "ValidationError",
    "RateLimitError",
    "ServerError",
    "UnexpectedResponseError",
    "UnexpectedRedirectError",
    "WebhookSignatureError",
]


class BoostlyError(Exception):
    """Base class of every SDK error.

    Attributes:
        code: Boostly's machine-readable error code (``"not_found"``, ``"rate_limited"``…) or an SDK code
            (``"network_error"``, ``"timeout"``, ``"invalid_response"``…).
        status: HTTP status of the answer, or ``None`` when no answer was received.
        retryable: ``True`` when repeating the same request later can succeed (limits, server errors, network).
        retry_after: seconds the server asked to wait (``Retry-After``), if any.
        method, path: the request that failed (the path without query string).
        idempotency_key: for money operations, the key that was sent. Repeat the call with the same key to
            find out whether the first attempt went through, without the risk of a second charge.
    """

    code: str
    status: Optional[int]
    retryable: bool
    retry_after: Optional[float]
    method: Optional[str]
    path: Optional[str]
    idempotency_key: Optional[str]

    def __init__(
        self,
        code: str,
        message: Optional[str] = None,
        *,
        status: Optional[int] = None,
        retryable: bool = False,
        retry_after: Optional[float] = None,
        method: Optional[str] = None,
        path: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> None:
        self.code = code
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after
        self.method = method
        self.path = path
        self.idempotency_key = idempotency_key
        text = message or code
        if status is not None:
            text = f"{text} (HTTP {status})"
        if method and path:
            text = f"{text} [{method} {path}]"
        super().__init__(text)

    def __reduce__(self) -> Any:  # pickling keeps the attributes (multiprocessing, task queues)
        return (
            _rebuild,
            (
                type(self),
                self.code,
                self.status,
                self.retryable,
                self.retry_after,
                self.method,
                self.path,
                self.idempotency_key,
                self.__dict__.copy(),
            ),
        )


def _rebuild(
    cls: Type[BoostlyError],
    code: str,
    status: Optional[int],
    retryable: bool,
    retry_after: Optional[float],
    method: Optional[str],
    path: Optional[str],
    key: Optional[str],
    extra: Dict[str, Any],
) -> BoostlyError:
    error: BoostlyError = cls.__new__(cls)
    BoostlyError.__init__(
        error,
        code,
        status=status,
        retryable=retryable,
        retry_after=retry_after,
        method=method,
        path=path,
        idempotency_key=key,
    )
    error.__dict__.update(extra)
    return error


class BoostlyConnectionError(BoostlyError):
    """No answer from Boostly: no internet, DNS or TLS failure, connection refused or reset. Always retryable.

    ``sent`` is ``False`` when the request certainly never reached the server (the connection was not established);
    ``True`` or ``None`` means it may have been processed.
    """

    sent: Optional[bool]

    def __init__(
        self, code: str = "network_error", message: Optional[str] = None, *, sent: Optional[bool] = None, **kwargs: Any
    ) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(code, message, **kwargs)
        self.sent = sent


class BoostlyTimeoutError(BoostlyConnectionError):
    """Boostly did not answer in time (connect, read, write or pool timeout)."""

    def __init__(self, code: str = "timeout", message: Optional[str] = None, **kwargs: Any) -> None:
        super().__init__(code, message, **kwargs)


class BoostlyAPIError(BoostlyError):
    """Boostly answered with an error status. ``body`` is the parsed JSON answer (or ``None``)."""

    body: Any

    def __init__(self, code: str, message: Optional[str] = None, *, body: Any = None, **kwargs: Any) -> None:
        super().__init__(code, message, **kwargs)
        self.body = body


class BadRequestError(BoostlyAPIError):
    """HTTP 400."""


class AuthenticationError(BoostlyAPIError):
    """HTTP 401: the key is missing, wrong, revoked, or its account is blocked. Do not retry with the same key."""


class PermissionDeniedError(BoostlyAPIError):
    """HTTP 403: the key is valid but may not do this."""


class NotFoundError(BoostlyAPIError):
    """HTTP 404: no such task, campaign or bot for this key (or the route does not exist)."""


class ConflictError(BoostlyAPIError):
    """HTTP 409: the request is valid but the current state forbids it (code says why)."""


class InsufficientFundsError(ConflictError):
    """HTTP 409 ``insufficient_funds``: not enough available balance."""


class IdempotencyConflictError(ConflictError):
    """HTTP 409 ``idempotency_conflict``: this Idempotency-Key was already used for a different request."""


class ValidationError(BoostlyAPIError):
    """HTTP 422 (``invalid_request`` and others). ``fields`` lists the rejected fields as paths."""

    fields: Sequence[Sequence[Any]]

    def __init__(
        self, code: str, message: Optional[str] = None, *, fields: Sequence[Sequence[Any]] = (), **kwargs: Any
    ) -> None:
        super().__init__(code, message, **kwargs)
        self.fields = tuple(tuple(f) for f in fields)


class RateLimitError(BoostlyAPIError):
    """HTTP 429 (``rate_limited`` or ``busy``): wait ``retry_after`` seconds."""

    def __init__(self, code: str, message: Optional[str] = None, **kwargs: Any) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(code, message, **kwargs)


class ServerError(BoostlyAPIError):
    """HTTP 5xx: Boostly or a proxy in front of it failed. Retryable."""

    def __init__(self, code: str, message: Optional[str] = None, **kwargs: Any) -> None:
        kwargs.setdefault("retryable", True)
        super().__init__(code, message, **kwargs)


class UnexpectedResponseError(BoostlyError):
    """The answer is not what this SDK version understands: not JSON, empty, or a different structure."""


class UnexpectedRedirectError(UnexpectedResponseError):
    """Boostly answered with a redirect. The SDK never follows redirects, so your key is not sent anywhere else.
    Check ``base_url``. ``location`` is the redirect target without its query string."""

    location: Optional[str]

    def __init__(
        self,
        code: str = "unexpected_redirect",
        message: Optional[str] = None,
        *,
        location: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(code, message, **kwargs)
        self.location = location


class WebhookSignatureError(BoostlyError):
    """A webhook request whose signature or timestamp does not verify. Answer it with HTTP 400 and ignore it."""

    def __init__(self, code: str = "invalid_signature", message: Optional[str] = None, **kwargs: Any) -> None:
        super().__init__(code, message, **kwargs)
