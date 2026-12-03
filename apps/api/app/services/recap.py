"""The recap card: after an outing SeatAll shares one funny picture and a two-line caption in the group's chat.

What goes in is only what the whole group already sees on the plan: the place (when one was booked or chosen), the kind of
outing, the weekday, how many people and the occasion. Never a name, a diet, a budget, a calendar or anyone's preference:
`facts()` is the only door, so nothing private can reach the caption writer or the picture model. The caption is checked once
more on the way out (`is_safe`): a line that names a person or touches food needs, money, alcohol or health is replaced by a
fixed sentence. The picture is always cartoon characters, with no text in it (models misspell text; the app shows the caption).

Steps in this file: facts -> caption (Gemini, a fixed line when it is unavailable or unsafe) -> picture prompt. The picture
call, the table and the endpoints come in later steps (`docs/DATA_MODEL.md`: plan_recaps).
"""

import logging
import re
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.db.models import Booking, Plan, PlanParticipant, User
from app.persistence import plans as plan_store

log = logging.getLogger(__name__)

MAX_CAPTION = 180
MAX_DRAWN = 8                       # more than this and the model draws a crowd, not friends

# Words a caption must never contain: food needs, money, alcohol, health and anything that mocks a person.
_BANNED = ("vegetarian", "vegan", "allerg", "gluten", "halal", "kosher", "diet", "nut-free", "lactose", "budget", "broke", "cheap",
           "poor", "rich", "drunk", "hungover", "wasted", "tipsy", "sick", "fat", "ugly", "stupid", "late again", "ghosted")


def facts(session, plan: Plan) -> dict:
    """What the recap may know. Group-visible facts only, no names."""
    booking = session.scalar(select(Booking).where(Booking.plan_id == plan.id, Booking.status == "confirmed")
                             .order_by(Booking.created_at.desc()).limit(1))
    place = plan_store.plan_place(session, plan, booking)
    option = place["option"] if place["status"] in ("booked", "chosen") else None   # a vote leader was never settled
    start = booking.start_at if booking else plan.start_at
    weekday = start.astimezone(ZoneInfo(plan.timezone or "America/Chicago")).strftime("%A") if start else None
    people = session.scalar(select(func.count()).select_from(PlanParticipant)
                            .where(PlanParticipant.plan_id == plan.id, PlanParticipant.response_status != "declined")) or 0
    party = (booking.party_size if booking else None) or plan.party_size or people or None
    return {"place": option.name if option is not None else None,
            "is_event": bool(option is not None and (option.snapshot or {}).get("kind") == "event"),
            "outing": (plan.subcategory or plan.category or "night out").replace("_", " "),
            "weekday": weekday, "party": int(party) if party else None, "occasion": plan.occasion}


def names_in(session, plan: Plan) -> set[str]:
    """Everyone's name in the plan: used only to REJECT a caption that names a person, never given to a model."""
    out = set()
    for full in session.scalars(select(User.display_name).join(PlanParticipant, PlanParticipant.user_id == User.id)
                                .where(PlanParticipant.plan_id == plan.id)):
        for part in (full or "").split():
            if len(part) >= 3:
                out.add(part.lower())
    return out


def is_safe(caption: str, names: set[str] = frozenset()) -> bool:
    """True when the caption is short enough and names no one and touches nothing private."""
    text = (caption or "").strip()
    if not text or len(text) > MAX_CAPTION:
        return False
    low = text.lower()
    if any(w in low for w in _BANNED):
        return False
    words = set(re.findall(r"[a-z']+", low))
    return not (words & {n.lower() for n in names})


def fallback_caption(f: dict) -> str:
    """A fixed, always-safe line from the facts."""
    who = f"{f['party']} friends" if f.get("party") and f["party"] > 1 else "The group"
    where = f" at {f['place']}" if f.get("place") else ""
    when = f" on a {f['weekday']}" if f.get("weekday") else ""
    return f"{who}{where}{when}. One night worth remembering."[:MAX_CAPTION]


def _prompt(f: dict) -> str:
    bits = [f"outing: {f['outing']}"]
    if f.get("place"):
        bits.append(f"place: {f['place']}" + (" (an event)" if f.get("is_event") else ""))
    if f.get("weekday"):
        bits.append(f"day: {f['weekday']}")
    if f.get("party"):
        bits.append(f"people: {f['party']}")
    if f.get("occasion"):
        bits.append(f"occasion: {f['occasion']}")
    return ("Write a funny caption of at most two short sentences (under 150 characters in all) for a group's recap card after an outing. "
            "Facts: " + "; ".join(bits) + ". Be warm and playful, a gentle in-joke about the night itself. Rules: never name a person; never "
            "mention food needs, diets, money, alcohol, health or anyone's habits; no hashtags, no emoji. Reply with the caption only.")


def write_caption(f: dict, names: set[str] = frozenset(), llm=None) -> str:
    """Gemini's caption, or the fixed line when the model is unavailable, empty or the caption is not safe."""
    try:
        if llm is None:
            from app.agents.model import build_llm
            llm = build_llm(0.8)
        from app.agents.model import text_of
        text = text_of(llm.invoke(_prompt(f))).strip().strip('"').strip()
    except Exception:
        log.exception("recap caption failed; using the fixed line")
        return fallback_caption(f)
    if not is_safe(text, names):
        log.info("recap caption was not safe; using the fixed line")
        return fallback_caption(f)
    return text


STYLE = ("a warm flat cartoon illustration with soft shapes, terracotta, cream and deep brown colours; stylised characters with simple "
         "round faces, clearly drawings and not photographs")


def image_prompt(f: dict) -> str:
    """The picture request: cartoon characters only, the right number of them, and no text anywhere in the picture."""
    n = min(f.get("party") or 4, MAX_DRAWN)
    scene = f"{f['outing']}" + (f" at {f['place']}" if f.get("place") and not f.get("is_event") else "")
    occasion = f" The occasion: {f['occasion']}." if f.get("occasion") else ""
    return (f"Draw {STYLE}. Scene: exactly {n} cartoon friends enjoying {scene}, laughing together, a cosy and a little silly mood."
            f"{occasion} Cartoon characters only: not realistic people, no real faces, no celebrities. "
            f"IMPORTANT: do not draw any text, letters, numbers, signs or logos anywhere in the picture. Wide 16:9 composition.")
