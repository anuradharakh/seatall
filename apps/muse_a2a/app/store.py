"""Lightweight JSON-file state store for the four internal test users.

Document layout::

    {
      "users": {
        "user_001": {
          "display_name": "Alberto",
          "home_city": "Chicago, IL",
          "connection": null | {muse_agent_id, scopes, grant_id, issuer,
                                grant_expires_at, connected_at}
        },
        ...
      },
      "audit_log": [{audit_id, at, type, user_id, outcome, ...}, ...]
    }

Every operation reads the file, applies its change, and atomically replaces the
file. The API server and the trigger script can therefore share one store
without overwriting each other's writes. That is enough for four users; it is
not a substitute for a database.
"""

import json
import os
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import InternalUser, get_settings
from app.errors import A2AError
from app.schemas import MuseConnection


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JsonStore:
    def __init__(self, path: Path, users: Iterable[InternalUser]):
        self.path = Path(path)
        self._users = tuple(users)
        self._lock = threading.RLock()
        with self._transaction():
            pass  # create the file and add any newly configured users

    # --- users and connections ---------------------------------------------

    def get_user(self, user_id: str) -> dict[str, Any]:
        users = self._snapshot()["users"]
        if user_id not in users:
            raise A2AError(404, "unknown_user", f"{user_id!r} is not one of the configured test users.")
        return {"user_id": user_id, **users[user_id]}

    def get_connection(self, user_id: str) -> MuseConnection | None:
        raw = self.get_user(user_id)["connection"]
        return MuseConnection.model_validate(raw) if raw else None

    def save_connection(self, user_id: str, connection: MuseConnection) -> None:
        """Save or replace a user's connection.

        A Muse agent represents one person, so it may be linked to only one
        platform user at a time.
        """
        with self._transaction() as doc:
            for other_id, other in doc["users"].items():
                linked = (other["connection"] or {}).get("muse_agent_id")
                if other_id != user_id and linked == connection.muse_agent_id:
                    raise A2AError(
                        409,
                        "muse_agent_already_linked",
                        f"Muse agent {connection.muse_agent_id!r} is already linked to another user.",
                    )
            doc["users"][user_id]["connection"] = connection.model_dump(mode="json")

    # --- audit trail ---------------------------------------------------------

    def append_audit(self, entry: dict[str, Any]) -> dict[str, Any]:
        record = {"audit_id": str(uuid4()), "at": utc_now_iso(), **entry}
        with self._transaction() as doc:
            doc["audit_log"].append(record)
        return record

    def audit_log(self, user_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Most recent entries, oldest first."""
        entries = self._snapshot()["audit_log"]
        if user_id is not None:
            entries = [entry for entry in entries if entry.get("user_id") == user_id]
        return entries[-limit:]

    # --- development helpers -------------------------------------------------

    def summary(self) -> dict[str, Any]:
        doc = self._snapshot()
        return {
            "store_path": str(self.path),
            "users": [{"user_id": user_id, **user} for user_id, user in doc["users"].items()],
            "audit_entries": len(doc["audit_log"]),
        }

    def reset(self) -> None:
        """Drop all connections and audit entries; keep the configured users."""
        with self._transaction() as doc:
            for user in doc["users"].values():
                user["connection"] = None
            doc["audit_log"].clear()

    # --- file I/O --------------------------------------------------------------

    def _snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._read()

    @contextmanager
    def _transaction(self) -> Iterator[dict[str, Any]]:
        """Read, let the caller mutate, then write. Nothing is written if it raises."""
        with self._lock:
            doc = self._read()
            yield doc
            self._write(doc)

    def _read(self) -> dict[str, Any]:
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            doc = {}
        users = doc.setdefault("users", {})
        doc.setdefault("audit_log", [])
        for user in self._users:
            users.setdefault(
                user.user_id,
                {"display_name": user.display_name, "home_city": user.home_city, "connection": None},
            )
        return doc

    def _write(self, doc: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.tmp")
        tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                # OneDrive sync and antivirus can briefly lock the file on Windows.
                if attempt == 4:
                    raise
                time.sleep(0.1)


@lru_cache
def get_store() -> JsonStore:
    settings = get_settings()
    return JsonStore(settings.store_path, settings.internal_users)
