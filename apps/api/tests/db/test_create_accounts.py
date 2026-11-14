"""S12d: the one-off script that creates the five sign-in accounts in a fresh (Cloud SQL) database."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import Conversation, Friend, User, UserSession
from app.db.session import session_scope
from app.security.passwords import verify_password
from scripts.create_accounts import MIN_PASSWORD, create_accounts, problems
from scripts.seed import LOGIN_HANDLES, sid

PASSWORD = "a-long-enough-password"
NEW = {"zoe": {"name": "Zoe", "last_name": "Park", "timezone": "America/Chicago"},
       "kai": {"name": "Kai", "last_name": None, "timezone": "America/New_York"}}
EMAILS = {"zoe": "zoe@prod.test", "kai": "kai@prod.test"}


@pytest.fixture(scope="module")
def db(seeded):
    return seeded


def row(handle):
    with session_scope() as s:
        u = s.scalar(select(User).where(User.handle == handle))
        return None if u is None else {"email": str(u.email), "hash": u.password_hash, "name": u.full_name,
                                       "display": u.display_name, "tz": u.timezone, "id": u.id}


def test_a_new_account_gets_its_name_a_hash_a_private_chat_and_the_others_as_friends(db):
    assert create_accounts(EMAILS, PASSWORD, NEW) == {"zoe": "created", "kai": "created"}
    zoe = row("zoe")
    assert (zoe["email"], zoe["name"], zoe["display"]) == ("zoe@prod.test", "Zoe Park", "Zoe")
    assert zoe["id"] == sid("user", "zoe") and verify_password(PASSWORD, zoe["hash"]) and PASSWORD not in zoe["hash"]
    assert row("kai")["tz"] == "America/New_York"
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Conversation).where(Conversation.kind == "assistant", Conversation.owner_user_id == zoe["id"])) == 1
        assert s.scalar(select(func.count()).select_from(Friend).where(Friend.user_id == zoe["id"], Friend.friend_id == sid("user", "kai"))) == 1


def test_running_it_again_changes_nothing(db):
    before = row("zoe")
    assert create_accounts(EMAILS, PASSWORD, NEW) == {"zoe": "unchanged", "kai": "unchanged"}
    assert row("zoe")["hash"] == before["hash"]                          # not re-hashed
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Friend).where(Friend.user_id == before["id"])) == 1       # no duplicate friend rows


def test_the_new_account_can_sign_in_and_a_new_password_signs_it_out_everywhere(db):
    client = TestClient(__import__("main").app)
    assert client.post("/api/auth/login", json={"email": "zoe@prod.test", "password": PASSWORD}).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(UserSession).where(UserSession.user_id == sid("user", "zoe"))) == 1
    assert create_accounts(EMAILS, "another-long-password", NEW)["zoe"] == "updated"
    assert client.get("/api/auth/me").status_code == 401                 # the old session is gone
    assert client.post("/api/auth/login", json={"email": "zoe@prod.test", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "zoe@prod.test", "password": "another-long-password"}).status_code == 200


def test_an_existing_person_keeps_their_data_and_gets_the_new_email(db):
    before = row("alberto")
    assert create_accounts({"alberto": "alberto@prod.test"}, PASSWORD)["alberto"] == "updated"
    after = row("alberto")
    assert after["email"] == "alberto@prod.test" and after["id"] == before["id"] and verify_password(PASSWORD, after["hash"])


def test_a_short_password_or_an_unknown_handle_is_refused_before_anything_is_written(db):
    with pytest.raises(ValueError, match=str(MIN_PASSWORD)):
        create_accounts({"tom": "tom@prod.test"}, "short")
    with pytest.raises(ValueError, match="nobody"):
        create_accounts({"nobody": "nobody@prod.test"}, PASSWORD)
    assert row("nobody") is None


def test_the_email_list_must_cover_the_five_with_real_distinct_addresses():
    good = {h: f"{h}@prod.test" for h in LOGIN_HANDLES}
    assert problems(good) == []
    assert any("sam has no email" in p for p in problems({k: v for k, v in good.items() if k != "sam"}))
    assert any("placeholder" in p for p in problems({**good, "anu": "anu@example.com"}))
    assert any("not an email" in p for p in problems({**good, "anu": "anu"}))
    assert any("same email" in p for p in problems({**good, "anu": good["beste"].upper()}))
