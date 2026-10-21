"""Lightweight JSON-file store (copied from apps/archive/muse_a2a and adapted).

Document layout::

    {
      "users":    {"user_001": {"display_name": "Alberto", "events": [...]}, ...},
      "contexts": {"<contextId>": "user_001", ...},
      "replies":  {"user_001:<messageId>": <A2A reply>, ...},
      "audit_log": [{audit_id, at, type, outcome, ...}, ...]
    }

Every operation re-reads the file and atomically replaces it, so the server
and the simulator can share it. Fine for four users; not a database.
"""

import json
import os
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import InternalUser


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JsonStore:
    def __init__(self, path: Path, users: Iterable[InternalUser]):
        self.path = Path(path)
        self._users = tuple(users)
        self._lock = threading.RLock()
        with self._transaction():
            pass  # create the file and add any newly configured users

    def display_name(self, user_id: str) -> str:
        return self._snapshot()["users"][user_id]["display_name"]

    def events_for(self, user_id: str) -> list[dict[str, Any]]:
        return self._snapshot()["users"][user_id]["events"]

    def stored_reply(self, user_id: str, message_id: str) -> dict[str, Any] | None:
        return self._snapshot()["replies"].get(f"{user_id}:{message_id}")

    def context_owner(self, context_id: str) -> str | None:
        return self._snapshot()["contexts"].get(context_id)

    def commit_message(
        self,
        *,
        user_id: str,
        message_id: str,
        context_id: str,
        events: list[dict[str, Any]],
        audit: dict[str, Any],
        make_reply: Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]],
    ) -> dict[str, Any]:
        """Save new events, the reply, and the audit entry in one write.

        An event already saved for the user (same title and date) counts as a
        duplicate. ``make_reply(saved, duplicates)`` builds the reply.
        """
        with self._transaction() as doc:
            user = doc["users"][user_id]
            seen = {_dedupe_key(event) for event in user["events"]}
            saved, duplicates = [], []
            for event in events:
                key = _dedupe_key(event)
                (duplicates if key in seen else saved).append(event)
                seen.add(key)
            reply = make_reply(saved, duplicates)
            user["events"].extend(saved)
            doc["contexts"][context_id] = user_id
            doc["replies"][f"{user_id}:{message_id}"] = reply
            doc["audit_log"].append(
                {**_stamp(audit), "event_ids": [event["event_id"] for event in saved],
                 "duplicates": len(duplicates)}
            )
        return reply

    def append_audit(self, entry: dict[str, Any]) -> dict[str, Any]:
        record = _stamp(entry)
        with self._transaction() as doc:
            doc["audit_log"].append(record)
        return record

    def audit_log(self, user_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        entries = self._snapshot()["audit_log"]
        if user_id is not None:
            entries = [entry for entry in entries if entry.get("user_id") == user_id]
        return entries[-limit:]

    def summary(self) -> dict[str, Any]:
        doc = self._snapshot()
        return {
            "store_path": str(self.path),
            "users": {uid: {"display_name": u["display_name"], "events": len(u["events"])}
                      for uid, u in doc["users"].items()},
            "audit_entries": len(doc["audit_log"]),
        }

    def reset(self) -> None:
        with self._transaction() as doc:
            for user in doc["users"].values():
                user["events"].clear()
            doc["contexts"].clear()
            doc["replies"].clear()
            doc["audit_log"].clear()

    # --- file I/O ----------------------------------------------------------------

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
        for key in ("contexts", "replies"):
            doc.setdefault(key, {})
        doc.setdefault("audit_log", [])
        for user in self._users:
            users.setdefault(user.user_id, {"display_name": user.display_name, "events": []})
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


def _stamp(entry: dict[str, Any]) -> dict[str, Any]:
    return {"audit_id": entry.get("audit_id") or str(uuid4()), "at": utc_now_iso(), **entry}


def _dedupe_key(event: dict[str, Any]) -> tuple[str, str | None]:
    return (event["title"].casefold(), event.get("start_date"))
