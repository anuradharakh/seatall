"""S8b gate: a message posted by one member reaches other members' open streams live.

Runs a real API process (own LISTEN connection) against the test database.
Run with local Postgres up:  make test-db
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

from scripts.seed import sid

API_DIR = Path(__file__).resolve().parents[2]
ALBERTO = str(sid("user", "alberto"))
GROUP_CHAT = str(sid("group-chat", "dinner_duo"))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_server(db_url: str, heartbeat: str = "25", url_user: bool = True) -> tuple[subprocess.Popen, str]:
    port = _free_port()
    env = {**os.environ, "DATABASE_URL": db_url, "SEATALL_HEARTBEAT_SECONDS": heartbeat,
           "SEATALL_ALLOW_USER_ID_PARAM": "true" if url_user else "false"}          # these tests name the user in the URL; the sign-in tests cover the cookie
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", str(port)], cwd=API_DIR,
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(url + "/health", timeout=1).is_success:
                time.sleep(0.5)   # let the LISTEN connection come up
                return proc, url
        except httpx.HTTPError:
            time.sleep(0.25)
    proc.kill()
    pytest.fail("API did not start")


class Listener:
    """An open /api/me/stream in a thread; collects raw SSE lines."""

    def __init__(self, url, user, last_event_id=None):
        self.lines, self.stop = [], threading.Event()
        headers = {"Last-Event-ID": str(last_event_id)} if last_event_id is not None else {}
        self.thread = threading.Thread(target=self._run, args=(f"{url}/api/me/stream", user, headers), daemon=True)
        self.thread.start()

    def _run(self, url, user, headers):
        try:
            with httpx.stream("GET", url, params={"user_id": user}, headers=headers, timeout=None) as r:
                for line in r.iter_lines():
                    self.lines.append(line)
                    if self.stop.is_set():
                        return
        except httpx.HTTPError:
            pass

    def messages(self):
        return [json.loads(l[6:]) for l in self.lines if l.startswith("data: ")]

    def wait_for(self, predicate, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            if predicate(self):
                return True
            time.sleep(0.05)
        return False


@pytest.fixture(scope="module")
def server(seeded, test_db_url):
    proc, url = start_server(test_db_url, heartbeat="1")
    yield url
    proc.terminate()


@pytest.fixture(scope="module")
def other_member(seeded):
    from sqlalchemy import select
    from app.db.models import Conversation, GroupMember
    from app.db.session import session_scope
    with session_scope() as s:
        gid = s.scalar(select(Conversation.group_id).where(Conversation.id == uuid.UUID(GROUP_CHAT)))
        return str(s.scalar(select(GroupMember.user_id).where(GroupMember.group_id == gid, GroupMember.user_id != uuid.UUID(ALBERTO))))


def post(url, user, text, **extra):
    return httpx.post(f"{url}/api/conversations/{GROUP_CHAT}/messages", params={"user_id": user},
                      json={"text": text, **extra}).json()["message"]


def test_a_post_reaches_the_other_member_live_and_not_outsiders(server, other_member):
    friend, outsider = Listener(server, other_member), Listener(server, str(sid("user", "diego")))
    time.sleep(0.5)
    sent = time.time()
    msg = post(server, ALBERTO, "live hello")
    assert friend.wait_for(lambda l: any(m["id"] == msg["id"] for m in l.messages()), timeout=1.0)
    assert time.time() - sent < 1.0                                    # "< 1 s" from the plan
    got = next(m for m in friend.messages() if m["id"] == msg["id"])
    assert (got["text"], got["sender_name"]) == ("live hello", "Alberto")
    assert f"id: {msg['id']}" in friend.lines and "event: message" in friend.lines
    time.sleep(0.5)
    assert outsider.messages() == []                                   # not a member: never sees it
    friend.stop.set(); outsider.stop.set()


def test_heartbeat_keeps_an_idle_stream_alive(server):
    idle = Listener(server, ALBERTO)
    assert idle.wait_for(lambda l: ": ping" in l.lines, timeout=3.0)    # server runs with a 1 s heartbeat
    idle.stop.set()


def test_reconnect_replays_what_was_missed(server, other_member):
    first = post(server, ALBERTO, "before the drop")
    post(server, ALBERTO, "missed 1")
    last = post(server, ALBERTO, "missed 2")
    back = Listener(server, other_member, last_event_id=first["id"])
    assert back.wait_for(lambda l: any(m["id"] == last["id"] for m in l.messages()))
    texts = [m["text"] for m in back.messages()]
    assert texts[:2] == ["missed 1", "missed 2"] and "before the drop" not in texts
    back.stop.set()


def test_unknown_user_cannot_open_a_stream(server):
    assert httpx.get(f"{server}/api/me/stream", params={"user_id": str(uuid.uuid4())}, timeout=3).status_code == 403


def test_the_stream_opens_with_the_session_cookie_and_not_without_one(seeded, test_db_url):
    """A real API process with the old user_id fallback off (as in production): the cookie alone opens the stream."""
    from sqlalchemy import select
    from app.db.models import User
    from app.db.session import session_scope
    from scripts.seed import set_login_passwords
    set_login_passwords("test-password-123")
    with session_scope() as s:
        email = s.scalar(select(User.email).where(User.handle == "alberto"))
    proc, url = start_server(test_db_url, heartbeat="1", url_user=False)
    try:
        with httpx.Client(base_url=url, timeout=5) as c:
            assert c.post("/api/auth/login", json={"email": email, "password": "test-password-123"}).status_code == 200
            with c.stream("GET", "/api/me/stream") as r:
                assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        assert httpx.get(f"{url}/api/me/stream", timeout=3).status_code == 401
        assert httpx.get(f"{url}/api/me/stream", params={"user_id": ALBERTO}, timeout=3).status_code == 401      # the URL alone is not enough
    finally:
        proc.terminate()


def test_a_post_on_one_server_reaches_a_member_connected_to_another(seeded, test_db_url, other_member):
    """What Cloud Run does with several instances: LISTEN/NOTIFY carries the message across."""
    proc_a, url_a = start_server(test_db_url)
    proc_b, url_b = start_server(test_db_url)
    try:
        assert url_a != url_b
        on_b = Listener(url_b, other_member)
        time.sleep(0.5)
        msg = post(url_a, ALBERTO, "posted on server A")
        assert on_b.wait_for(lambda l: any(m["id"] == msg["id"] for m in l.messages()), timeout=2.0)
        on_b.stop.set()
    finally:
        proc_a.terminate()
        proc_b.terminate()
