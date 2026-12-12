"""Failure injection so fallback behaviour can be simulated live (UI buttons, CLI demo, tests).

Component names: "retriever:v1", "retriever:v2", "llm:<model id>", or "llm:*" for every model.
Modes: "error" raises immediately, "timeout" raises a TimeoutError as a hung call would after its deadline.
"""
import threading


class InjectedFailure(RuntimeError):
    pass


class FailureInjector:
    def __init__(self):
        self._active: dict[str, str] = {}
        self._lock = threading.Lock()

    def enable(self, component: str, mode: str = "error") -> None:
        with self._lock:
            self._active[component] = mode

    def disable(self, component: str) -> None:
        with self._lock:
            self._active.pop(component, None)

    def clear(self) -> None:
        with self._lock:
            self._active.clear()

    def active(self) -> dict[str, str]:
        with self._lock:
            return dict(self._active)

    def check(self, component: str) -> None:
        """Raise if a failure is injected for this component (or its wildcard)."""
        with self._lock:
            mode = self._active.get(component) or self._active.get(component.split(":")[0] + ":*")
        if mode == "timeout":
            raise TimeoutError(f"injected timeout in {component}")
        if mode:
            raise InjectedFailure(f"injected failure in {component}")


FAILURES = FailureInjector()
