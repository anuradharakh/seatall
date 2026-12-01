"""The agent scenarios (evals/scenarios/*.yaml) through the REAL agent (Gemini), against the test database.

Skipped unless asked, so `make test` never calls Gemini:

    make eval-scenarios                              # every scenario once
    make eval-scenarios ONLY=pacific_friday_at_8     # some (ids or tags, comma-separated)
    make eval-scenarios REPEATS=3                    # each 3 times: Gemini varies, so read pass rates
    make eval-scenarios ROUTING=on                   # every scenario with routing on (off / shadow / on), to compare

Needs local Postgres up, `gcloud auth application-default login`, and the demo booking service venv. Each
scenario's setup pins everything but Gemini (scripts/scenario_runner.py). A table of results is printed at the end.
"""

import os
from pathlib import Path

import pytest

import scripts.scenario_runner as sr
from scripts.eval_validate import SCENARIOS, validate_file
from tests.db.test_plan_memory import env  # noqa: F401  (the agent's memory tables in the test database)

LIVE = os.getenv("SEATALL_EVAL_LIVE") == "1"
pytestmark = pytest.mark.skipif(not LIVE, reason="live agent scenarios: run with make eval-scenarios")
RESULTS: list[sr.Result] = []


def _chosen() -> list[Path]:
    only = {x for x in (os.getenv("SEATALL_EVAL_ONLY") or "").split(",") if x}
    paths = sorted(SCENARIOS.glob("*.yaml"))
    if not only:
        return paths
    keep = []
    for p in paths:
        s, _ = validate_file(p)
        if p.stem in only or (s and only & set(s.tags)):
            keep.append(p)
    return keep


REPEATS = max(1, int(os.getenv("SEATALL_EVAL_REPEATS") or "1"))
CASES = [(p, r) for p in _chosen() for r in range(1, REPEATS + 1)]


@pytest.fixture(scope="module")
def live_agent(env, provider):  # noqa: F811
    """The real agent (Gemini) with its memory in the test database, and the demo booking service."""
    from app.env import load_env
    load_env()
    from app.data import directory
    from scripts.seed import seed
    from seed.data import DEMO_GROUPS, GROUPS
    merged = {g["key"]: g for g in GROUPS} | {g["key"]: g for g in DEMO_GROUPS}    # as the validator sees them: the
    seed({}, groups=list(merged.values()))                                          # demo version wins (Wine Thursday)
    _exact_members(DEMO_GROUPS)
    directory.refresh()
    from app.agents import orchestrator, runner
    env["mp"].setattr(runner, "agent", orchestrator.build_agent(orchestrator._build_llm(), env["saver"]))
    candidate = os.getenv("SEATALL_EVAL_PROMPTS_DIR")
    if candidate:                       # a full copy of app/agents/prompts with a candidate's strategy files (scripts/gepa_strategy.py)
        from app.agents import prompt
        env["mp"].setattr(prompt, "PROMPTS", Path(candidate))
        prompt._part.cache_clear()
    yield
    if RESULTS:
        print("\n\nAgent scenarios (real Gemini, test database)\n" + sr.report(RESULTS))


def _exact_members(groups) -> None:
    """Seeding only adds members, so a group that is in both lists keeps the test version's extra people (Maya in
    Wine Thursday). Members not in the demo version are marked as having left."""
    from sqlalchemy import select
    from app.db.models import GroupMember
    from app.db.session import session_scope
    from scripts.seed import sid
    with session_scope() as s:
        for g in groups:
            keep = {sid("user", g["admin"])} | {sid("user", m if isinstance(m, str) else m["handle"]) for m in g.get("members", [])}
            for m in s.scalars(select(GroupMember).where(GroupMember.group_id == sid("group", g["key"]))):
                if m.user_id not in keep:
                    m.status = "left"


@pytest.mark.parametrize("path, repeat", CASES, ids=[f"{p.stem}#{r}" for p, r in CASES])
def test_scenario(path, repeat, live_agent, monkeypatch):
    result = sr.run_scenario(path, monkeypatch)
    RESULTS.append(result)
    if result.error:
        pytest.skip(result.error)
    failed = [f"{c.name} (after message {c.after}): {c.detail}" for c in result.checks if not c.passed]
    if failed and result.known_failure:
        pytest.xfail(f"known failure: {result.known_failure}")
    assert not failed, "\n".join(failed)
