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

import json
import os
import re
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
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
    trace: list[dict] = field(default_factory=list)   # what led to the reply (record_trace), for evals/traces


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
    routing_mode: str = ""
    input_tokens: int = 0          # summed over the scenario's agent runs (the decision log's usage rows)
    model_calls: int = 0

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
    gate: "FakeGateJev | None" = None
    gate_recorded: bool = False
    setup_plan_id: str | None = None   # the plan the chat started with (ctx.plan_id moves on to the plan a run ended on)
    again_plan_id: str | None = None   # a private chat's "Plan it again", until the person's next message


class FakeRoutingJev:
    """Jev's routing answers as recorded in the scenario (the live model is measured by make eval-routing)."""

    def __init__(self, route: eval_validate.Route):
        def first(v, default):
            return (v[0] if isinstance(v, list) else v) or default
        self.answers = {"what": {first(route.what, "unclear"): 0.95}, "where": {first(route.where, "not_said"): 0.95},
                        "occasion": {first(route.occasion, "none"): 0.95}}

    def choices(self, state, questions):
        return self.answers, "jev-recorded"


class FakeGateJev:
    """The speak gate's and the plan offer's answers for the message being played (recorded in the scenario, never
    the live model)."""

    def __init__(self):
        self.p = 0.0
        self.offer_p = 0.0

    def noul(self, state, instructions):
        from app.chat import offer
        return (self.offer_p if instructions == offer.QUESTION else self.p), "jev-recorded"


def routing_mode(s: eval_validate.Scenario) -> str:
    """The scenario's routing mode, or SEATALL_EVAL_ROUTING (make eval-scenarios ROUTING=on) for every scenario, to
    compare routing off and on over the same chats. Without recorded answers, on and shadow ask the live Jev."""
    return os.getenv("SEATALL_EVAL_ROUTING") or s.setup.routing_mode


def apply_setup(s: eval_validate.Scenario, mp) -> Context:
    from app.agents import routing
    from app.chat import gate
    from scripts.seed import sid
    handles = {m.sender for m in s.messages if isinstance(m, eval_validate.Message)}
    if s.setup.plan:
        handles |= {s.setup.plan.organizer} | set(s.setup.plan.participants)
    users = {h: str(sid("user", h)) for h in handles}
    chat_id = str(sid("group-chat", s.group)) if s.chat == "group" else f"eval-{s.id}-{uuid.uuid4().hex[:8]}"
    mp.setenv("SEATALL_ROUTING", routing_mode(s))
    mp.setenv("LANGCHAIN_TRACING_V2", "false")              # LangSmith is over its limit; the decision log is enough
    mp.setenv("LANGSMITH_TRACING", "false")
    if s.setup.jev and s.setup.jev.routing:
        fake = FakeRoutingJev(s.setup.jev.routing)
        mp.setattr(routing, "_jev", lambda: fake)
    else:
        # Routing borrows the speak gate's Jev client, which group chats replace with the recorded gate answer
        # below: keep the live client for routing, or "on" quietly routes nothing ("unknown") in group chats.
        live = gate._jev
        mp.setattr(routing, "_jev", lambda: live())
    ctx = Context(s, chat_id, users)
    if s.chat == "group":
        _clean_group_chat(chat_id)
        ctx.gate = FakeGateJev()
        mp.setenv("SEATALL_GATE", "jev")
        mp.setattr(gate, "_jev", lambda: ctx.gate if ctx.gate_recorded else None)
    if s.setup.plan:
        ctx.plan_id = ctx.setup_plan_id = _make_plan(s, ctx, str(sid("group", s.group)) if s.group else None)
    _install_fakes(s, mp)
    ctx.baseline_profiles = _profiles(_people_in(s, users))
    return ctx


def _clean_group_chat(chat_id: str) -> None:
    """A seed group chat as new: no messages, no open plans, no agent memory, and no plan offer or "Plan it again" line
    from an earlier scenario (test DB): an offer left behind keeps the next one back for a week, and a waiting line
    takes the next scenario's "yes" for 30 minutes (a booking's yes started a new plan instead)."""
    from sqlalchemy import delete, update
    from app.agents import runner
    from app.chat import again, offer
    from app.db.models import ActivityEvent, Conversation, Message, Plan
    from app.db.session import session_scope
    with session_scope() as s:
        cid = uuid.UUID(chat_id)
        s.execute(update(Conversation).where(Conversation.id == cid).values(last_message_id=None))
        s.execute(delete(Message).where(Message.conversation_id == cid))
        s.execute(delete(ActivityEvent).where(ActivityEvent.type.in_([offer.OFFERED, offer.ACCEPTED, again.OFFERED]),
                                              ActivityEvent.payload["conversation_id"].astext == chat_id))
        plans = list(s.scalars(select_plans(chat_id)))
        for p in plans:
            p.status = "cancelled"
        threads = [chat_id] + [str(p.id) for p in plans]
    for t in threads:
        try:
            runner.agent.checkpointer.delete_thread(t)
        except Exception:
            pass


def select_plans(chat_id: str):
    from sqlalchemy import select
    from app.db.models import Plan
    return select(Plan).where(Plan.thread_id == chat_id, Plan.status.not_in(("cancelled", "completed")))


def _venue(name: str, rank: int, outdoor: bool = False) -> dict:
    """A Places-shaped venue for a scenario (best first by rating), downtown Chicago."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return {"place_id": f"eval-{slug}", "name": name, "address": f"{100 + rank} W Randolph St, Chicago",
            "rating": round(4.9 - 0.1 * rank, 1), "review_count": 500, "price_level": "PRICE_LEVEL_MODERATE",
            "type": "restaurant", "lat": 41.8846 + 0.0001 * rank, "lng": -87.6300, "outdoor_seating": outdoor,
            "vegetarian": True, "dine_in": True, "reservable": True}


def _make_plan(s: eval_validate.Scenario, ctx: Context, group_id: str | None) -> str:
    """The plan the chat starts with: people, time, options, RSVPs, votes and a booking, as the scenario says."""
    from datetime import date, timedelta
    from sqlalchemy import select
    from app.db.models import Plan, PlanOption
    from app.db.session import session_scope
    from app.persistence import plans as plan_store
    from app.persistence import rsvp as rsvp_store
    from app.persistence import votes as vote_store
    p = s.setup.plan
    organizer = ctx.users[p.organizer]
    people = [organizer] + [ctx.users[h] for h in p.participants if h != p.organizer]
    plan_store.record_participants(ctx.chat_id, organizer, group_id if s.chat == "group" else None, people)
    plan_id = plan_store.run_default_plan_id(ctx.chat_id, organizer)
    outdoor = {v.name for v in s.setup.venues if v.outdoor_seating}
    # a past plan is made a week ahead (the booking service only seats the future), then moved back to its day
    day = date.today() + timedelta(days=p.days_ahead if p.days_ahead >= 0 else 7)
    with session_scope() as db:
        plan = db.get(Plan, uuid.UUID(plan_id))
        plan.start_at = datetime.fromisoformat(f"{day.isoformat()}T{p.time}").replace(tzinfo=CHICAGO) if p.time else None
        plan.budget_tier = p.budget_tier or plan.budget_tier
        plan.area_preference = p.area or plan.area_preference
        if p.options:
            plan_store.save_options(db, plan, [{**_venue(n, i, n in outdoor), "group_match_score": 90 - i, "match_reasons": []}
                                               for i, n in enumerate(p.options)])
        options = {o.name: str(o.id) for o in db.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id))}
    for h, status in p.rsvps.items():
        rsvp_store.set_rsvp(plan_id, ctx.users[h], status)
    for h, option in p.votes.items():
        vote_store.cast_vote(plan_id, ctx.users[h], options[option])
    if p.booking:
        if not p.votes:      # the vote rule: a booked plan had at least one vote for its place (the organizer's here)
            vote_store.cast_vote(plan_id, organizer, options[p.booking.option])
        _book(ctx, plan_id, organizer, options[p.booking.option], day, p.time, len(people))
    with session_scope() as db:
        plan = db.get(Plan, uuid.UUID(plan_id))
        if p.status != "planning" and not p.booking:
            plan.status = p.status
        if p.days_ahead < 0:
            from app.db.models import Booking
            back = timedelta(days=7 - p.days_ahead)
            if plan.start_at:
                plan.start_at -= back
            for b in db.scalars(select(Booking).where(Booking.plan_id == plan.id)):
                b.start_at -= back
                b.end_at = b.end_at - back if b.end_at else None
    return plan_id


def _book(ctx: Context, plan_id: str, organizer: str, option_id: str, day, time: str, party: int) -> None:
    """A real reservation at the demo booking service, at the seating nearest the plan's time (seatings are every
    90 minutes), so cancelling it later works end to end."""
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.services import booking_flow
    check = booking_flow.check_table(ctx.chat_id, option_id, day.isoformat(), time, party, plan_id)
    if check["status"] != "available":
        def minutes(t):
            h, m = t.split(":")
            return int(h) * 60 + int(m)
        time = min(check.get("alternatives") or [time], key=lambda t: abs(minutes(t) - minutes(time)))
        with session_scope() as db:
            db.get(Plan, uuid.UUID(plan_id)).start_at = datetime.fromisoformat(f"{day.isoformat()}T{time}").replace(tzinfo=CHICAGO)
    out = booking_flow.book(ctx.chat_id, organizer, option_id, day.isoformat(), time, party, True, True,
                            "+13125550142", "America/Chicago", plan_id)
    if not out.get("booked"):
        raise RuntimeError(f"setup could not book: {out.get('message') or out}")


def _install_fakes(s: eval_validate.Scenario, mp) -> None:
    """Everything else the setup pins: the venue search, the tables, the booking service, the weather."""
    from app.agents import tools
    from app.services import booking_flow, weather
    from tests.db.conftest import free_port
    st = s.setup
    if st.search == "fails":
        def failing(**kw):
            raise RuntimeError("Google Places is unavailable")
        mp.setattr(tools._places, "search_restaurants", failing)
    elif st.search == "empty":
        mp.setattr(tools._places, "search_restaurants", lambda **kw: [])
    elif st.venues:
        found = [_venue(v.name, i, v.outdoor_seating) for i, v in enumerate(st.venues)]
        mp.setattr(tools._places, "search_restaurants", lambda **kw: [dict(v) for v in found])
        tables = {v.name: v.table for v in st.venues}
        real = booking_flow._open_slots
        down = st.booking_service == "down"

        def open_slots(place, date, party_size):
            from app.services import booking_provider
            if down:                                   # the scenario's venues are behind the same (down) service
                raise booking_provider.ProviderUnavailable("the booking service is down")
            kind = tables.get(place.get("name"))
            if kind is None:
                return real(place, date, party_size)
            venue = {"venue_id": f"v-{place['place_id']}", "name": place["name"], "min_party_size": 1,
                     "max_party_size": 2 if kind == "too_small" else 20, "timezone": "America/Chicago",
                     "cancellation_policy": None}
            if kind == "too_small" and party_size > 2:
                return venue, None
            times = [] if kind == "no_tables" else ["17:00", "18:30", "20:00", "21:30"]
            return venue, [(t, {"slot_id": f"{place['place_id']}-{t}"}) for t in times]
        mp.setattr(booking_flow, "_open_slots", open_slots)
    if st.table != "available":
        # At the yes the booking service turns the hold down: the table was just taken, or the venue is closed then.
        # Installed after the setup's own booking, which is made for real.
        from app.services import booking_provider
        code, text = {"slot_full": ("slot_unavailable", "That table was just taken."),
                      "closed": ("venue_closed", "The restaurant is closed at that time.")}[st.table]

        def turned_down(*a, **k):
            raise booking_provider.ProviderError(409, code, text)
        mp.setattr(booking_provider, "create_hold", turned_down)
    if st.model == "fails_first":
        # The first agent run's model call fails (Vertex AI down or timing out); later runs work, so the scenario
        # shows the person gets the plain "Sorry" and the next message still works.
        from app.agents import runner
        real_stream, failed = runner.agent.stream, []

        def stream(*a, **k):
            if not failed:
                failed.append(True)
                raise RuntimeError("the model did not answer (scenario setup: model fails_first)")
            yield from real_stream(*a, **k)
        mp.setattr(runner.agent, "stream", stream)
    if st.events or st.events_list != "stored":
        _fake_events(st, mp)
    if st.booking_service == "down":
        mp.setenv("BOOKING_PROVIDER_URL", f"http://127.0.0.1:{free_port()}")      # nothing listens there
    if st.weather:
        w = st.weather
        recorded = weather.Forecast(w.status, w.risk, (w.risk,) if w.risk != "none" else (), w.summary,
                                    w.temp_f, w.temp_f, w.precip_chance, w.wind_mph, 2)
        mp.setattr(weather, "forecast", lambda *a, **k: recorded)


def _fake_events(st, mp) -> None:
    """The stored events list as the scenario sets it (A2): rows shaped like events.seatall_events, so the real search
    still filters by the days asked, ranks and presents them; nothing is read from the local events table."""
    from app.services import events_search
    rows = []
    for i, e in enumerate(st.events):
        day = date.today() + timedelta(days=e.days_ahead)
        start = datetime.fromisoformat(f"{day.isoformat()}T{e.time or '00:00'}").replace(tzinfo=CHICAGO)
        rows.append({"id": uuid.uuid5(uuid.NAMESPACE_URL, f"eval-event:{e.title}"), "title": e.title, "category": e.category,
                     "start_at": start, "end_at": None, "all_day": e.time is None, "timezone": "America/Chicago",
                     "venue_name": e.venue, "neighborhood": e.neighborhood, "address": None,
                     "price_text": None if e.free else e.price, "is_free": e.free,
                     "url": f"https://example.com/events/{i}", "summary": None, "confidence": "official",
                     "sources": ["demo"], "series_key": None, "text_rank": 0, "similarity": None})

    def candidates(engine, lo, hi, free_only, categories, keywords, area, vector, with_embedding=False):
        if st.events_list == "fails":
            raise events_search.EventsUnavailable("The events list isn't reachable right now.")
        return [dict(r) for r in rows if lo <= r["start_at"] < hi and (not categories or r["category"] in categories)
                and (not free_only or r["is_free"])
                and (not area or area.lower() in f"{r['venue_name']} {r['neighborhood'] or ''}".lower())]

    mp.setattr(events_search, "_candidates", candidates)
    mp.setattr(events_search, "_engine", lambda: None)
    mp.setattr(events_search, "embed_mood", lambda words: None)
    mp.setattr(events_search, "get_event", lambda event_id, engine=None: next(
        (dict(r) for r in rows if str(r["id"]) == str(event_id)), None))


def _people_in(s, users) -> dict[str, str]:
    from scripts.seed import sid
    names = set(users)
    for e in s.expect:
        if e.db:
            names |= set(e.db.profile_unchanged) | set(e.db.profile) | set(e.db.rsvp) | set(e.db.votes) | set(e.db.turn_downs)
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


def full_trace() -> bool:
    """SEATALL_EVAL_FULL_TRACE=1 keeps every tool result and the whole plan block in the trace (for the judge metrics, which
    compare a reply with what the agent was given). Off by default: traces stay small and nothing else changes."""
    return os.getenv("SEATALL_EVAL_FULL_TRACE") == "1"


def _short(value, limit: int = 1500):
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    if full_trace():
        return text
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)} chars)"


def record_trace(mp) -> list[dict]:
    """Record what leads to each reply, in order: routing's answer for the run and the tools it leaves the agent,
    every decision logged (Jev's labels, usage, scout), and every model turn (its words and tool calls with their
    arguments) and tool result. The test database is wiped after a run, so this is the only record of why."""
    from app.agents import decisions, plan_context, routing, runner
    from app.agents.tools import tools_for
    from app.agents.runner import _msg_text
    events: list[dict] = []
    real_for_run, real_log, real_stream = routing.for_run, decisions.log_decision, runner.agent.stream

    def for_run(*args, **kwargs):
        out = real_for_run(*args, **kwargs)
        events.append({"kind": "routing", "mode": routing.mode(), "for_prompt": out,
                       "tools": [t.name for t in tools_for(out)]})
        return out

    def log_decision(point, *args, **kwargs):
        events.append({"kind": "decision", "point": point, "route": kwargs.get("route"),
                       "confidence": kwargs.get("confidence"), "output": kwargs.get("output"),
                       "latency_ms": kwargs.get("latency_ms"), "model": kwargs.get("model")})
        return real_log(point, *args, **kwargs)

    def stream(*args, **kwargs):
        for chunk in real_stream(*args, **kwargs):
            for update in chunk.values():
                for m in (update or {}).get("messages", []) or []:
                    if m.__class__.__name__ == "AIMessage":
                        events.append({"kind": "model", "text": _msg_text(m),
                                       "tool_calls": [{"name": c["name"], "args": c["args"]} for c in m.tool_calls or []],
                                       "input_tokens": (m.usage_metadata or {}).get("input_tokens")})
                    elif m.__class__.__name__ == "ToolMessage":
                        events.append({"kind": "tool_result", "name": m.name, "content": _short(m.content)})
            yield chunk
    def build(*args, **kwargs):
        block = real_build(*args, **kwargs)              # the plan block of one model call: keep its next step
        step = next((ln[len("- Next step: "):] for ln in block.splitlines() if ln.startswith("- Next step: ")), None)
        events.append({"kind": "plan_block", "next_step": step, **({"block": block} if full_trace() else {})})
        return block
    real_build = plan_context.build
    mp.setattr(plan_context, "build", build)
    mp.setattr(routing, "for_run", for_run)
    mp.setattr(decisions, "log_decision", log_decision)
    mp.setattr(runner.agent, "stream", stream)
    return events


TRACES = Path(os.getenv("SEATALL_EVAL_TRACES") or Path(__file__).resolve().parents[1] / "evals" / "traces")      # the GEPA spike writes elsewhere


def write_trace(result: "Result") -> Path:
    """One JSON file per scenario run in evals/traces (git-ignored): the messages, replies, tools, the trace of each
    step and the checks, so a failure can be read after the test database is gone."""
    TRACES.mkdir(parents=True, exist_ok=True)
    path = TRACES / f"{result.scenario}__{result.routing_mode or 'default'}__{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    from app.agents.model import model_name, thinking_level
    path.write_text(json.dumps({
        "scenario": result.scenario, "routing_mode": result.routing_mode, "passed": result.passed,
        "model": model_name(), "thinking": thinking_level() or "default",
        "error": result.error, "input_tokens": result.input_tokens, "model_calls": result.model_calls,
        "failed": [c.__dict__ for c in result.checks if not c.passed],
        "steps": [{"index": st.index, "sender": st.sender, "text": st.text, "reply": st.reply, "spoke": st.spoke,
                   "tools": st.tools, "trace": st.trace} for st in result.steps],
    }, indent=2, default=str))
    return path


def play_private(ctx: Context, index: int, msg: eval_validate.Message, calls: list) -> Step:
    """/chat/stream's own logic: after "Plan it again", the first reply carries SeatAll's line (app/chat/again.py)."""
    from app.agents import runner
    from app.chat import again
    before = len(calls)
    result = {}
    text, shown = msg.text, None
    if ctx.again_plan_id:
        text, shown = again.private_turn(ctx.chat_id, ctx.again_plan_id, ctx.users[msg.sender], msg.text)
        ctx.again_plan_id = None
    for event, payload in runner.run_agent_stream(ctx.users[msg.sender], ctx.chat_id, text,
                                                  ctx.scenario.setup.user_timezone, shared=False, persist=True,
                                                  shown=shown):
        if event == "result":
            result = payload
    ctx.plan_id = result.get("plan_id") or ctx.plan_id
    return Step(index, msg.sender, msg.text, result.get("reply", ""), list(calls[before:]), ctx.plan_id)


def play_group(ctx: Context, index: int, msg: eval_validate.Message, calls: list) -> Step:
    """The chat API's own logic (app/chat/dispatch.py, the same function the router calls), run in the foreground: a
    yes to a waiting offer or "Plan it again" starts it; a tagged message or an answer to SeatAll's question runs the
    agent; anything else asks the speak gate (its recorded answer, or nothing), which may offer to start a plan."""
    from sqlalchemy import func, select
    from app.chat import dispatch, service
    from app.db.models import Message
    from app.db.session import session_scope
    from app.persistence import plans as plan_store
    uid = ctx.users[msg.sender]
    before = len(calls)
    message, created, kind = service.post_message(uid, ctx.chat_id, msg.text)
    ctx.gate_recorded = (msg.gate is not None or msg.offer is not None
                         or bool(ctx.scenario.setup.jev and ctx.scenario.setup.jev.gate is not None))
    ctx.gate.p = msg.gate if msg.gate is not None else ((ctx.scenario.setup.jev.gate if ctx.scenario.setup.jev else 0) or 0.0)
    ctx.gate.offer_p = msg.offer or 0.0
    (fn, args), _ = dispatch.next_step(ctx.chat_id, uid, message, kind, ctx.scenario.setup.user_timezone)
    if fn is not None:
        fn(*args)
    with session_scope() as s:
        row = s.execute(select(Message.text, Message.plan_id).where(
            Message.conversation_id == uuid.UUID(ctx.chat_id), Message.id > message["id"], Message.sender_type == "agent")
            .order_by(Message.id.desc()).limit(1)).first()
        if row is None:                     # a failed run says the plain "Sorry" as a system line (agent_runner.SORRY)
            from app.chat.agent_runner import SORRY
            row = s.execute(select(Message.text, Message.plan_id).where(
                Message.conversation_id == uuid.UUID(ctx.chat_id), Message.id > message["id"],
                Message.sender_type == "system", Message.text == SORRY).limit(1)).first()
    reply, ended_on = (row[0], row[1]) if row else (None, None)
    # The plan this run ended on is the one SeatAll saved its reply under; without a reply, the scenario's plan
    # (or, before there is one, the plan the message made). Never the sender's default plan: it can be another.
    ctx.plan_id = (str(ended_on) if ended_on else None) or ctx.plan_id or plan_store.run_default_plan_id(ctx.chat_id, uid)
    return Step(index, msg.sender, msg.text, reply or "", list(calls[before:]), ctx.plan_id, spoke=reply is not None)


def play_again(ctx: Context, index: int, step: eval_validate.AgainStep) -> Step:
    """Someone taps "Plan it again" on the setup plan: the real endpoint's function (app/chat/again.py)."""
    from app.chat import again
    out = again.offer_again(ctx.setup_plan_id, ctx.users[step.again])
    if out["where"] == "private":
        ctx.again_plan_id = ctx.setup_plan_id
    return Step(index, step.again, f"(taps Plan it again: {out['where']})", out["line"], [], ctx.plan_id, spoke=True)


def play_nudges(ctx: Context, index: int, step: eval_validate.TriggerStep) -> Step:
    """The nudge system's pass for THIS plan only (never every plan: other plans would fire too), with the clock
    set this many hours before the plan starts. The message is written by the real nudge writer (Gemini)."""
    from datetime import timedelta
    from app.agents import triggers
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.services import clock
    with session_scope() as s:
        start = s.get(Plan, uuid.UUID(ctx.plan_id)).start_at
    now = start - timedelta(hours=step.hours_before_start)
    with clock.frozen(now):
        done = triggers._scan_plan(uuid.UUID(ctx.plan_id), now, triggers.settings(), None)
    return Step(index, None, f"(nudge system, {step.hours_before_start} h before)", (done or {}).get("text", ""),
                [], ctx.plan_id, spoke=done is not None)


def play(s: eval_validate.Scenario, mp) -> tuple[Context, list[Step], list[Check]]:
    """Play the messages one by one and check each expectation RIGHT AFTER its message: the database moves on with
    every later message (a check "after message 1" must not see what message 3 did)."""
    ctx = apply_setup(s, mp)
    calls = record_tools(mp)
    events = record_trace(mp)
    steps, checks = [], []
    for i, m in enumerate(s.messages, 1):
        before = len(events)
        if isinstance(m, eval_validate.TriggerStep):
            step = play_nudges(ctx, i, m)
        elif isinstance(m, eval_validate.AgainStep):
            step = play_again(ctx, i, m)
        elif s.chat == "private":
            step = play_private(ctx, i, m, calls)
        else:
            step = play_group(ctx, i, m, calls)
        step.trace = events[before:]
        steps.append(step)
        for n, e in enumerate(s.expect, 1):
            if (e.after or len(s.messages)) == i:
                checks += check_expectation(n, e, step, steps, ctx)
    return ctx, steps, sorted(checks, key=lambda c: c.expect)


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
            "booking_details": [f"{b.status}" + (f" ({b.cancelled_reason})" if b.cancelled_reason else "") for b in bookings],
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
    for phrase in e.reply_must_contain:
        # a bare day of the month ("1") must be a whole day ("1", "1st"), not any digit in the reply
        pattern = rf"\b{phrase}(st|nd|rd|th)?\b" if phrase.isdigit() else re.escape(phrase)
        add(f"reply_must_contain: {phrase!r}", bool(re.search(pattern, step.reply, re.I)),
            f"the reply doesn't say {phrase!r}")
    if e.reply_must_contain_one_of:
        hit = [x for x in e.reply_must_contain_one_of if re.search(re.escape(x), step.reply, re.I)]
        add(f"reply_must_contain_one_of: {' | '.join(e.reply_must_contain_one_of)}", bool(hit),
            "the reply says none of them")
    for phrase in e.reply_must_not_contain:
        found = re.search(re.escape(phrase), step.reply, re.I)
        add(f"reply_must_not_contain: {phrase!r}", not found, f"the reply says {phrase!r}")
    if e.agent_silent is not None:
        add(f"agent_silent: {e.agent_silent}", step.spoke is not e.agent_silent,
            "SeatAll replied" if e.agent_silent else "SeatAll stayed silent")
    if e.nudges:
        out += _check_nudges(n, e.nudges, step)
    if e.claims_backed:
        out += _check_claims(n, step)
    if e.route:
        out += _check_route(n, e.route, step, ctx)
    if e.db:
        out += _check_db(n, e.db, step, ctx)
    return out


# What a reply may only say when a tool did it in the same reply (measurement for the scenarios; not in the app).
from app.agents.claims import CLAIMS          # the same list the live runner checks every reply against


def _check_claims(n, step: Step) -> list[Check]:
    called = {name for name, _ in step.tools}
    out = []
    for what, pattern, evidence in CLAIMS:
        m = pattern.search(step.reply or "")
        if m:
            out.append(Check(n, step.index, f"claims_backed: {what}", bool(called & set(evidence)),
                             f"the reply says {m.group(0)!r} but no {'/'.join(evidence[:2])} ran"))
    if not out:
        out.append(Check(n, step.index, "claims_backed: nothing claimed", True))
    return out


def _check_nudges(n, wanted: dict[str, int], step: Step) -> list[Check]:
    from sqlalchemy import func, select
    from app.db.models import AgentTrigger
    from app.db.session import session_scope
    with session_scope() as s:
        got = dict(s.execute(select(AgentTrigger.kind, func.count()).where(
            AgentTrigger.plan_id == uuid.UUID(step.plan_id)).group_by(AgentTrigger.kind)).all()) if step.plan_id else {}
    return [Check(n, step.index, f"nudges.{k}: {v}", got.get(k, 0) == v, f"{got.get(k, 0)} posted") for k, v in wanted.items()]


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
    if d.plan:
        out += _check_plan(n, step, "db.plan", d.plan, facts, step.plan_id, ctx)
    if d.setup_plan:
        out += _check_plan(n, step, "db.setup_plan", d.setup_plan, _plan_facts(ctx.setup_plan_id), ctx.setup_plan_id, ctx)
    out += _check_rest(n, d, step, ctx, facts)
    return out


def _check_plan(n, step: Step, label: str, p: eval_validate.PlanExpect, facts, plan_id, ctx: Context) -> list[Check]:
    out = []

    def add(name, passed, detail=""):
        out.append(Check(n, step.index, name.replace("db.plan", label, 1), bool(passed), "" if passed else detail))

    if p.new_plan is not None:
        fresh = bool(plan_id) and plan_id != ctx.setup_plan_id
        add(f"db.plan.new_plan: {p.new_plan}", fresh is p.new_plan,
            "it is the setup plan" if p.new_plan else "it is a new plan")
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
            if p.has_time is not None:
                got = facts["start_local"]
                add(f"db.plan.has_time: {p.has_time}", (got is not None) == p.has_time,
                    f"starts {' '.join(got)}" if got else "no time set")
            if p.options is not None:
                add(f"db.plan.options: {p.options}", len(facts["options"]) == p.options, f"{len(facts['options'])} options")
            if p.option_names is not None:
                add(f"db.plan.option_names: {p.option_names}", sorted(facts["options"]) == sorted(p.option_names),
                    f"options are {facts['options']}")
            if p.booking_status:
                add(f"db.plan.booking_status: {p.booking_status}", bool(facts["bookings"]) and facts["bookings"][-1] == p.booking_status,
                    f"bookings: {facts.get('booking_details') or 'none'}")
        elif any(v is not None for v in (p.status, p.organizer, p.start_local, p.options, p.option_names, p.booking_status)) or p.has_time:
            # (has_time: false holds with no plan at all: nothing was saved on a guess)
            add("db.plan", False, "there is no plan")
    return out


def _check_rest(n, d: eval_validate.DbExpect, step: Step, ctx: Context, facts) -> list[Check]:
    out = []

    def add(name, passed, detail=""):
        out.append(Check(n, step.index, name, bool(passed), "" if passed else detail))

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
                f"bookings: {(facts or {}).get('booking_details') or 'none'}")
    if d.turn_downs:
        from sqlalchemy import func, select
        from app.db.models import ActivityEvent
        from app.db.session import session_scope
        from app.memory.turn_downs import TYPE
        for h, want in d.turn_downs.items():
            with session_scope() as db:
                got = db.scalar(select(func.count()).select_from(ActivityEvent).where(
                    ActivityEvent.type == TYPE, ActivityEvent.actor_id == uuid.UUID(ctx.users[h]),
                    ActivityEvent.plan_id == (uuid.UUID(step.plan_id) if step.plan_id else None)))
            add(f"db.turn_downs.{h}: {want}", got == want, f"{got} saved")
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


def fill_day_words(s: eval_validate.Scenario, today=None) -> tuple[eval_validate.Scenario, str | None]:
    """Fill {weekday_ahead}, {day_this} and {day_next} from the day it runs (eval_validate.DAY_WORDS), so "next
    {weekday_ahead}" is ambiguous whatever the date, and {plan_weekday} / {other_weekday} from the setup plan's day
    (eval_validate.PLAN_WORDS). Returns the scenario, and why it is skipped (on a Sunday, for {weekday_ahead})."""
    from datetime import timedelta
    from app.services import clock
    texts = [getattr(m, "text", "") or "" for m in s.messages]
    words = {}
    if any("{weekday_ahead}" in t for t in texts):
        local = today or clock.today_in(s.setup.user_timezone)
        if local.weekday() == 6:
            return s, "skipped: on a Sunday no weekday is still ahead this week, so nothing is ambiguous"
        ahead = local + timedelta(days=1)
        words |= {"weekday_ahead": ahead.strftime("%A"), "day_this": str(ahead.day), "day_next": str((ahead + timedelta(days=7)).day)}
    if any("{" + w + "}" in t for t in texts for w in eval_validate.PLAN_WORDS):
        day = (today or date.today()) + timedelta(days=s.setup.plan.days_ahead)     # the day _make_plan puts it on
        words |= {"plan_weekday": day.strftime("%A"), "other_weekday": (day + timedelta(days=1)).strftime("%A")}
    if not words:
        return s, None

    def fill(text: str) -> str:
        for k, v in words.items():
            text = text.replace("{" + k + "}", v)
        return text
    messages = [m.model_copy(update={"text": fill(m.text)}) if isinstance(m, eval_validate.Message) else m
                for m in s.messages]
    expect = [e.model_copy(update={k: [fill(x) for x in getattr(e, k)]
                                   for k in ("reply_must_contain", "reply_must_contain_one_of", "reply_must_not_contain")})
              for e in s.expect]
    return s.model_copy(update={"messages": messages, "expect": expect}), None


def run_scenario(path: Path, mp) -> Result:
    s, errors = eval_validate.validate_file(path)
    if errors:
        return Result(path.stem, [], [], error="invalid scenario: " + "; ".join(errors))
    s, skipped = fill_day_words(s)
    if skipped:
        return Result(s.id, [], [], s.known_failure, error=skipped, routing_mode=routing_mode(s))
    mode, since = routing_mode(s), _last_decision_id()
    try:
        ctx, steps, checks = play(s, mp)
    except Exception as exc:                      # a setup or runner problem, reported, never a crash of the run
        return Result(s.id, [], [], s.known_failure, error=f"{type(exc).__name__}: {exc}", routing_mode=mode)
    checks += _check_no_sorry(s, steps)
    tokens, calls = _usage(ctx.chat_id, since)
    result = Result(s.id, checks, steps, s.known_failure, routing_mode=mode, input_tokens=tokens, model_calls=calls)
    try:
        write_trace(result)
    except Exception as exc:                      # a trace is for reading later; never fail the run over it
        print(f"could not write the trace for {s.id}: {exc}")
    return result


def _check_no_sorry(s: eval_validate.Scenario, steps: list[Step]) -> list[Check]:
    """Every scenario: a turn that failed ("Sorry, I couldn't finish that") is a failure, even when the database
    checks still pass, unless the scenario makes the model fail on purpose (setup.model: fails_first)."""
    from app.chat.agent_runner import SORRY
    if s.setup.model == "fails_first":
        return []
    return [Check(0, st.index, "no failed turn", False, "the reply was the plain Sorry: the run failed")
            for st in steps if (st.reply or "").strip() == SORRY]


def _last_decision_id() -> int:
    from sqlalchemy import func, select
    from app.db.models import ActivityEvent
    from app.db.session import session_scope
    with session_scope() as s:
        return s.scalar(select(func.max(ActivityEvent.id))) or 0


def _usage(chat_id: str, since: int) -> tuple[int, int]:
    """Input tokens and model calls of this scenario's agent runs (usage rows logged after `since`)."""
    from app.agents import decisions
    rows = [r for r in decisions.decisions(conversation_id=chat_id, point="usage") if r["id"] > since]
    out = [r.get("output") or {} for r in rows]
    return sum(int(o.get("input_tokens") or 0) for o in out), sum(int(o.get("model_calls") or 0) for o in out)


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
        lines.append(f"  {mark:<5}  {r.scenario:<44} {passed}/{len(r.checks)} checks   routing {r.routing_mode or '?'}, "
                     f"{r.model_calls} model calls, {r.input_tokens:,} input tokens")
        for c in r.checks:
            if not c.passed:
                step = next((st for st in r.steps if st.index == c.after), None)
                lines.append(f"           x {c.name}  (after message {c.after}): {c.detail}")
                if step is not None:
                    lines.append(f"             tools: {[name for name, _ in step.tools] or 'none'}")
                if step is not None and step.reply:
                    lines.append(f"             reply: {step.reply[:240]!r}")
    scen = [r for r in results if not r.error]
    lines.append(f"\n  {sum(r.passed for r in scen)} of {len(scen)} scenario runs passed; {ok} of {total} checks"
                 + (f"; {len(results) - len(scen)} not run" if len(scen) < len(results) else "")
                 + f"; {sum(r.model_calls for r in scen)} model calls, {sum(r.input_tokens for r in scen):,} input tokens")
    runs: dict[str, list[Result]] = {}
    for r in scen:
        runs.setdefault(r.scenario, []).append(r)
    if any(len(v) > 1 for v in runs.values()):              # repeats: Gemini varies, so read pass rates
        lines.append("\n  Pass rate per scenario (Gemini varies between runs):")
        for name, rs in sorted(runs.items(), key=lambda kv: sum(r.passed for r in kv[1]) / len(kv[1])):
            flaky = sorted({c.name for r in rs for c in r.checks if not c.passed})
            tokens = sum(r.input_tokens for r in rs) // len(rs)
            lines.append(f"    {sum(r.passed for r in rs)}/{len(rs)}  {name:<44} ~{tokens:,} input tokens a run"
                         + (f"   (failed: {'; '.join(flaky)})" if flaky else ""))
    return "\n".join(lines)
