"""Fallback chains: try candidates in order; record every failure so it can be displayed.

Retriever chain: active version -> the other version.
Generation chain: routed model -> the other model -> extractive answer (no LLM, always available).
"""
import concurrent.futures
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ChainResult:
    value: Any
    used: str
    events: list[str] = field(default_factory=list)  # human-readable fallback log


def call_with_timeout(fn: Callable[[], Any], timeout: float) -> Any:
    """Run fn in a worker thread and raise TimeoutError if it does not finish in `timeout` seconds."""
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(fn)
    try:
        return fut.result(timeout=timeout)
    finally:
        ex.shutdown(wait=False)


def run_chain(candidates: list[tuple[str, Callable[[], Any]]], timeout: float) -> ChainResult:
    """Try each (name, callable) in order. The first success wins. If all fail, re-raise the last error."""
    events, last_exc = [], None
    for name, fn in candidates:
        try:
            value = call_with_timeout(fn, timeout)
            if events:
                events.append(f"FALLBACK activated: served by {name}")
            return ChainResult(value, name, events)
        except Exception as e:  # noqa: BLE001 — any failure triggers the next candidate
            last_exc = e
            events.append(f"{name} failed ({type(e).__name__}: {str(e)[:100]})")
    raise RuntimeError(f"all candidates failed: {events}") from last_exc
