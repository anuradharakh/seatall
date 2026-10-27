"""JSON-file store: events per user plus a log of every delivery (copied pattern).

    {
      "users": {"user_001": {"events": [...]}, ...},
      "deliveries": [{delivery_id, at, user_id, outcome, content_type, raw_body, ...}, ...]
    }
"""

import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import INTERNAL_USERS


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JsonStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def save_delivery(self, user_id: str, delivery: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
        """Store new events (skipping same title + date duplicates) and log the delivery."""
        delivery_id = str(uuid4())
        with self._transaction() as doc:
            existing = doc["users"][user_id]["events"]
            seen = {_key(event) for event in existing}
            saved, duplicates = [], []
            for event in events:
                record = {"event_id": str(uuid4()), "delivery_id": delivery_id, "received_at": utc_now_iso(), **event}
                (duplicates if _key(record) in seen else saved).append(record)
                seen.add(_key(record))
            existing.extend(saved)
            doc["deliveries"].append({
                "delivery_id": delivery_id, "at": utc_now_iso(), "user_id": user_id, **delivery,
                "event_ids": [event["event_id"] for event in saved], "duplicates": len(duplicates),
            })
        return {"delivery_id": delivery_id, "saved": saved, "duplicates": duplicates}

    def log_rejection(self, delivery: dict[str, Any]) -> None:
        with self._transaction() as doc:
            doc["deliveries"].append({"delivery_id": str(uuid4()), "at": utc_now_iso(), **delivery})

    def events_for(self, user_id: str) -> list[dict[str, Any]]:
        return self._snapshot()["users"][user_id]["events"]

    def deliveries_for(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return [d for d in self._snapshot()["deliveries"] if d.get("user_id") == user_id][-limit:]

    def _snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._read()

    @contextmanager
    def _transaction(self) -> Iterator[dict[str, Any]]:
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
        doc.setdefault("deliveries", [])
        for user_id in INTERNAL_USERS:
            users.setdefault(user_id, {"events": []})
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


def _key(event: dict[str, Any]) -> tuple[str, str | None]:
    return (event["title"].casefold(), event.get("start_date"))
