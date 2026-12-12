"""Lenient, typed reading of JSON answers.

New fields Boostly adds later are kept in ``raw`` and never break parsing. A missing *required* field or a field of
the wrong type raises :class:`UnexpectedResponseError` naming the field, instead of a ``KeyError`` deep in your code.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Mapping, Type, TypeVar

from .errors import UnexpectedResponseError

T = TypeVar("T")
_MISSING: Any = object()


def fail(where: str, why: str) -> UnexpectedResponseError:
    return UnexpectedResponseError("invalid_response", f"unexpected answer from Boostly: {where} {why}")


def mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise fail(where, f"must be an object, got {type(value).__name__}")
    return value


def sequence(value: Any, where: str) -> List[Any]:
    if not isinstance(value, list):
        raise fail(where, f"must be a list, got {type(value).__name__}")
    return value


def _check(value: Any, kind: Type[Any], where: str) -> Any:
    if kind is int:
        # bool is an int in Python; a float is never accepted where Boostly sends integer minor units.
        if isinstance(value, bool) or not isinstance(value, int):
            raise fail(where, f"must be an integer, got {type(value).__name__}")
        return value
    if kind is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise fail(where, f"must be a number, got {type(value).__name__}")
        return float(value)
    if kind is str:
        if not isinstance(value, str):
            raise fail(where, f"must be a string, got {type(value).__name__}")
        return value
    if kind is bool:
        if not isinstance(value, bool):
            raise fail(where, f"must be true or false, got {type(value).__name__}")
        return value
    if kind is dict:
        return dict(mapping(value, where))
    if kind is list:
        return list(sequence(value, where))
    raise TypeError(kind)  # pragma: no cover - programming error


def req(data: Mapping[str, Any], key: str, kind: Type[T], where: str) -> T:
    value = data.get(key, _MISSING)
    if value is _MISSING or value is None:
        raise fail(f"{where}.{key}", "is missing")
    return _check(value, kind, f"{where}.{key}")  # type: ignore[no-any-return]


def opt(data: Mapping[str, Any], key: str, kind: Type[T], where: str, default: Any = None) -> Any:
    value = data.get(key, _MISSING)
    if value is _MISSING or value is None:
        return default
    return _check(value, kind, f"{where}.{key}")


def items(
    data: Mapping[str, Any], key: str, parse: Callable[[Any, str], T], where: str, required: bool = False
) -> List[T]:
    value = data.get(key, _MISSING)
    if value is _MISSING or value is None:
        if required:
            raise fail(f"{where}.{key}", "is missing")
        return []
    return [parse(item, f"{where}.{key}[{i}]") for i, item in enumerate(sequence(value, f"{where}.{key}"))]


def str_list(data: Mapping[str, Any], key: str, where: str) -> List[str]:
    return items(data, key, lambda v, w: _check(v, str, w), where)


def str_map(data: Mapping[str, Any], key: str, where: str) -> Dict[str, str]:
    value = opt(data, key, dict, where, {})
    return {str(k): _check(v, str, f"{where}.{key}.{k}") for k, v in value.items()}
