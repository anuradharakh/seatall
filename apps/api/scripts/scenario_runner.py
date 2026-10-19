"""Play an agent scenario (evals/scenarios/*.yaml) through the REAL agent and check its expectations (S24c runner).

Driven by tests/db/test_scenarios_live.py (`make eval-scenarios`), which provides the test database, the demo
booking service and the agent's memory tables; it never touches the dev database. Only Gemini is live: everything
the scenario's setup pins (Jev's answers, the venue search, tables, the weather, the clock) is applied here, so a
run is comparable with the next.

    setup   -> apply_setup(): the routing mode and Jev's recorded answers, the sender's time zone, ...
    play    -> each message through the same path the app uses; every tool call is recorded (name + arguments)
    check   -> every expectation after its message: tools, tool arguments, words the reply must not contain, the
               route, silence, the database (plan, RSVPs, votes, bookings, profiles)
A result lists each expectation as passed or failed, with the reason and the reply, so a failure can be read.
"""

import re
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval_validate  # noqa: E402

CHICAGO = ZoneInfo("America/Chicago")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass
class Step:
    """What happened for one message."""
    index: int
    sender: str | None
    text: str
    reply: str = ""
    tools: list[tuple[str, dict]] = field(default_factory=list)   # (tool name, arguments), in order
    plan_id: str | None = None
    spoke: bool = True


@dataclass
class Check:
    expect: int            # 1-based expectation number
    after: int             # the message it was checked after
    name: str              # e.g. "tools_called: scout_venues"
    passed: bool
    detail: str = ""


@dataclass
class Result:
    scenario: str
    checks: list[Check]
    steps: list[Step]
    known_failure: str | None = None
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and all(c.passed for c in self.checks)


# ── Setup ─────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Context:
    scenario: eval_validate.Scenario
    chat_id: str
    users: dict[str, str]          # handle -> user id
    plan_id: str | None = None
    baseline_profiles: dict[str, dict] = field(default_factory=dict)


class FakeRoutingJev:
    """Jev's routing answers as recorded in the scenario (the live model is measured by make eval-routing)."""

    def __init__(self, route: eval_validate.Route):
        def first(v, default):
            return (v[0] if isinstance(v, list) else v) or default
        self.answers = {"what": {first(route.what, "unclear"): 0.95}, "where": {first(route.where, "not_said"): 0.95},
                        "occasion": {first(route.occasion, "none"): 0.95}}

    def choices(self, state, questions):
        return self.answers, "jev-recorded"


def apply_setup(s: eval_validate.Scenario, mp) -> Context:
    from app.agents import routing
    from scripts.seed import sid
    handles = {m.sender for m in s.messages if isinstance(m, eval_validate.Message)}
    users = {h: str(sid("user", h)) for h in handles}
    chat_id = str(sid("group-chat", s.group)) if s.chat == "group" else f"eval-{s.id}-{uuid.uuid4().hex[:8]}"
    mp.setenv("SEATALL_ROUTING", s.setup.routing_mode)
    mp.setenv("LANGCHAIN_TRACING_V2", "false")              # LangSmith is over its limit; the decision log is enough
    mp.setenv("LANGSMITH_TRACING", "false")
    if s.setup.jev and s.setup.jev.routing:
        fake = FakeRoutingJev(s.setup.jev.routing)
        mp.setattr(routing, "_jev", lambda: fake)
    ctx = Context(s, chat_id, users)
    ctx.baseline_profiles = _profiles(_people_in(s, users))
    return ctx


def _people_in(s, users) -> dict[str, str]:
    from scripts.seed import sid
    names = set(users)
    for e in s.expect:
        if e.db:
            names |= set(e.db.profile_unchanged) | set(e.db.profile) | set(e.db.rsvp) | set(e.db.votes)
    return {h: str(sid("user", h)) for h in names}


# ── Playing the messages ──────────────────────────────────────────────────────────────────────────────────────

def record_tools(mp) -> list[tuple[str, dict]]:
    """Wrap every tool so its calls (name + the model's arguments) are recorded; the tool still runs normally."""
    import functools
    from app.agents.tools import ALL_TOOLS
    calls: list[tuple[str, dict]] = []

    def wrap(name, f):
        @functools.wraps(f)            # keeps the signature: LangChain injects `config` by looking at it
        def wrapped(*args, **kwargs):
            calls.append((name, {k: v for k, v in kwargs.items() if k != "config"}))
            return f(*args, **kwargs)
        return wrapped
    for t in ALL_TOOLS:
        mp.setattr(t, "func", wrap(t.name, t.func))
    return calls


def play_private(ctx: Context, index: int, msg: eval_validate.Message, calls: list) -> Step:
    from app.agents import runner
    before = len(calls)
    result = {}
    for event, payload in runner.run_agent_stream(ctx.users[msg.sender], ctx.chat_id, msg.text,
                                                  ctx.scenario.setup.user_timezone, shared=False, persist=True):
        if event == "result":
            result = payload
    ctx.plan_id = result.get("plan_id") or ctx.plan_id
    return Step(index, msg.sender, msg.text, result.get("reply", ""), list(calls[before:]), ctx.plan_id)


def play(s: eval_validate.Scenario, mp) -> tuple[Context, list[Step]]:
    ctx = apply_setup(s, mp)
    calls = record_tools(mp)
    steps = []
    for i, m in enumerate(s.messages, 1):
        if isinstance(m, eval_validate.Message) and s.chat == "private":
            steps.append(play_private(ctx, i, m, calls))
        else:
            raise NotImplementedError("group chats and nudge steps come in the runner's step 2")
    return ctx, steps


# ── Checking ──────────────────────────────────────────────────────────────────────────────────────────────────

def _profiles(people: dict[str, str]) -> dict[str, dict]:
    from sqlalchemy import select
    from app.db.models import UserPreferences
    from app.db.session import session_scope
    cols = ("dietary", "cuisines_like", "cuisines_dislike", "vibes", "budget_tier", "home_area")
    out = {}
    with session_scope() as s:
        for handle, uid in people.items():
            row = s.scalar(select(UserPreferences).where(UserPreferences.user_id == uuid.UUID(uid)))
            out[handle] = {c: getattr(row, c) for c in cols} if row else {}
    return out


def _plan_facts(plan_id: str | None) -> dict | None:
    from sqlalchemy import func, select
    from app.db.models import Booking, Plan, PlanOption, PlanParticipant, PlanVote, User
    from app.db.session import session_scope
    if not plan_id:
        return None
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(plan_id))
        if plan is None:
            return None
        people = {p.id: p for p in s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id))}
        handles = {u.id: (u.handle or "").lower() for u in s.scalars(select(User).where(
            User.id.in_([p.user_id for p in people.values() if p.user_id])))}
        options = {o.id: o.name for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id))}
        votes = {handles.get(people[v.participant_id].user_id): options.get(v.option_id)
                 for v in s.scalars(select(PlanVote).where(PlanVote.plan_id == plan.id)) if v.participant_id in people}
        bookings = list(s.scalars(select(Booking).where(Booking.plan_id == plan.id).order_by(Booking.created_at)))
        tz = ZoneInfo(plan.timezone or "America/Chicago")
        local = plan.start_at.astimezone(tz) if plan.start_at else None
        organizer = s.get(User, plan.organizer_id)
        return {
            "status": plan.status, "timezone": plan.timezone, "budget_tier": plan.budget_tier,
            "organizer": (organizer.handle or "").lower() if organizer else None,
            "start_local": (WEEKDAYS[local.weekday()], local.strftime("%H:%M")) if local else None,
            "options": list(options.values()),
            "rsvp": {handles.get(p.user_id): p.response_status for p in people.values() if p.user_id},
            "votes": votes,
            "bookings": [b.status for b in bookings],
        }


def _contains(value, wanted: str) -> bool:
    items = value if isinstance(value, list) else [value]
    w = wanted.lower().replace("-", "_")
    return any(w in str(i).lower().replace("-", "_") for i in items if i is not None)


def check_expectation(n: int, e: eval_validate.Expect, step: Step, steps: list[Step], ctx: Context) -> list[Check]:
    """Every check in one expectation, against what happened up to its message (tools: that message's run)."""
    out = []

    def add(name, passed, detail=""):
        out.append(Check(n, step.index, name, bool(passed), "" if passed else detail))

    called = [name for name, _ in step.tools]
    for t in e.tools_called:
        add(f"tools_called: {t}", t in called, f"called {called or 'no tools'}")
    if e.tools_called_one_of:
        add(f"tools_called_one_of: {' | '.join(e.tools_called_one_of)}", set(e.tools_called_one_of) & set(called),
            f"called {called or 'no tools'}")
    for t in e.tools_not_called:
        add(f"tools_not_called: {t}", t not in called, f"{t} was called")
    for t, want in e.tool_args.items():
        got = [args for name, args in step.tools if name == t]
        ok = any(all(a.get(k) == v for k, v in want.items()) for a in got)
        add(f"tool_args: {t} {want}", ok, f"called with {got or 'never called'}")
    for phrase in e.reply_must_not_contain:
        found = re.search(re.escape(phrase), step.reply, re.I)
        add(f"reply_must_not_contain: {phrase!r}", not found, f"the reply says {phrase!r}")
    if e.agent_silent is not None:
        add(f"agent_silent: {e.agent_silent}", step.spoke is not e.agent_silent,
            "SeatAll replied" if e.agent_silent else "SeatAll stayed silent")
    if e.route:
        out += _check_route(n, e.route, step, ctx)
    if e.db:
        out += _check_db(n, e.db, step, ctx)
    return out


def _check_route(n, r: eval_validate.Route, step: Step, ctx: Context) -> list[Check]:
    from app.agents import decisions
    rows = decisions.decisions(conversation_id=ctx.chat_id, point="routing")
    got = rows[-1]["output"] if rows else {}
    out = []
    for part, key in (("what", "label"), ("where", "where"), ("occasion", "occasion")):
        want = getattr(r, part)
        if want is None:
            continue
        options = want if isinstance(want, list) else [want]
        value = got.get(key) or ("none" if part == "occasion" else None)
        if part == "what" and rows and rows[-1]["route"] in ("unclear", "mixed", "not_planning"):
            value = rows[-1]["route"]
        out.append(Check(n, step.index, f"route.{part}: {want}", value in options, f"routing said {value!r}"))
    return out


def _check_db(n, d: eval_validate.DbExpect, step: Step, ctx: Context) -> list[Check]:
    out = []
    facts = _plan_facts(step.plan_id)

    def add(name, passed, detail=""):
        out.append(Check(n, step.index, name, bool(passed), "" if passed else detail))

    p = d.plan
    if p:
        if p.exists is not None:
            add(f"db.plan.exists: {p.exists}", (facts is not None) is p.exists, "there is no plan" if p.exists else "a plan exists")
        if facts:
            if p.status:
                add(f"db.plan.status: {p.status}", facts["status"] == p.status, f"status is {facts['status']}")
            if p.organizer:
                add(f"db.plan.organizer: {p.organizer}", facts["organizer"] == p.organizer, f"organizer is {facts['organizer']}")
            if p.timezone:
                add(f"db.plan.timezone: {p.timezone}", facts["timezone"] == p.timezone, f"timezone is {facts['timezone']}")
            if p.budget_tier:
                add(f"db.plan.budget_tier: {p.budget_tier}", facts["budget_tier"] == p.budget_tier, f"budget is {facts['budget_tier']}")
            if p.start_local:
                parts = p.start_local.split()
                day, clock = (parts if len(parts) == 2 else (None, parts[0]))
                got = facts["start_local"]
                ok = got is not None and got[1] == clock and (day is None or got[0] == day.lower())
                add(f"db.plan.start_local: {p.start_local}", ok, f"starts {' '.join(got) if got else 'not set'}")
            if p.options is not None:
                add(f"db.plan.options: {p.options}", len(facts["options"]) == p.options, f"{len(facts['options'])} options")
            if p.option_names is not None:
                add(f"db.plan.option_names: {p.option_names}", sorted(facts["options"]) == sorted(p.option_names),
                    f"options are {facts['options']}")
        elif any(v is not None for v in (p.status, p.organizer, p.start_local, p.options, p.option_names)):
            add("db.plan", False, "there is no plan")
    for h, want in d.rsvp.items():
        got = (facts or {}).get("rsvp", {}).get(h)
        add(f"db.rsvp.{h}: {want}", got == want, f"{h} is {got or 'not in the plan'}")
    for h, want in d.votes.items():
        got = (facts or {}).get("votes", {}).get(h)
        ok = (got is None) if want is None else (got is not None if want == "any" else got == want)
        add(f"db.votes.{h}: {want}", ok, f"{h} voted {got or 'nothing'}")
    if d.booking:
        bookings = (facts or {}).get("bookings", [])
        if d.booking.count is not None:
            add(f"db.booking.count: {d.booking.count}", len(bookings) == d.booking.count, f"{len(bookings)} bookings")
        if d.booking.status:
            add(f"db.booking.status: {d.booking.status}", bool(bookings) and bookings[-1] == d.booking.status,
                f"bookings: {bookings or 'none'}")
    if d.profile_unchanged or d.profile:
        now = _profiles(_people_in(ctx.scenario, ctx.users))
        for h in d.profile_unchanged:
            add(f"db.profile_unchanged: {h}", now.get(h) == ctx.baseline_profiles.get(h),
                f"{h}'s profile changed: {ctx.baseline_profiles.get(h)} -> {now.get(h)}")
        for h, fields in d.profile.items():
            for f, value in fields.items():
                add(f"db.profile.{h}.{f}: {value}", _contains((now.get(h) or {}).get(f), value),
                    f"{h}'s {f} is {(now.get(h) or {}).get(f)}")
    return out


def run_scenario(path: Path, mp) -> Result:
    s, errors = eval_validate.validate_file(path)
    if errors:
        return Result(path.stem, [], [], error="invalid scenario: " + "; ".join(errors))
    try:
        ctx, steps = play(s, mp)
    except NotImplementedError as exc:
        return Result(s.id, [], [], s.known_failure, error=f"not supported yet: {exc}")
    checks = []
    for n, e in enumerate(s.expect, 1):
        at = e.after or len(s.messages)
        step = next(st for st in steps if st.index == at)
        checks += check_expectation(n, e, step, steps, ctx)
    return Result(s.id, checks, steps, s.known_failure)


def report(results: list[Result]) -> str:
    """A table for the terminal: each scenario's checks passed, and every failure with the reply."""
    lines, total, ok = [], 0, 0
    for r in results:
        if r.error:
            lines.append(f"  ERROR  {r.scenario}: {r.error}")
            continue
        passed = sum(c.passed for c in r.checks)
        total, ok = total + len(r.checks), ok + passed
        mark = "pass" if r.passed else ("FAIL*" if r.known_failure else "FAIL")
        lines.append(f"  {mark:<5}  {r.scenario:<44} {passed}/{len(r.checks)} checks")
        for c in r.checks:
            if not c.passed:
                step = next((st for st in r.steps if st.index == c.after), None)
                lines.append(f"           x {c.name}  (after message {c.after}): {c.detail}")
                if step is not None and step.reply:
                    lines.append(f"             reply: {step.reply[:240]!r}")
    scen = [r for r in results if not r.error]
    lines.append(f"\n  {sum(r.passed for r in scen)} of {len(scen)} scenarios passed; {ok} of {total} checks"
                 + (f"; {len(results) - len(scen)} not run" if len(scen) < len(results) else ""))
    return "\n".join(lines)
