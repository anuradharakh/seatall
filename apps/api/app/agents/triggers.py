"""Event-driven nudges: the agent speaks up in a plan's chat when the plan reaches a moment the group should hear about.

Until now the agent spoke only when mentioned. A background job (scripts/run_agent_triggers.py; Cloud
Scheduler later) calls `scan()`, which looks at every open group plan and fires at most one nudge per
plan per pass:

  rules     pure functions of (facts, now) -> Fire | None. No database, no LLM: unit-tested on their own.
  claim     one agent_triggers row per (plan, rule, state). The unique key makes a state fire once even
            when two scanners run; a cooldown and a per-plan cap stop a stuck plan from spamming the group.
  compose   a separate ReAct agent with read-only tools and no memory writes writes the message
            (a fixed sentence when Gemini is unavailable). It can never book, vote or change the plan.
  post      an agent message in the plan's chat (the same chat the venue-cancel notice uses) plus bell
            alerts with existing notification types. It replies to nobody, so it opens no answer window:
            people answer with @SeatAll or the RSVP / vote buttons.

Every fire and every skip that matters is logged with decisions.log_decision(point="trigger").
"""

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.agents import decisions, plan_status
from app.db.models import AgentTrigger, Plan, PlanParticipant, User
from app.db.session import session_scope
from app.persistence import plan_chat
from app.persistence import plans as plan_store
from app.persistence.messages import save_message
from app.services import clock

log = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def settings() -> dict:
    return {
        "pending_hours": _env_int("SEATALL_TRIGGER_PENDING_HOURS", 24),      # silent this long -> reminder
        "approaching_hours": _env_int("SEATALL_TRIGGER_APPROACHING_HOURS", 24),  # starts within -> nudge if unsettled
        "cooldown_minutes": _env_int("SEATALL_TRIGGER_COOLDOWN_MINUTES", 120),   # between two nudges in one plan
        "max_per_plan": _env_int("SEATALL_TRIGGER_MAX_PER_PLAN", 4),             # nudges a plan can ever get
        "weather_hours": _env_int("SEATALL_TRIGGER_WEATHER_HOURS", 24),          # starts within -> check the forecast
    }


@dataclass(frozen=True)
class Fire:
    kind: str           # one of models.plans.TRIGGER_KINDS
    fingerprint: str    # the state it fired on: the same state never fires twice
    event: str          # what happened, for the composer and the decision log (group-visible facts only)
    alert: str          # notification type (existing ones only)
    notify: str         # who gets the bell: "organizer" | "pending" | "everyone"


# ── Rules (pure) ──────────────────────────────────────────────────────────────
# `f` is plan_status.facts(...) plus `start_at` (aware datetime or None) and `pending_since`
# ({name: invited_at} for members who haven't answered).

def all_responded(f: dict, now: datetime, cfg: dict) -> Fire | None:
    r = f["rsvp"]
    if r["participants"] < 2 or r["pending"]:
        return None
    return Fire("all_responded", f"participants={r['participants']}",
                f"Everyone has answered: {r['accepted']} in, {r['declined']} can't make it.", "plan_updated", "organizer")


def vote_tie(f: dict, now: datetime, cfg: dict) -> Fire | None:
    v = f["votes"]
    if not v["all_voted"] or len(v["leading"]) < 2:
        return None
    names = " and ".join(o["name"] for o in v["leading"])
    return Fire("vote_tie", ",".join(sorted(o["option_id"] for o in v["leading"])),
                f"Everyone has voted and it's a tie between {names}.", "reminder", "organizer")


def vote_winner(f: dict, now: datetime, cfg: dict) -> Fire | None:
    v = f["votes"]
    if not v["all_voted"] or len(v["leading"]) != 1 or v["eligible"] < 2:
        return None
    (top,) = v["leading"]
    return Fire("vote_winner", top["option_id"], f"Everyone has voted; {top['name']} has the most votes.",
                "ready_to_book", "organizer")


def pending_too_long(f: dict, now: datetime, cfg: dict) -> Fire | None:
    late = sorted(n for n, since in f["pending_since"].items() if now - since >= timedelta(hours=cfg["pending_hours"]))
    if not late:
        return None
    return Fire("pending_too_long", ",".join(late),
                f"{len(late)} {'person hasn' if len(late) == 1 else 'people haven'}'t answered for over "
                f"{cfg['pending_hours']} hours.", "reminder", "pending")


def start_approaching(f: dict, now: datetime, cfg: dict) -> Fire | None:
    start, open_items = f["start_at"], plan_status.blockers(f)
    if start is None or not open_items or not (now < start <= now + timedelta(hours=cfg["approaching_hours"])):
        return None
    return Fire("start_approaching", start.isoformat(),
                f"The plan starts {f['when']} and is still open: {', '.join(open_items)}.", "reminder", "everyone")


RISK_WORDS = {"rain": "rain is likely", "wind": "it'll be windy", "cold": "it'll be cold", "heat": "it'll be very hot"}
WEATHER_STATUSES = ("ready_to_book", "booked")       # a weather nudge is for a plan that's (nearly) settled


def weather_risk(f: dict, now: datetime, cfg: dict) -> Fire | None:
    """About a day before a settled plan that is exposed to the weather, when the forecast has a risk (S24e).
    `f["weather"]` is the forecast (weather.Forecast.as_dict()), filled in only for plans in the window. The
    fingerprint is the day and the risk, so the same risk fires once and a changed one (rain -> cold) once more."""
    start, w = f["start_at"], f.get("weather") or {}
    if (start is None or f["status"] not in WEATHER_STATUSES or not f.get("weather_exposed")
            or not (now < start <= now + timedelta(hours=cfg["weather_hours"]))
            or w.get("status") != "ok" or w.get("risk", "none") == "none"):
        return None
    facts = [w.get("summary") or "", f"{w['precip_chance']}% chance of rain" if w.get("precip_chance") else "",
             f"{w['temp_f']}–{w['temp_high_f']}°F" if w.get("temp_f") is not None else "",
             f"wind up to {w['wind_mph']} mph" if w.get("wind_mph") else ""]
    why = _why_exposed((f.get("weather_reasons") or [""])[0])
    return Fire("weather_risk", f"{start.date().isoformat()}:{w['risk']}",
                f"the forecast for {f['when']} says {RISK_WORDS.get(w['risk'], w['risk'])} "
                f"({'; '.join(x for x in facts if x)}){f', and {why}' if why else ''}.",
                "reminder", "everyone")


def _why_exposed(reason: str) -> str:
    """weather.exposure's reason, as the group would say it."""
    if reason == "outdoor seating":
        return "the place has outdoor seating"
    if reason == "a rooftop":
        return "it's on a rooftop"
    return "it's outdoors" if reason.startswith("an outdoor outing") else ""


# In priority order: one nudge per plan per pass, the most useful first.
RULES: list[Callable] = [start_approaching, vote_winner, vote_tie, all_responded, pending_too_long]


def evaluate(f: dict, now: datetime, cfg: dict) -> list[Fire]:
    """Every rule that holds for this plan right now (pure). The planning rules are for plans still being decided;
    the weather rule also covers booked ones (that's when it matters most), and comes first."""
    fires = [fire] if (fire := weather_risk(f, now, cfg)) is not None else []
    if f["status"] in plan_store.OPEN and f["booking"] is None:
        fires += [fire for rule in RULES if (fire := rule(f, now, cfg)) is not None]
    return fires


# ── Composing the message ─────────────────────────────────────────────────────

TRIGGER_PROMPT = """You are SeatAll, the planning assistant in a group chat. Nobody mentioned you: you are speaking
up because the plan reached a moment the group should hear about. Write ONE short, friendly message (1-3 sentences)
for the whole group.

- Call get_plan_status first and use only what it says.
- Report in aggregate ("3 of 4 are in", "everyone voted"); never say who voted for what, and never share anyone's
  preferences or private details.
- Say what would move the plan forward and who decides: only the organizer books, reschedules or picks between
  tied options. To book, the place needs at least one vote and must be the top choice (a tie for the top is fine).
- You cannot book, vote, RSVP or change anything, and you must not claim you did. Don't ask a question that only
  you could answer later; people reply with @SeatAll or the buttons.
- A weather nudge: use only the forecast in the event (never add weather of your own), say it once and plainly,
  and offer to find an indoor backup if they mention @SeatAll."""

FALLBACK = {
    "all_responded": "Everyone has answered. {organizer}, you can book whenever you're ready.",
    "vote_tie": "Everyone has voted and it's a tie. {organizer}, it's your call: pick one and I'll set it up.",
    "vote_winner": "Everyone has voted. {organizer}, the top pick is ready to book when you are.",
    "pending_too_long": "A few people haven't answered yet. Tap Works for me or Can't make it so {organizer} can plan.",
    "start_approaching": "This plan starts soon and isn't settled yet. Mention @SeatAll if you want help finishing it.",
    "weather_risk": "Heads up: {event} Mention @SeatAll if you'd like an indoor backup.",
}

_agent = None


def _trigger_agent():
    """A ReAct agent with the read-only status tool and no checkpointer: a nudge never enters the plan's memory."""
    global _agent
    if _agent is None:
        from langchain_core.messages import SystemMessage
        from langgraph.prebuilt import create_react_agent
        from app.agents.orchestrator import _build_llm
        from app.agents.tools import get_plan_status

        def prompt(state, config=None):
            from app.agents.context import current_ids, current_plan_ref
            from app.agents import plan_context
            user_id, chat_id = current_ids(config)
            block = plan_context.build(chat_id, current_plan_ref(config), user_id)
            return [SystemMessage(content=TRIGGER_PROMPT + "\n\n" + block)] + list(state["messages"])

        _agent = create_react_agent(_build_llm(), tools=[get_plan_status], prompt=prompt)
    return _agent


def compose_with_agent(plan: dict, fire: Fire) -> tuple[str, str]:
    """(text, model) from the restricted agent; raises on failure (the caller falls back)."""
    config = {"configurable": {"user_id": plan["organizer_id"], "chat_id": plan["thread_id"],
                               "thread_id": plan["plan_id"], "run": {"plan_id": plan["plan_id"]}},
              "recursion_limit": 5}
    out = _trigger_agent().invoke(
        {"messages": [{"role": "user", "content": f"[system event: {fire.kind} plan_id={plan['plan_id']}] {fire.event}"}]},
        config=config)
    last = out["messages"][-1]
    text = last.content if isinstance(last.content, str) else "".join(
        p.get("text", "") for p in last.content if isinstance(p, dict))
    if not text.strip() or getattr(last, "tool_calls", None):
        raise ValueError("the trigger agent wrote no message")
    return text.strip(), os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


def compose(plan: dict, fire: Fire, writer: Callable | None = None) -> tuple[str, str]:
    """The message to post, and which model wrote it ("fallback" for the fixed sentence)."""
    try:
        return (writer or compose_with_agent)(plan, fire)
    except Exception:
        log.warning("trigger agent failed for %s on plan %s; using the fixed message", fire.kind, plan["plan_id"],
                    exc_info=True)
        return FALLBACK[fire.kind].format(organizer=plan["organizer_name"] or "the organizer", event=fire.event), "fallback"


# ── Scanning, claiming, posting ───────────────────────────────────────────────

def _open_group_plans(s, now: datetime | None = None, cfg: dict | None = None) -> list[Plan]:
    """Plans still being decided that have a group to talk to (two or more people), and booked ones starting within
    the weather window (S24e: only the weather rule applies to them)."""
    many = select(PlanParticipant.plan_id).group_by(PlanParticipant.plan_id).having(func.count() >= 2)
    now, cfg = now or clock.utc_now(), cfg or settings()
    soon = (Plan.status == "booked") & (Plan.start_at > now) & (Plan.start_at <= now + timedelta(hours=cfg["weather_hours"]))
    return list(s.scalars(select(Plan).where(Plan.status.in_(plan_store.OPEN) | soon, Plan.id.in_(many))))


def _trigger_facts(s, plan: Plan, now: datetime | None = None, cfg: dict | None = None) -> dict:
    f = plan_status.facts(s, plan)
    pending = s.execute(select(PlanParticipant.user_id, PlanParticipant.created_at).where(
        PlanParticipant.plan_id == plan.id, PlanParticipant.response_status == "pending",
        PlanParticipant.user_id.is_not(None))).all()
    names = {u.id: u.display_name for u in s.scalars(select(User).where(User.id.in_([u for u, _ in pending])))}
    out = {**f, "start_at": plan.start_at, "pending_since": {names.get(u, "Someone"): at for u, at in pending}}
    return {**out, **_weather_facts(s, plan, now or clock.utc_now(), cfg or settings())}


def _weather_facts(s, plan: Plan, now: datetime, cfg: dict) -> dict:
    """The forecast, only for a settled plan in the weather window that is exposed (so NWS is asked rarely)."""
    from app.agents import routing
    from app.services import weather
    start = plan.start_at
    if plan.status not in WEATHER_STATUSES or start is None or not (now < start <= now + timedelta(hours=cfg["weather_hours"])):
        return {}
    venue = weather.plan_venue(s, plan)
    exposed, reasons = weather.exposure(venue, routing._history(str(plan.id), plan.thread_id or "").activity)
    if not exposed:
        return {"weather_exposed": False}
    f = weather.forecast(start, (venue or {}).get("lat"), (venue or {}).get("lng"))
    return {"weather_exposed": True, "weather_reasons": reasons, "weather": f.as_dict()}


def _held_back(s, plan_id, now: datetime, cfg: dict) -> str | None:
    """Why this plan gets no nudge now (cap or cooldown), else None."""
    count, last = s.execute(select(func.count(), func.max(AgentTrigger.fired_at))
                            .where(AgentTrigger.plan_id == plan_id)).one()
    if count >= cfg["max_per_plan"]:
        return "cap"
    if last is not None and now - last < timedelta(minutes=cfg["cooldown_minutes"]):
        return "cooldown"
    return None


def _claim(s, plan_id, fire: Fire, now: datetime):
    """Insert the trigger row; None if this exact state already fired (here or in another scanner)."""
    return s.scalar(insert(AgentTrigger).values(plan_id=plan_id, kind=fire.kind, fingerprint=fire.fingerprint, fired_at=now)
                    .on_conflict_do_nothing(constraint="uq_agent_triggers_plan_kind_fingerprint")
                    .returning(AgentTrigger.id))


def _fired(s, plan_id) -> set[tuple[str, str]]:
    return set(s.execute(select(AgentTrigger.kind, AgentTrigger.fingerprint).where(AgentTrigger.plan_id == plan_id)).all())


def scan(writer: Callable | None = None) -> list[dict]:
    """One pass over every open group plan. Returns what was posted (for the job's log and tests)."""
    now, cfg, posted = clock.utc_now(), settings(), []
    with session_scope() as s:
        plan_ids = [p.id for p in _open_group_plans(s, now, cfg)]
    for plan_id in plan_ids:
        try:
            done = _scan_plan(plan_id, now, cfg, writer)
        except Exception:
            log.exception("trigger scan failed for plan %s", plan_id)
            continue
        if done:
            posted.append(done)
    return posted


def _scan_plan(plan_id, now: datetime, cfg: dict, writer: Callable | None) -> dict | None:
    with session_scope() as s:
        plan = s.get(Plan, plan_id)
        f = _trigger_facts(s, plan, now, cfg)
        already = _fired(s, plan.id)
        fresh = [fire for fire in evaluate(f, now, cfg) if (fire.kind, fire.fingerprint) not in already]
        if not fresh:
            return None
        fire = fresh[0]
        held = _held_back(s, plan.id, now, cfg)
        conv = plan_chat.conversation_id(s, plan)
        info = {"plan_id": str(plan.id), "thread_id": plan.thread_id or str(conv), "organizer_id": str(plan.organizer_id),
                "organizer_name": f["organizer"], "conversation_id": str(conv) if conv else None}
        if held or conv is None:
            route, output = f"skip:{held or 'no_chat'}", {"kind": fire.kind, "fingerprint": fire.fingerprint}
            last = decisions.decisions(plan_id=info["plan_id"], point="trigger", limit=1)
            if not last or (last[0]["route"], last[0]["output"]) != (route, output):    # once, not every pass
                decisions.log_decision("trigger", plan_id=info["plan_id"], conversation_id=info["conversation_id"],
                                       input_summary=fire.event, output=output, route=route)
            return None
        trigger_id = _claim(s, plan.id, fire, now)
        if trigger_id is None:
            return None                                   # another scanner took it a moment ago
        organizer, pending_ids = plan.organizer_id, list(s.scalars(select(PlanParticipant.user_id).where(
            PlanParticipant.plan_id == plan.id, PlanParticipant.response_status == "pending",
            PlanParticipant.user_id.is_not(None))))

    with decisions.timed() as t:
        text, model = compose(info, fire, writer)
    message_id = save_message(info["conversation_id"], info["organizer_id"], text, sender_type="agent", plan_id=info["plan_id"])
    with session_scope() as s:
        row = s.get(AgentTrigger, trigger_id)
        row.message_id = message_id
        only = {"organizer": [organizer], "pending": pending_ids, "everyone": None}[fire.notify]
        plan_chat.notify(s, s.get(Plan, plan_id), fire.alert, text, only=only)
    decisions.log_decision("trigger", plan_id=info["plan_id"], conversation_id=info["conversation_id"],
                           input_summary=fire.event, output={"kind": fire.kind, "fingerprint": fire.fingerprint,
                                                             "message_id": message_id, "text": text},
                           confidence=1.0, route="post", latency_ms=t["ms"], model=model)
    return {"plan_id": info["plan_id"], "kind": fire.kind, "text": text, "message_id": message_id, "model": model}
