"""S9c gate: notes live in the vector store, recall is limited to who is still in the plan, and
nothing in a recall says whose note it is. Uses a fake word-overlap embedding (no Vertex needed).

Run with local Postgres up:  make test-db
"""

import hashlib
import math
import uuid

import pytest
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings
from sqlalchemy import select, text

from app.agents.tools import recall_memory, resolve_participants
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from app.memory import notes
from app.memory import store as store_mod
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))


class WordEmbeddings(Embeddings):
    """Bag of words hashed into 768 dims, normalized: cosine similarity = how many words two texts share."""

    def _vec(self, content: str) -> list[float]:
        v = [0.0] * store_mod.DIMS
        for word in "".join(c if c.isalnum() else " " for c in content.lower()).split():
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % store_mod.DIMS] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, query):
        return self._vec(query)


@pytest.fixture(scope="module")
def store(seeded, test_db_url):
    store_mod.setup_store(test_db_url)
    store_mod.setup_store(test_db_url)                       # idempotent
    st = store_mod.make_store(test_db_url, embed=WordEmbeddings())
    mp = pytest.MonkeyPatch()
    mp.setattr(store_mod, "get_store", lambda: st)
    yield st
    mp.undo()


def test_store_tables_live_in_the_langgraph_schema(store, seeded):
    with seeded[0].connect() as conn:
        rows = conn.execute(text(
            "SELECT table_schema, table_name FROM information_schema.tables WHERE table_name IN ('store','store_vectors')")).all()
    assert {(s, t) for s, t in rows} == {("langgraph", "store"), ("langgraph", "store_vectors")}


def test_notes_are_found_by_what_they_say_and_near_duplicates_merge(store):
    ns = notes.group_ns("g-1")
    _, created = notes.add_note(store, ns, "Usually meets Friday evenings after work", kind="habit")
    assert created is True
    notes.add_note(store, ns, "Loved Kinmont a quiet seafood place", kind="venue")
    notes.add_note(store, ns, "Skip Wicker Park parking is a hassle", kind="norm")

    _, created = notes.add_note(store, ns, "Usually meets Friday evenings after work", kind="habit")   # the same note again
    assert created is False and len(store.search(ns, limit=10)) == 3

    top = notes.recall(store, [ns], "friday evenings after work", min_score=0.2)
    assert top[0]["text"] == "Usually meets Friday evenings after work" and top[0]["scope"] == "group"
    assert notes.recall(store, [ns], "zebra giraffe", min_score=0.3) == []                              # weak matches dropped
    assert len(notes.recall(store, [ns], "meets quiet parking seafood", k=2, min_score=0.0)) == 2        # capped


def test_recall_uses_only_people_still_in_the_plan_and_never_names_them(store, seeded, monkeypatch):
    monkeypatch.setattr(notes, "MIN_RECALL_SCORE", 0.3)         # the fake embedding's scale, not Vertex's
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}
    resolve_participants.func(config=cfg, people_text="")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        gid = plan.group_id
        s.get(PlanParticipant, s.scalar(select(PlanParticipant.id).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == uuid.UUID(BESTE)))).response_status = "declined"
    notes.add_note(store, notes.group_ns(gid), "this group loves sunday brunch", kind="habit")
    notes.add_note(store, notes.user_ns(ALBERTO), "alberto prefers quiet brunch places", kind="preference")
    notes.add_note(store, notes.user_ns(BESTE), "beste hates crowded brunch places", kind="preference")      # declined: must not appear

    out = recall_memory.func(query="brunch", config=cfg)
    texts = [m["text"] for m in out["memories"]]
    assert "this group loves sunday brunch" in texts and "alberto prefers quiet brunch places" in texts
    assert all("beste" not in t for t in texts)                                                            # declined person's data unused
    assert {m["about"] for m in out["memories"]} == {"the group", "someone in the plan"}                  # no names, no ids
    assert ALBERTO not in str(out) and BESTE not in str(out)
    assert store.search(notes.group_ns(gid), limit=1)[0].value["last_used_at"]                             # recall records its use


def test_people_can_see_and_delete_only_their_own_notes(store, seeded):
    from main import app
    client = TestClient(app)
    mine = client.get("/api/me/notes", params={"user_id": ALBERTO}).json()["notes"]
    assert [n["text"] for n in mine] == ["alberto prefers quiet brunch places"]
    theirs = client.get("/api/me/notes", params={"user_id": BESTE}).json()["notes"][0]["key"]
    assert client.delete(f"/api/me/notes/{theirs}", params={"user_id": ALBERTO}).status_code == 404      # not Alberto's
    assert client.delete(f"/api/me/notes/{mine[0]['key']}", params={"user_id": ALBERTO}).json() == {"deleted": True}
    assert client.get("/api/me/notes", params={"user_id": ALBERTO}).json()["notes"] == []


def test_an_unavailable_store_never_breaks_planning(seeded, monkeypatch):
    monkeypatch.setattr(store_mod, "get_store", lambda: (_ for _ in ()).throw(RuntimeError("no credentials")))
    out = recall_memory.func(query="dinner", config={"configurable": {"user_id": ALBERTO, "thread_id": CHAT}})
    assert out["memories"] == [] and "unavailable" in out["note"]
