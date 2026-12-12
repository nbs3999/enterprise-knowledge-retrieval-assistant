"""Pipeline version management: promote a version, roll back to the previous one. State is persisted to disk.

CLI:
    python -m reliability.rollback status
    python -m reliability.rollback promote v2
    python -m reliability.rollback rollback
"""
import json
import sys
import time

from rag.config import STATE_DIR

STATE_FILE = STATE_DIR / "active_version.json"
VERSIONS = ("v1", "v2", "v3")


class VersionManager:
    def __init__(self, path=STATE_FILE):
        self.path = path
        if not self.path.exists():
            self._write({"active": "v2", "history": [{"version": "v1", "at": 0}, {"version": "v2", "at": time.time()}]})

    def _read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    @property
    def active(self) -> str:
        return self._read()["active"]

    def history(self) -> list[dict]:
        return self._read()["history"]

    def promote(self, version: str) -> str:
        if version not in VERSIONS:
            raise ValueError(f"unknown version {version!r}; expected one of {VERSIONS}")
        state = self._read()
        if state["active"] != version:
            state["history"].append({"version": version, "at": time.time()})
            state["active"] = version
            self._write(state)
        return version

    def rollback(self) -> str:
        """Return to the previously active version. Raises if there is nothing to roll back to."""
        state = self._read()
        if len(state["history"]) < 2:
            raise RuntimeError("no earlier version to roll back to")
        state["history"].pop()
        state["active"] = state["history"][-1]["version"]
        self._write(state)
        return state["active"]


def main(argv: list[str]) -> None:
    vm = VersionManager()
    cmd = argv[0] if argv else "status"
    if cmd == "promote":
        print("active:", vm.promote(argv[1]))
    elif cmd == "rollback":
        print("rolled back; active:", vm.rollback())
    else:
        print("active:", vm.active, "| history:", [h["version"] for h in vm.history()])


if __name__ == "__main__":
    main(sys.argv[1:])
