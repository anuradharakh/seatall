"""S12b: every route that acts for a person reads the session cookie and nothing else.

The first test walks every route the API publishes, with no cookie and the old `user_id` URL parameter off, and fails for any route that does not answer
401, unless it is on the short list of public routes below. A route added later that forgets to ask who is calling fails here.
"""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import User
from app.db.session import session_scope
from app.security import sessions
from scripts.seed import set_login_passwords

PASSWORD = "test-password-123"

# Public on purpose: probes, the landing screen's one number, the sign-in routes, and Google's return trip (it carries a signed state).
PUBLIC = {
    ("GET", "/health"), ("GET", "/health/ready"), ("GET", "/api/stats/seated"),
    ("POST", "/api/auth/login"), ("POST", "/api/auth/logout"), ("GET", "/api/auth/me"),
    ("GET", "/calendar/google/callback"),
}
CHAT_BODY = {"user_id": "someone-else", "message": "hi", "group_id": "x"}


@pytest.fixture(scope="module")
def client(seeded):
    set_login_passwords(PASSWORD)
    return TestClient(__import__("main").app)


@pytest.fixture(autouse=True)
def no_url_fallback(monkeypatch):
    monkeypatch.setenv("SEATALL_ALLOW_USER_ID_PARAM", "false")


def every_route(client):
    spec = client.get("/openapi.json").json()["paths"]
    return [(m.upper(), p) for p, ops in spec.items() for m in ops if m in ("get", "post", "put", "patch", "delete")]


def signed_in(client, handle="beste"):
    c = TestClient(client.app)
    with session_scope() as s:
        email = s.scalar(select(User.email).where(User.handle == handle))
    assert c.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    return c


def test_every_route_but_the_public_ones_turns_away_someone_who_is_not_signed_in(client):
    routes = every_route(client)
    assert len(routes) > 60, "the route list looks too short to be the whole API"
    open_routes = []
    for method, path in routes:
        if (method, path) in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", "x", path)
        body = CHAT_BODY if path in ("/chat", "/chat/stream") else {}
        r = client.request(method, url, json=body if method in ("POST", "PUT", "PATCH") else None, params={"user_id": "someone-else"})
        if r.status_code != 401:
            open_routes.append(f"{method} {path} -> {r.status_code}")
    assert not open_routes, "routes that answer without a sign-in:\n  " + "\n  ".join(open_routes)


def test_the_public_list_is_really_public_and_nothing_else_is_on_it(client):
    paths = set(every_route(client))
    assert PUBLIC <= paths, f"public routes that no longer exist: {PUBLIC - paths}"
    assert client.get("/health").status_code == 200 and client.get("/api/stats/seated").status_code == 200


def test_the_cookie_decides_who_you_are_not_a_user_id_in_the_url(client):
    beste = signed_in(client, "beste")
    mine = beste.get("/api/me").json()
    other = beste.get("/api/me", params={"user_id": "00000000-0000-0000-0000-000000000000"}).json()
    assert other["id"] == mine["id"]                                              # the URL's id is ignored
    with session_scope() as s:
        alberto = str(s.scalar(select(User.id).where(User.handle == "alberto")))
    assert beste.get("/api/me", params={"user_id": alberto}).json()["id"] == mine["id"]    # a real person's id gets you nothing


def test_the_routes_with_a_person_in_the_path_only_answer_for_yourself(client):
    beste = signed_in(client, "beste")
    me = beste.get("/api/me").json()["id"]
    with session_scope() as s:
        alberto = str(s.scalar(select(User.id).where(User.handle == "alberto")))
    assert beste.get(f"/users/{me}/calendar/status").status_code == 200
    assert beste.get(f"/users/{alberto}/calendar/status").status_code == 403
    assert beste.post(f"/users/{alberto}/calendar/disconnect").status_code == 403
    assert beste.get(f"/users/{alberto}").status_code == 403 and beste.get(f"/users/{alberto}/groups").status_code == 403


def test_the_list_of_everyone_needs_a_sign_in(client):
    assert client.get("/users").status_code == 401
    assert len(signed_in(client).get("/users").json()) >= 12


def test_the_chat_is_sent_as_the_signed_in_person_whatever_the_body_says(client, monkeypatch):
    seen = {}
    import app.agents.runner as runner
    monkeypatch.setattr(runner, "run_agent", lambda user_id, group_id, message, tz=None, **k: seen.update(user=user_id) or {"reply": "ok", "places": []})
    beste = signed_in(client, "beste")
    me = beste.get("/api/me").json()["id"]
    assert beste.post("/chat", json={**CHAT_BODY, "user_id": "someone-else"}).status_code == 200
    assert seen["user"] == me


def test_a_signed_out_cookie_stops_working_on_the_next_request(client):
    c = signed_in(client)
    assert c.get("/api/me").status_code == 200
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401


def test_the_api_docs_are_off_in_production(monkeypatch):
    import importlib, main
    monkeypatch.setenv("SEATALL_ENV", "prod")
    monkeypatch.setenv("SEATALL_OAUTH_STATE_SECRET", "x" * 40)
    reloaded = importlib.reload(main)
    try:
        c = TestClient(reloaded.app)
        assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
    finally:
        monkeypatch.delenv("SEATALL_ENV")
        importlib.reload(main)
