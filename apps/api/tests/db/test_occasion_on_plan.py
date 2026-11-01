"""One place for the occasion: live routing saves a confident occasion on the plan, and the plan block shows it
every turn, so a long chat (trimmed to its latest messages) never loses that it's a birthday. Found by the
scenario runner: the agent saw routing's "Occasion: Birthday" line, the plan's own field was empty, and it
stopped to ask "shall I set the occasion?". Scripted model and a fake Jev; no LLM.

Run with local Postgres up:  make test-db
"""

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.agents import orchestrator, plan_context, routing, runner
from app.db.models import Plan
from app.db.session import session_scope
from app.persistence import plan_edits
from scripts.seed import sid
from tests.db.test_plan_memory import ScriptedModel, call, env  # noqa: F401
from tests.db.test_routing import FakeJev

BESTE, ANU = str(sid("user", "beste")), str(sid("user", "anu"))


@pytest.fixture
def jev(env, monkeypatch):
    fake = FakeJev()
    monkeypatch.setattr(routing, "_jev", lambda: fake)
    return fake


def run(env, chat, message, mode, monkeypatch, seen=None):
    monkeypatch.setenv("SEATALL_ROUTING", mode)
    script = [call("resolve_participants", person_names=["Anu"]), AIMessage(content="Happy birthday plans!")]
    model = ScriptedModel(script=script, seen=[])
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(model, env["saver"]))
    for _ in runner.run_agent_stream(BESTE, chat, message, "America/Chicago", persist=False):
        pass
    if seen is not None:
        seen.extend(model.seen)                                 # what each model call was shown
    with session_scope() as s:
        return s.scalar(select(Plan).where(Plan.thread_id == chat))


def test_the_model_call_after_the_plan_is_made_already_sees_the_occasion_saved(env, jev, monkeypatch):
    """The cause found in the traces: routing told the model the occasion was "saved on the plan" while it was only
    saved after the run, so the model saved it itself (with the party size: a change that needs a yes) and stopped
    to ask. Now it is saved the moment resolve_participants makes the plan."""
    seen = []
    run(env, "occ-6", "it's my birthday, dinner with Anu?", "on", monkeypatch, seen)
    first, second = (msgs[0].content for msgs in seen)
    assert "- Occasion: Birthday (saved on the plan" not in first          # no plan yet
    assert "- Occasion: Birthday (saved on the plan" in second             # the very next call: saved, in the plan block


def test_live_routing_saves_the_occasion_on_the_plan_it_created(env, jev, monkeypatch):
    plan = run(env, "occ-1", "it's my birthday, dinner with Anu?", "on", monkeypatch)
    assert plan.occasion == "Birthday"                         # saved once the run had made the plan


def test_shadow_mode_never_writes_it(env, jev, monkeypatch):
    plan = run(env, "occ-2", "it's my birthday, dinner with Anu?", "shadow", monkeypatch)
    assert plan.occasion is None                                # shadow changes nothing the agent sees


def test_an_occasion_already_on_the_plan_is_kept(env, jev, monkeypatch):
    first = run(env, "occ-3", "dinner with Anu?", "on", monkeypatch)
    with session_scope() as s:
        s.get(Plan, first.id).occasion = "Anniversary"
    assert plan_edits.occasion_if_empty(str(first.id), "Birthday") is False
    plan = run(env, "occ-3", "actually it's my birthday", "on", monkeypatch)
    assert plan.occasion == "Anniversary"


def test_the_plan_block_shows_the_occasion_every_turn(env, jev, monkeypatch):
    plan = run(env, "occ-4", "it's my birthday, dinner with Anu?", "on", monkeypatch)
    block = plan_context.build("occ-4", str(plan.id), BESTE)
    assert "- Occasion: Birthday (saved on the plan" in block


def test_update_plan_details_saves_a_first_occasion_without_asking(env, jev, monkeypatch):
    from app.agents import tools
    plan = run(env, "occ-5", "dinner with Anu?", "off", monkeypatch)
    cfg = {"configurable": {"user_id": BESTE, "thread_id": "occ-5", "chat_id": "occ-5"}}
    first = tools.update_plan_details.func(occasion="Birthday", config=cfg)
    assert first["done"] is True and "needs_confirmation" not in first
    change = tools.update_plan_details.func(occasion="Anniversary", config=cfg)      # the organizer changes it directly
    assert change["done"] is True and "needs_confirmation" not in change
    with session_scope() as s:
        assert s.get(Plan, plan.id).occasion == "Anniversary"
