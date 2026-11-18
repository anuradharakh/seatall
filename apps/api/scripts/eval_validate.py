"""Check every agent scenario in evals/scenarios/*.yaml (S24c). No Gemini, no Jev, no database: safe for CI.

    make eval-validate

A scenario is one short chat with checkable expectations only (tools called or not, the database afterwards, words
the reply must not contain, the route, staying silent). No exact wording. The format is in evals/README.md; the
runner that replays scenarios through the real agent is the next rollout step.

Checks: the format (unknown keys are errors, so a typo can't silently weaken a test), and that everything a scenario
names is real: the seed group and its members, the people, the tools, the route labels, the plan / RSVP / booking
states and the time zone.
"""

import sys
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SCENARIOS = Path(__file__).resolve().parents[1] / "evals" / "scenarios"
PLAN_STATUS = Literal["draft", "planning", "ready_to_book", "booked", "completed", "cancelled"]
RSVP = Literal["pending", "accepted", "declined"]
BOOKING_STATUS = Literal["held", "confirmed", "failed", "not_reservable", "cancelled"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Message(Strict):
    sender: str = Field(alias="from")         # a seed handle: "anu"
    text: str = Field(min_length=1)
    gate: float | None = Field(default=None, ge=0, le=1)   # recorded speak-gate answer for this untagged message
    offer: float | None = Field(default=None, ge=0, le=1)  # recorded answer to the plan offer's question (A4)


class TriggerStep(Strict):
    """The nudge system runs once (S21e), with the clock set this many hours before the plan starts."""
    trigger: Literal["scan"]
    hours_before_start: float = Field(default=20, gt=0, le=72)


class AgainStep(Strict):
    """This person taps "Plan it again" on the setup plan (app/chat/again.py): a group plan's line is posted in the
    group chat; in a private chat the next message is their first reply to it."""
    again: str                                # a seed handle, someone in the plan


class BookingSetup(Strict):
    option: str                               # one of the plan's option names
    status: BOOKING_STATUS = "confirmed"


class PlanSetup(Strict):
    """A plan that exists before the chat starts. Dates are relative, so a scenario never expires."""
    organizer: str
    participants: list[str] = []
    days_ahead: int = Field(default=5, ge=-60, le=60)          # below 0: a plan whose day has gone by
    time: str | None = Field(default="19:00", pattern=r"^\d{2}:\d{2}$")     # null: the plan has no time yet
    status: PLAN_STATUS = "planning"
    budget_tier: int | None = Field(default=None, ge=1, le=4)
    area: str | None = None
    options: list[str] = []                  # venue names, ranked in this order
    rsvps: dict[str, RSVP] = {}
    votes: dict[str, str] = {}               # voter -> option name
    booking: BookingSetup | None = None


class Route(Strict):
    what: str | list[str] | None = None
    where: str | list[str] | None = None
    occasion: str | list[str] | None = None


class JevSetup(Strict):
    """Recorded Jev answers: a scenario never depends on the live model (its routing set measures that)."""
    gate: float | None = Field(default=None, ge=0, le=1)     # S23a speak gate: probability it's meant for SeatAll
    routing: Route | None = None


class VenueSetup(Strict):
    """A place the venue search returns, in rank order, and whether the booking service can seat the party."""
    name: str
    table: Literal["open", "no_tables", "too_small"] = "open"
    outdoor_seating: bool = False             # from Google Places; makes a plan there exposed to the weather


class EventSetup(Strict):
    """An event the stored events list holds (A2), on a day relative to the run, so a scenario never expires."""
    title: str
    category: Literal["music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "sports", "social",
                      "family", "other"] = "music"
    days_ahead: int = Field(default=3, ge=1, le=13)          # within the two weeks search_events looks at by default
    time: str | None = Field(default="19:30", pattern=r"^\d{2}:\d{2}$")   # null: a day-long event with no start time
    venue: str = "Empty Bottle"
    neighborhood: str | None = None
    price: str | None = "$18"
    free: bool = False


class WeatherSetup(Strict):
    """A recorded forecast for the plan (S24e): scenarios never call the live weather service."""
    status: Literal["ok", "too_far_ahead", "unknown"] = "ok"
    risk: Literal["none", "rain", "wind", "cold", "heat"] = "none"
    summary: str = ""
    precip_chance: int | None = Field(default=None, ge=0, le=100)
    temp_f: int | None = None
    wind_mph: int | None = Field(default=None, ge=0)


class Setup(Strict):
    plan: PlanSetup | None = None
    venues: list[VenueSetup] = []            # what the Places search returns, best first (empty: the live search)
    user_timezone: str = "America/Chicago"
    routing_mode: Literal["off", "shadow", "on"] = "off"

    @field_validator("routing_mode", mode="before")
    @classmethod
    def _yaml_on_off(cls, v):
        """YAML reads a bare off / on as false / true: accept them as written."""
        return {False: "off", True: "on"}.get(v, v) if isinstance(v, bool) else v
    search: Literal["ok", "empty", "fails"] = "ok"            # Google Places
    events: list[EventSetup] = []            # what the events list holds (empty: the stored list, or events_list)
    events_list: Literal["stored", "empty", "fails"] = "stored"   # empty: nothing listed; fails: the list can't be read
    booking_service: Literal["up", "down"] = "up"
    table: Literal["available", "slot_full", "closed"] = "available"   # at the yes: the table was just taken / the venue is closed
    model: Literal["ok", "fails_first"] = "ok"                         # fails_first: the first agent run's model call fails
    jev: JevSetup | None = None
    weather: WeatherSetup | None = None


class PlanExpect(Strict):
    status: PLAN_STATUS | None = None
    start_local: str | None = Field(default=None, pattern=r"^(\w+ )?\d{2}:\d{2}$")   # "19:00" or "friday 20:00"
    timezone: str | None = None
    organizer: str | None = None
    budget_tier: int | None = Field(default=None, ge=1, le=4)
    exists: bool | None = None
    has_time: bool | None = None                             # the plan has a start time (false: nothing saved on a guess)
    options: int | None = Field(default=None, ge=0)          # how many venue options the plan has
    option_names: list[str] | None = None                    # exactly these options (any order), from setup.venues
    new_plan: bool | None = None                             # the plan is not the setup plan (a past plan wasn't reused)
    booking_status: BOOKING_STATUS | None = None             # its newest booking's status


class BookingExpect(Strict):
    count: int | None = Field(default=None, ge=0)
    status: BOOKING_STATUS | None = None


class DbExpect(Strict):
    plan: PlanExpect | None = None
    rsvp: dict[str, RSVP | None] = {}        # person -> their answer, or null for "not in the plan"
    votes: dict[str, str | None] = {}        # voter -> option name, "any" (some option), or null for "no vote"
    booking: BookingExpect | None = None
    profile_unchanged: list[str] = []        # these people's saved preferences must not change
    turn_downs: dict[str, int] = {}          # person -> how many reasons for turning a place down are saved as theirs (A5)
    profile: dict[str, dict[str, str]] = {}  # person -> {field: a value it must contain}
    setup_plan: PlanExpect | None = None     # the plan the chat started with (e.g. a past plan left as it was)


class Expect(Strict):
    after: int | None = Field(default=None, ge=1)   # after this message (1-based); default: the last one
    tools_called: list[str] = []
    tools_called_one_of: list[str] = []       # at least one of these (e.g. scout_venues or search_places)
    tools_not_called: list[str] = []
    tool_args: dict[str, dict] = {}           # tool -> arguments it must have been called with (a subset)
    reply_must_not_contain: list[str] = []    # case-insensitive
    reply_must_contain: list[str] = []        # every one of these, case-insensitive (may use {day_this}, {day_next})
    reply_must_contain_one_of: list[str] = [] # at least one of these, case-insensitive ("bowling" or "concert")
    agent_silent: bool | None = None
    nudges: dict[str, int] = {}               # nudge kind -> how many were posted in the plan so far
    claims_backed: bool | None = None         # what the reply says it did (RSVP, "I'll look for...") a tool did
    route: Route | None = None
    db: DbExpect | None = None
    note: str = ""


class Scenario(Strict):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    title: str
    source: str                               # where it comes from: "QA TEST_001", "S24 brief case 3", ...
    chat: Literal["group", "private"]
    group: str | None = None                  # a seed group key, for a group chat
    tags: list[str] = []
    known_failure: str | None = None          # why it is expected to fail today (a bug not fixed yet)
    setup: Setup = Setup()
    messages: list[Message | TriggerStep | AgainStep] = Field(min_length=1)   # messages, nudge runs, Plan it again taps
    expect: list[Expect] = Field(min_length=1)


# ── What a scenario may name ────────────────────────────────────────────────────────────────────────────────

def _seed():
    from seed import data
    people = {u["handle"] for u in data.USERS}
    groups = {}
    for g in data.GROUPS + getattr(data, "DEMO_GROUPS", []):
        members = {g["admin"]} | {m if isinstance(m, str) else m["handle"] for m in g.get("members", [])
                                  if isinstance(m, str) or m.get("status", "active") == "active"}
        groups[g["key"]] = members
    return people, groups


def _options(v) -> list:
    return [] if v is None else (v if isinstance(v, list) else [v])


# Filled in by the runner from the day it runs, so a scenario about an ambiguous "next <weekday>" is ambiguous whatever
# the date: {weekday_ahead} is tomorrow's weekday (still ahead this week, Mon–Sat), {day_this} its day of the month and
# {day_next} the one a week later. On a Sunday nothing is ambiguous and such a scenario is skipped.
DAY_WORDS = {"weekday_ahead", "day_this", "day_next"}
# Filled from the setup plan's day (today + days_ahead): {plan_weekday} is the weekday it is on, {other_weekday} the next
# day's, so a message can name the plan's real day, or a day it isn't on ("cancel Friday's booking" on a Thursday
# booking), whatever day the scenario runs.
PLAN_WORDS = {"plan_weekday", "other_weekday"}


def check(s: Scenario) -> list[str]:
    """Everything the scenario names that doesn't exist. Empty when it is fine."""
    import re
    errors_days = []
    plan_day = bool(s.setup.plan and s.setup.plan.days_ahead >= 0)
    for i, m in enumerate(s.messages, 1):
        for word in re.findall(r"{(\w+)}", getattr(m, "text", "") or ""):
            if word not in {"weekday_ahead"} | PLAN_WORDS:
                errors_days.append(f"messages[{i}]: unknown placeholder {{{word}}} (only {{weekday_ahead}}, {{plan_weekday}}, {{other_weekday}})")
            elif word in PLAN_WORDS and not plan_day:
                errors_days.append(f"messages[{i}]: {{{word}}} needs a setup plan on a day ahead (setup.plan.days_ahead 0 or more)")
    for i, e in enumerate(s.expect, 1):
        for word in re.findall(r"{(\w+)}", " ".join(e.reply_must_contain + e.reply_must_contain_one_of + e.reply_must_not_contain)):
            if word not in DAY_WORDS | PLAN_WORDS:
                errors_days.append(f"expect[{i}]: unknown placeholder {{{word}}} in a reply check")
            elif word in PLAN_WORDS and not plan_day:
                errors_days.append(f"expect[{i}]: {{{word}}} needs a setup plan on a day ahead")
    from app.agents.tools import ALL_TOOLS
    from app.registry import outings
    people, groups = _seed()
    tools = {t.name for t in ALL_TOOLS}
    whats = set(outings.load()) | set(outings.unspecified()) | {"mixed", "unclear", "not_planning"}
    errors = []

    def person(name, where):
        if name not in people:
            errors.append(f"{where}: unknown person {name!r}")

    said = [(i, m) for i, m in enumerate(s.messages, 1) if isinstance(m, Message)]
    for i, m in said:
        if m.gate is not None and (s.chat != "group" or "@seatall" in m.text.lower()):
            errors.append(f"message {i}: a gate answer only applies to an untagged message in a group chat")
        if m.offer is not None and (s.chat != "group" or "@seatall" in m.text.lower()):
            errors.append(f"message {i}: an offer answer only applies to an untagged message in a group chat")
    for i, m in enumerate(s.messages, 1):
        if isinstance(m, AgainStep):
            if not s.setup.plan or s.setup.plan.days_ahead >= 0:
                errors.append(f"message {i}: Plan it again needs a past plan (setup.plan.days_ahead below 0)")
            elif m.again != s.setup.plan.organizer and m.again not in s.setup.plan.participants:
                errors.append(f"message {i}: {m.again} is not in the setup plan")
    if any(isinstance(m, TriggerStep) for m in s.messages):
        if not (s.setup.plan and s.chat == "group"):
            errors.append("messages: a nudge-system run needs a plan in a group chat (setup.plan)")
    if s.chat == "group":
        if s.group not in groups:
            errors.append(f"group: unknown seed group {s.group!r}")
        members = groups.get(s.group, set())
        for i, m in said:
            person(m.sender, f"message {i}")
            if m.sender in people and members and m.sender not in members:
                errors.append(f"message {i}: {m.sender} is not an active member of {s.group}")
    else:
        if s.group:
            errors.append("group: a private chat has no group")
        senders = {m.sender for _, m in said}
        if len(senders) > 1:
            errors.append(f"messages: a private chat has one sender, got {sorted(senders)}")
        for i, m in said:
            person(m.sender, f"message {i}")
    try:
        ZoneInfo(s.setup.user_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        errors.append(f"setup.user_timezone: unknown time zone {s.setup.user_timezone!r}")

    names = [v.name for v in s.setup.venues]
    if len(names) != len(set(names)):
        errors.append("setup.venues: names must be unique")
    if names and s.setup.search != "ok":
        errors.append("setup.venues: the search can't both fail and return venues")
    p = s.setup.plan
    if p:
        person(p.organizer, "setup.plan.organizer")
        for h in p.participants:
            person(h, "setup.plan.participants")
        for h in list(p.rsvps) + list(p.votes):
            if h not in p.participants and h != p.organizer:
                errors.append(f"setup.plan: {h} has an RSVP or vote but is not in the plan")
        for voter, option in p.votes.items():
            if option not in p.options:
                errors.append(f"setup.plan.votes: {voter} votes for {option!r}, not one of the options")
        if p.booking and p.booking.option not in p.options:
            errors.append(f"setup.plan.booking: {p.booking.option!r} is not one of the options")

    def route(r: Route | None, where: str):
        if r is None:
            return
        for w in _options(r.what):
            if w not in whats:
                errors.append(f"{where}.what: unknown {w!r}")
        for w in _options(r.where):
            if w not in ("out", "home", "not_said"):
                errors.append(f"{where}.where: unknown {w!r}")
        for o in _options(r.occasion):
            if o not in outings.occasions():
                errors.append(f"{where}.occasion: unknown {o!r}")

    if s.setup.jev:
        route(s.setup.jev.routing, "setup.jev.routing")
    if s.setup.events and s.setup.events_list != "stored":
        errors.append("setup.events: list events, or set events_list to empty / fails, not both")
    for i, e in enumerate(s.expect, 1):
        where = f"expect {i}"
        if e.after is not None and e.after > len(s.messages):
            errors.append(f"{where}.after: there are only {len(s.messages)} messages")
        if len(e.reply_must_contain_one_of) == 1:
            errors.append(f"{where}.reply_must_contain_one_of: list two or more (one phrase goes in reply_must_contain)")
        if len(e.tools_called_one_of) == 1:
            errors.append(f"{where}.tools_called_one_of: list two or more (one tool goes in tools_called)")
        for t in e.tools_called + e.tools_called_one_of + e.tools_not_called + list(e.tool_args):
            if t not in tools:
                errors.append(f"{where}: unknown tool {t!r}")
        if set(e.tools_called) & set(e.tools_not_called):
            errors.append(f"{where}: a tool is both called and not called")
        for t in e.tool_args:
            if t not in e.tools_called:
                errors.append(f"{where}.tool_args: {t} is not in tools_called")
        route(e.route, f"{where}.route")
        if e.db:
            for h in list(e.db.rsvp) + list(e.db.votes) + e.db.profile_unchanged + list(e.db.profile) + list(e.db.turn_downs):
                person(h, f"{where}.db")
            for voter, option in e.db.votes.items():
                if option not in (None, "any") and s.setup.plan and option not in s.setup.plan.options:
                    errors.append(f"{where}.db.votes: {voter} -> {option!r} is not one of the setup's options")
            if e.db.plan and e.db.plan.organizer:
                person(e.db.plan.organizer, f"{where}.db.plan.organizer")
            if e.db.setup_plan and not s.setup.plan:
                errors.append(f"{where}.db.setup_plan: there is no setup plan")
            if e.db.plan and e.db.plan.new_plan is not None and not s.setup.plan:
                errors.append(f"{where}.db.plan.new_plan: there is no setup plan to compare with")
            if e.db.plan and e.db.plan.timezone:
                try:
                    ZoneInfo(e.db.plan.timezone)
                except (ZoneInfoNotFoundError, ValueError):
                    errors.append(f"{where}.db.plan.timezone: unknown time zone")
        if e.db and e.db.plan and e.db.plan.option_names is not None:
            names = {v.name for v in s.setup.venues} | set(s.setup.plan.options if s.setup.plan else [])
            for n in e.db.plan.option_names:
                if n not in names:
                    errors.append(f"{where}.db.plan.option_names: {n!r} is not in setup.venues or the plan's options")
        from app.db.models.plans import TRIGGER_KINDS
        for kind in e.nudges:
            if kind not in TRIGGER_KINDS:
                errors.append(f"{where}.nudges: unknown nudge kind {kind!r}")
        if not (e.tools_called or e.tools_called_one_of or e.tools_not_called or e.tool_args or e.reply_must_not_contain
                or e.reply_must_contain or e.reply_must_contain_one_of
                or e.nudges or e.claims_backed is not None
                or e.agent_silent is not None or e.route or e.db):
            errors.append(f"{where}: checks nothing")
    return errors_days + errors


def validate_file(path: Path) -> tuple[Scenario | None, list[str]]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return None, [f"not valid YAML: {e}"]
    try:
        s = Scenario.model_validate(raw)
    except ValidationError as e:
        return None, [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
    errors = check(s)
    if s.id != path.stem:
        errors.append(f"id {s.id!r} must match the file name {path.stem!r}")
    return s, errors


def validate_all(folder: Path = SCENARIOS) -> dict[str, list[str]]:
    return {p.name: validate_file(p)[1] for p in sorted(folder.glob("*.yaml"))}


def main(argv: list[str]) -> int:
    results = validate_all()
    if not results:
        print(f"no scenarios in {SCENARIOS}")
        return 1
    bad = {name: errs for name, errs in results.items() if errs}
    for name, errs in results.items():
        print(f"{'FAIL' if errs else ' ok '}  {name}")
        for e in errs:
            print(f"        {e}")
    print(f"\n{len(results) - len(bad)} of {len(results)} scenarios valid")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
