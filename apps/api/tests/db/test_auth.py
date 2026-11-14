"""Sign in with an email and a password (S12): the cookie session, the lockout, and who a request is from."""

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import User, UserSession
from app.db.session import session_scope
from app.security import sessions
from app.security.current_user import current_user_id
from scripts.seed import LOGIN_HANDLES, set_login_passwords

PASSWORD = "test-password-123"
EMAIL = {"alberto": "alberto@example.com", "beste": "beste@example.com", "maya": "maya@example.com"}


@pytest.fixture(scope="module")
def client(seeded):
    set_login_passwords(PASSWORD)                    # alberto, anu, beste, minhae, sam; maya (invented) gets none
    return TestClient(__import__("main").app)


def login(client, email="alberto@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def user_row(handle):
    with session_scope() as s:
        u = s.scalar(select(User).where(User.handle == handle))
        return {"failed": u.failed_login_count, "locked_until": u.locked_until, "last_login_at": u.last_login_at, "hash": u.password_hash}


def reset(handle):
    with session_scope() as s:
        u = s.scalar(select(User).where(User.handle == handle))
        u.failed_login_count, u.locked_until = 0, None


def test_only_the_five_people_have_a_password_and_it_is_stored_hashed(client):
    with session_scope() as s:
        have = {u.handle for u in s.scalars(select(User).where(User.password_hash.is_not(None)))}
    assert have == set(LOGIN_HANDLES)
    assert user_row("alberto")["hash"].startswith("$argon2id$") and PASSWORD not in user_row("alberto")["hash"]


def test_a_right_password_signs_in_and_sets_a_http_only_cookie(client):
    r = login(client)
    assert r.status_code == 200 and r.json()["user"]["handle"] == "alberto" and "password" not in str(r.json()).lower()
    cookie = r.headers["set-cookie"].lower()
    assert sessions.COOKIE_NAME in cookie and "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert user_row("alberto")["last_login_at"] is not None


def test_the_session_table_keeps_a_hash_of_the_token_never_the_token(client):
    token = login(client).cookies.get(sessions.COOKIE_NAME)
    with session_scope() as s:
        hashes = [r.refresh_token_hash for r in s.scalars(select(UserSession))]
    assert token and token not in hashes and sessions._digest(token) in hashes


def test_me_says_who_is_signed_in_and_logout_ends_it(client):
    c = TestClient(client.app)
    assert c.get("/api/auth/me").status_code == 401
    login(c, "beste@example.com")
    assert c.get("/api/auth/me").json()["user"]["handle"] == "beste"
    assert c.post("/api/auth/logout").json() == {"ok": True}
    assert c.get("/api/auth/me").status_code == 401


def test_a_signed_out_token_no_longer_works_even_if_someone_kept_it(client):
    c = TestClient(client.app)
    token = login(c).cookies.get(sessions.COOKIE_NAME)
    c.post("/api/auth/logout")
    assert sessions.user_for_token(token) is None


def test_an_expired_session_is_refused(client):
    token = login(TestClient(client.app)).cookies.get(sessions.COOKIE_NAME)
    assert sessions.user_for_token(token)
    with session_scope() as s:
        row = s.scalar(select(UserSession).where(UserSession.refresh_token_hash == sessions._digest(token)))
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert sessions.user_for_token(token) is None


def test_a_wrong_password_and_an_unknown_email_look_the_same(client):
    wrong = login(client, password="not-the-password")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    assert sessions.COOKIE_NAME not in wrong.headers.get("set-cookie", "")


def test_a_person_without_a_password_cannot_sign_in(client):
    assert login(client, email="maya@example.com").status_code == 401           # invented people have no password


def test_the_email_is_not_case_sensitive(client):
    assert login(client, email=" Alberto@Example.com ").status_code == 200


def test_five_wrong_passwords_lock_the_account_and_a_right_one_is_then_refused(client):
    reset("beste")
    for _ in range(sessions.MAX_FAILURES):
        assert login(client, "beste@example.com", "wrong-password").status_code == 401
    locked = login(client, "beste@example.com")                                  # the right password, but locked
    assert locked.status_code == 429 and "minutes" in locked.json()["detail"]
    assert user_row("beste")["locked_until"] > datetime.now(timezone.utc)
    with session_scope() as s:                                                   # the lock ends
        s.scalar(select(User).where(User.handle == "beste")).locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert login(client, "beste@example.com").status_code == 200 and user_row("beste")["failed"] == 0


def test_a_right_password_clears_earlier_wrong_ones(client):
    reset("alberto")
    for _ in range(sessions.MAX_FAILURES - 1):
        login(client, password="wrong-password")
    assert user_row("alberto")["failed"] == sessions.MAX_FAILURES - 1
    assert login(client).status_code == 200 and user_row("alberto")["failed"] == 0


def test_empty_or_huge_input_is_refused_without_hashing(client):
    assert login(client, "", "x").status_code == 401 and login(client, "alberto@example.com", "").status_code == 401
    assert login(client, "alberto@example.com", "a" * 1000).status_code == 401


def test_the_cookie_is_secure_in_production(client, monkeypatch):
    monkeypatch.setenv("SEATALL_ENV", "prod")
    assert "secure" in login(client).headers["set-cookie"].lower()


def probe_app():
    app = FastAPI()

    @app.get("/who")
    def who(uid: str = Depends(current_user_id)):
        return {"id": uid}
    return TestClient(app)


def test_the_cookie_decides_who_a_request_is_from_not_the_url(client):
    c = probe_app()
    c.cookies.set(sessions.COOKIE_NAME, login(client).cookies.get(sessions.COOKIE_NAME))
    me = c.get("/who", params={"user_id": "someone-else"}).json()["id"]
    assert me == sessions.user_for_token(c.cookies.get(sessions.COOKIE_NAME))["id"] != "someone-else"


def test_without_a_cookie_the_old_url_parameter_works_only_when_allowed(client, monkeypatch):
    c = probe_app()
    monkeypatch.setenv("SEATALL_ALLOW_USER_ID_PARAM", "true")
    assert c.get("/who", params={"user_id": "abc"}).json() == {"id": "abc"}
    monkeypatch.delenv("SEATALL_ALLOW_USER_ID_PARAM")
    assert c.get("/who", params={"user_id": "abc"}).status_code == 401           # off by default
    monkeypatch.setenv("SEATALL_ALLOW_USER_ID_PARAM", "false")
    assert c.get("/who", params={"user_id": "abc"}).status_code == 401
    monkeypatch.setenv("SEATALL_ALLOW_USER_ID_PARAM", "true")
    monkeypatch.setenv("SEATALL_ENV", "prod")
    assert c.get("/who", params={"user_id": "abc"}).status_code == 401           # never in production
    assert c.get("/who").status_code == 401


def test_the_seed_updates_a_changed_password_and_leaves_an_unchanged_one(client):
    assert set_login_passwords(PASSWORD) == []
    assert set(set_login_passwords("a-new-password-9")) == set(LOGIN_HANDLES)
    assert login(client, password=PASSWORD).status_code == 401 and login(client, password="a-new-password-9").status_code == 200
    set_login_passwords(PASSWORD)
    with pytest.raises(ValueError):
        set_login_passwords("short")


def test_cors_allows_the_web_app_with_cookies_from_any_local_port(client):
    r = client.options("/api/auth/login", headers={"Origin": "http://localhost:19006", "Access-Control-Request-Method": "POST",
                                                  "Access-Control-Request-Headers": "content-type"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:19006" and r.headers["access-control-allow-credentials"] == "true"
    other = client.options("/api/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in other.headers
