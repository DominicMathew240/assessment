"""Per-request accounting of outbound geocoding and routing HTTP calls."""

from __future__ import annotations

from contextvars import ContextVar

_COUNTER: ContextVar[dict[str, int] | None] = ContextVar("external_api_calls", default=None)


def reset_call_counter() -> dict[str, int]:
    counter = {"geocoding": 0, "routing": 0, "total": 0}
    _COUNTER.set(counter)
    return counter


def get_call_counter() -> dict[str, int]:
    counter = _COUNTER.get()
    if counter is None:
        counter = reset_call_counter()
    return counter


def record_call(kind: str) -> None:
    counter = get_call_counter()
    counter[kind] = counter.get(kind, 0) + 1
    counter["total"] = counter.get("geocoding", 0) + counter.get("routing", 0)
