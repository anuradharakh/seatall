import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.sources.muse.settings import INTERNAL_USERS, Settings
from app.sources.muse import store
from webhook.main import app, build_runtime, get_runtime


TIDY = "Here are events Alberto saved on Instagram:\n1. AI Builders Night at West Loop Innovation Hub - Oct 15, 6:30 PM https://www.instagram.com/p/abc/"
FAR = {"title": "DJ set", "category": "music", "starts_at": "2035-10-17T23:00:00", "venue": "Smartbar",
       "source_url": "https://www.instagram.com/p/dj/", "source_platform": "instagram"}


@pytest.fixture
def runtime(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.muse_deliveries, events.ingest_runs CASCADE"))
        c.execute(text("TRUNCATE events.muse_events, events.muse_tokens"))
    rt = build_runtime(Settings(), events_db)
    rt.tokens = {user: store.issue_token(events_db, user) for user in INTERNAL_USERS}          # what a person would be handed once
    yield rt
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.muse_deliveries, events.ingest_runs CASCADE"))
        c.execute(text("TRUNCATE events.muse_events, events.muse_tokens"))


@pytest.fixture
def client(runtime):
    app.dependency_overrides[get_runtime] = lambda: runtime
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def token(runtime):
    return runtime.tokens["user_001"]


def test_plain_text_with_token_in_url(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content=TIDY, headers={"Content-Type": "text/plain"})

    assert response.status_code == 200
    assert response.json()["saved_titles"] == ["AI Builders Night"]
    [event] = store.events_for(runtime.engine, "user_001")
    assert (event["venue"], event["source_platform"]) == ("West Loop Innovation Hub", "instagram")
    [delivery] = store.deliveries_for(runtime.engine, "user_001")
    assert delivery["raw_body"] == TIDY and delivery["format"] == "text"


def test_json_text_field_with_bearer_token(client, runtime, token):
    response = client.post("/v1/inbox", json={"data": {"message": TIDY}}, headers={"Authorization": f"Bearer {token}"})
    assert response.json()["events_saved"] == 1
    assert store.deliveries_for(runtime.engine, "user_001")[-1]["format"] == "json_text"


def test_structured_events(client, runtime, token):
    body = {"events": [{**FAR, "starts_at": "2026-10-17T23:00:00"}, {"title": "x", "category": "not-a-category"}]}
    response = client.post(f"/v1/inbox/{token}", json=body).json()

    assert (response["events_saved"], response["invalid_events"]) == (1, 1)
    [event] = store.events_for(runtime.engine, "user_001")
    assert event["start_at"].isoformat() == "2026-10-18T04:00:00+00:00"  # naive times get the local zone (23:00 Chicago, shown in UTC)


def test_unknown_json_shape_falls_back_to_all_strings(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", json={"a": [{"b": "jazz night @ Green Mill Oct 16, 9 PM"}]}).json()
    assert response["saved_titles"] == ["Jazz night"]


def test_no_events_is_still_kept(client, runtime, token):
    response = client.post(f"/v1/inbox/{token}", content="hello from muse").json()
    assert response["events_saved"] == 0
    assert store.deliveries_for(runtime.engine, "user_001")[-1]["raw_body"] == "hello from muse"


def test_duplicates_are_skipped(client, token):
    client.post(f"/v1/inbox/{token}", content=TIDY)
    response = client.post(f"/v1/inbox/{token}", content=TIDY).json()
    assert (response["events_saved"], response["duplicates_skipped"]) == (0, 1)


@pytest.mark.parametrize("call", [
    lambda c: c.post("/v1/inbox/not-a-real-token", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY),
    lambda c: c.post("/v1/inbox", content=TIDY, headers={"Authorization": "Bearer wrong"}),
    lambda c: c.get("/v1/inbox/not-a-real-token/events"),
])
def test_bad_tokens_are_rejected_and_bodies_not_kept(client, runtime, call):
    assert call(client).status_code == 401
    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_deliveries WHERE raw_body IS NOT NULL")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 0


def test_each_token_only_sees_its_own_user(client, runtime):
    client.post(f"/v1/inbox/{runtime.tokens['user_001']}", content=TIDY)
    other = client.get(f"/v1/inbox/{runtime.tokens['user_002']}/events").json()
    assert other == {"user_id": "user_002", "events": []}


def test_empty_and_oversized_bodies(client, token, runtime):
    assert client.post(f"/v1/inbox/{token}", content="  ").status_code == 400
    big = "x" * (runtime.settings.max_body_bytes + 1)
    assert client.post(f"/v1/inbox/{token}", content=big).status_code == 413
    with runtime.engine.connect() as c:
        reasons = sorted(r[0] for r in c.execute(text("SELECT reason FROM events.muse_deliveries WHERE outcome = 'rejected'")))
    assert reasons == ["empty", "too_large"]


def test_docs_are_not_public(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_delivery_is_compiled_into_seatall_events_as_unconfirmed(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [FAR]})

    with runtime.engine.connect() as c:
        [row] = c.execute(text("SELECT title, confidence, sources FROM events.seatall_events")).all()
        linked = c.execute(text("SELECT count(*) FROM events.muse_events WHERE seatall_event_id IS NOT NULL")).scalar_one()
    assert (row.title, row.confidence, row.sources) == ("DJ set", "unconfirmed", ["muse"])
    assert linked == 1


def test_two_users_sharing_one_event_make_one_compiled_event(client, runtime):
    for user in ("user_001", "user_002"):
        client.post(f"/v1/inbox/{runtime.tokens[user]}", json={"events": [FAR]})

    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 2
        assert c.execute(text("SELECT count(*) FROM events.seatall_events")).scalar_one() == 1


def test_event_without_a_link_is_landed_but_not_compiled(client, runtime, token):
    client.post(f"/v1/inbox/{token}", json={"events": [{k: v for k, v in FAR.items() if k != "source_url"}]})

    with runtime.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.muse_events")).scalar_one() == 1
        assert c.execute(text("SELECT count(*) FROM events.seatall_events")).scalar_one() == 0


def test_tokens_are_kept_as_hashes_and_the_plain_token_is_not_in_the_database(runtime):
    token = runtime.tokens["user_001"]
    with runtime.engine.connect() as c:
        hashes = [r[0] for r in c.execute(text("SELECT token_hash FROM events.muse_tokens"))]
        everything = str(c.execute(text("SELECT * FROM events.muse_tokens")).all())
    assert len(hashes) == 4 and token not in everything and all(len(h) == 64 for h in hashes)


def test_rotating_a_token_switches_the_old_url_off_and_revoking_switches_a_user_off(client, runtime):
    old = runtime.tokens["user_001"]
    new = store.issue_token(runtime.engine, "user_001")
    assert client.post(f"/v1/inbox/{old}", content=TIDY).status_code == 401
    assert client.post(f"/v1/inbox/{new}", content=TIDY).status_code == 200
    assert store.revoke_token(runtime.engine, "user_001") is True
    assert client.post(f"/v1/inbox/{new}", content=TIDY).status_code == 401


def test_the_url_script_issues_once_imports_the_old_file_and_never_reprints(runtime, tmp_path, monkeypatch, capsys):
    from scripts import muse_show_urls
    with runtime.engine.begin() as c:
        c.execute(text("TRUNCATE events.muse_tokens"))
    old_file = tmp_path / "tokens.json"
    old_file.write_text('{"user_002": "old-token-for-beste"}')
    monkeypatch.setattr(muse_show_urls, "OLD_FILE", old_file)
    monkeypatch.setattr(muse_show_urls, "get_engine", lambda: runtime.engine)

    muse_show_urls.main(["https://hook.example"])
    out = capsys.readouterr().out
    assert "Imported" in out and "user_002" in out and "old-token-for-beste" not in out          # imported, not shown
    assert out.count("https://hook.example/v1/inbox/") == 3                                         # the other three were issued
    assert store.user_for_token(runtime.engine, "old-token-for-beste") == "user_002"                # the old URL still works
    muse_show_urls.main(["https://hook.example"])
    assert "https://hook.example/v1/inbox/" not in capsys.readouterr().out                           # a second run prints nothing new
