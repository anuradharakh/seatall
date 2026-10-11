"""The bell: list, unread count, mark read, and only ever your own."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Notification
from app.db.session import session_scope
from scripts.seed import sid

ANU, BESTE = str(sid("user", "anu")), str(sid("user", "beste"))


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    with session_scope() as s:
        start = datetime.now(timezone.utc) - timedelta(minutes=10)
        for i, (who, body) in enumerate([(ANU, "first"), (ANU, "second"), (ANU, "third"), (BESTE, "not for Anu")]):
            s.add(Notification(user_id=who, type="booking_cancelled", body=body, created_at=start + timedelta(minutes=i)))
    return TestClient(app)


def bell(client, user):
    return client.get("/api/me/notifications", params={"user_id": user}).json()


def test_the_bell_lists_only_my_alerts_newest_first_with_an_unread_count(client):
    out = bell(client, ANU)
    assert out["unread"] == 3 and [n["body"] for n in out["notifications"]] == ["third", "second", "first"]
    assert bell(client, BESTE)["unread"] == 1
    assert bell(client, "nobody") == {"unread": 0, "notifications": []}


def test_marking_some_read_leaves_the_rest_and_never_touches_other_peoples(client):
    first, second, third = (n["id"] for n in reversed(bell(client, ANU)["notifications"]))
    assert client.post("/api/me/notifications/read", params={"user_id": ANU}, json={"ids": [first]}).json() == {"unread": 2}
    assert client.post("/api/me/notifications/read", params={"user_id": BESTE}, json={"ids": [second]}).json() == {"unread": 1}
    assert bell(client, ANU)["unread"] == 2                        # Beste could not mark Anu's alert

    assert client.post("/api/me/notifications/read", params={"user_id": ANU}, json={}).json() == {"unread": 0}
    out = bell(client, ANU)
    assert out["unread"] == 0 and all(n["read_at"] for n in out["notifications"])
    assert bell(client, BESTE)["unread"] == 1                      # everyone else's stay unread
