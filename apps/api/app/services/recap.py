"""The recap card: after an outing SeatAll shares one funny picture and a two-line caption in the group's chat.

What goes in is only what the whole group already sees on the plan: the place (when one was booked or chosen), the kind of
outing, the weekday, how many people and the occasion. Never a name, a diet, a budget, a calendar or anyone's preference:
`facts()` is the only door, so nothing private can reach the caption writer or the picture model. The caption is checked once
more on the way out (`is_safe`): a line that names a person or touches food needs, money, alcohol or health is replaced by a
fixed sentence. The picture is always cartoon characters, with no text in it (models misspell text; the app shows the caption).

Steps in this file: facts -> caption (Gemini, a fixed line when it is unavailable or unsafe) -> picture prompt -> the picture
(a Vertex AI image model) -> one row in plan_recaps (the picture is kept as bytes in Postgres) -> a card in the group's chat.

Rules: only someone in the plan; for a plan that is booked and still to come it is a "preview" (SeatAll looking forward to the night),
once the day has passed and the plan was not cancelled it is a "recap". Nothing runs by itself, a person asks for it. One card per plan:
a second request returns it, so the picture is made and paid for once; only a preview is replaced by the recap after the outing.
Nothing is booked or changed.
Models: SEATALL_RECAP_IMAGE_MODEL (default gemini-3.1-flash-lite-image, served on `global`: SEATALL_RECAP_IMAGE_LOCATION).
"""

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.db.models import Booking, Conversation, Plan, PlanParticipant, PlanRecap, PlanRecapCandidate, PlanRecapVideo, User
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.persistence.messages import _uuid, save_message
from app.persistence.plan_chat import PlanActionError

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


def fallback_caption(f: dict, kind: str = "recap") -> str:
    """A fixed, always-safe line from the facts."""
    who = f"{f['party']} friends" if f.get("party") and f["party"] > 1 else "The group"
    where = f" at {f['place']}" if f.get("place") else ""
    when = f" on a {f['weekday']}" if f.get("weekday") else ""
    end = "It is going to be a good one." if kind == "preview" else "One night worth remembering."
    return f"{who}{where}{when}. {end}"[:MAX_CAPTION]


def _prompt(f: dict, kind: str = "recap") -> str:
    bits = [f"outing: {f['outing']}"]
    if f.get("place"):
        bits.append(f"place: {f['place']}" + (" (an event)" if f.get("is_event") else ""))
    if f.get("weekday"):
        bits.append(f"day: {f['weekday']}")
    if f.get("party"):
        bits.append(f"people: {f['party']}")
    if f.get("occasion"):
        bits.append(f"occasion: {f['occasion']}")
    when = ("for a group's preview card, before an outing that is booked and still to come, in the future tense and looking forward to it"
            if kind == "preview" else "for a group's recap card after an outing")
    return (f"Write a funny caption of at most two short sentences (under 150 characters in all) {when}. "
            "Facts: " + "; ".join(bits) + ". Be warm and playful, a gentle in-joke about the night itself. Rules: never name a person; never "
            "mention food needs, diets, money, alcohol, health or anyone's habits; no hashtags, no emoji. Reply with the caption only.")


def write_caption(f: dict, names: set[str] = frozenset(), llm=None, kind: str = "recap") -> str:
    """Gemini's caption, or the fixed line when the model is unavailable, empty or the caption is not safe."""
    try:
        if llm is None:
            from app.agents.model import build_llm
            llm = build_llm(0.8)
        from app.agents.model import text_of
        text = text_of(llm.invoke(_prompt(f, kind))).strip().strip('"').strip()
    except Exception:
        log.exception("recap caption failed; using the fixed line")
        return fallback_caption(f, kind)
    if not is_safe(text, names):
        log.info("recap caption was not safe; using the fixed line")
        return fallback_caption(f, kind)
    return text


STYLE = ("a warm flat cartoon illustration with soft shapes, terracotta, cream and deep brown colours; stylised characters with simple "
         "round faces, clearly drawings and not photographs")


# How the friends are drawn. We store no gender and never guess one (not from names either), so the picture must not decide it for anyone.
#   neutral  : simple stylised characters with no strong gender cues, varied in hair, clothes and skin tones (the default)
#   original : only "cartoon friends"; the model picks how each looks, which in practice means it assumes men and women
CHARACTERS = ("neutral", "original")
_NEUTRAL = ("The friends are a varied, mixed group of simple stylised characters: different hair, clothes and skin tones, drawn in a "
            "gender-neutral way with no strong gender cues. Do not assume or show anyone's gender; no moustaches, beards or makeup. ")


def characters_setting() -> str:
    """SEATALL_RECAP_CHARACTERS: neutral (default) or original."""
    value = (os.getenv("SEATALL_RECAP_CHARACTERS") or "neutral").strip().lower()
    return value if value in CHARACTERS else "neutral"


def image_prompt(f: dict, kind: str = "recap", characters: str | None = None) -> str:
    """The picture request: cartoon characters only, the right number of them, and no text anywhere in the picture."""
    n = min(f.get("party") or 4, MAX_DRAWN)
    scene = f"{f['outing']}" + (f" at {f['place']}" if f.get("place") and not f.get("is_event") else "")
    occasion = f" The occasion: {f['occasion']}." if f.get("occasion") else ""
    doing = "looking forward to" if kind == "preview" else "enjoying"
    look = _NEUTRAL if (characters or characters_setting()) == "neutral" else ""
    return (f"Draw {STYLE}. Scene: exactly {n} cartoon friends {doing} {scene}, laughing together, a cosy and a little silly mood."
            f"{occasion} {look}Cartoon characters only: not realistic people, no real faces, no celebrities. "
            f"IMPORTANT: do not draw any text, letters, numbers, signs or logos anywhere in the picture. Wide 16:9 composition.")


IMAGE_MODEL = os.getenv("SEATALL_RECAP_IMAGE_MODEL", "gemini-3.1-flash-lite-image")
IMAGE_LOCATION = os.getenv("SEATALL_RECAP_IMAGE_LOCATION", "global")
IMAGE_TIMEOUT_MS = 90_000


class RecapUnavailable(Exception):
    """The picture could not be made right now (the model is down, slow or refused). Nothing was saved or posted."""


def generate_image(prompt: str) -> tuple[bytes, str, str]:
    """One picture from the image model: (bytes, mime type, model name)."""
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(vertexai=True, project=os.environ["GCP_PROJECT_ID"], location=IMAGE_LOCATION,
                              http_options=types.HttpOptions(timeout=IMAGE_TIMEOUT_MS))
        r = client.models.generate_content(model=IMAGE_MODEL, contents=prompt,
                                           config=types.GenerateContentConfig(response_modalities=["IMAGE"]))
        for cand in r.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                data = getattr(getattr(part, "inline_data", None), "data", None)
                if data:
                    return data, part.inline_data.mime_type or "image/png", IMAGE_MODEL
    except Exception as exc:
        raise RecapUnavailable(str(exc)[:200]) from exc
    raise RecapUnavailable("the model returned no picture")


def kind_for(plan: Plan) -> str | None:
    """"recap" once the day has passed, "preview" while a booked plan is still to come, else None (not cancelled plans only)."""
    if plan.status == "cancelled":
        return None
    if plan_store.is_past(plan):
        return "recap"
    return "preview" if plan.status == "booked" else None


def _plan_for(session, plan_id: str, user_id: str) -> Plan:
    """The plan, when this person is in it."""
    pid = _uuid(plan_id)
    plan = session.get(Plan, pid) if pid else None
    if plan is None:
        raise PlanActionError("not_found", "No such plan.")
    if session.scalar(select(PlanParticipant.id).where(PlanParticipant.plan_id == plan.id,
                                                       PlanParticipant.user_id == _uuid(user_id))) is None:
        raise PlanActionError("forbidden", "Only people in this plan can see or make its card.")
    return plan


def _summary(r: PlanRecap, created: bool) -> dict:
    return {"id": str(r.id), "plan_id": str(r.plan_id), "kind": r.kind, "caption": r.caption, "created": created,
            "image_url": f"/api/plans/{r.plan_id}/recap/image", "created_at": r.created_at.isoformat()}


def _chat_for(session, plan: Plan):
    """Where the card goes: the group's chat, or the plan's own chat when it has no group."""
    if plan.group_id is not None:
        return session.scalar(select(Conversation.id).where(Conversation.kind == "group", Conversation.group_id == plan.group_id))
    return session.scalar(select(Conversation.id).where(Conversation.kind == "plan", Conversation.plan_id == plan.id))


def get_recap(plan_id: str, user_id: str) -> dict:
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        r = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == plan.id))
        if r is None:
            raise PlanActionError("not_found", "This plan has no card yet.")
        return _summary(r, False)


def recap_image(plan_id: str, user_id: str) -> tuple[bytes, str]:
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        r = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == plan.id))
        if r is None:
            raise PlanActionError("not_found", "This plan has no card yet.")
        return bytes(r.image), r.image_mime


def make_recap(plan_id: str, user_id: str, *, image_fn=None, llm=None) -> dict:
    """The card for a plan: the saved one if there is one, else a new caption and picture, saved and posted in the chat. A booked plan
    still to come gets a preview; after the day it gets a recap, which replaces a preview (one card per plan)."""
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        kind = kind_for(plan)
        if kind is None:
            raise PlanActionError("invalid", "A card is for a booked plan, or one whose day has passed and that was not cancelled.")
        existing = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == plan.id))
        if existing is not None and not (existing.kind == "preview" and kind == "recap"):
            return _summary(existing, False)
        f, names, pid, chat = facts(s, plan), names_in(s, plan), plan.id, _chat_for(s, plan)
    caption = write_caption(f, names, llm, kind)                 # model calls run outside the database session: they take seconds
    data, mime, model = (image_fn or generate_image)(image_prompt(f, kind))
    try:
        with session_scope() as s:
            r = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == pid))
            if r is None:
                r = PlanRecap(plan_id=pid, kind=kind, caption=caption, image=data, image_mime=mime, image_model=model,
                              created_by=_uuid(user_id))
                s.add(r)
            elif r.kind == "preview" and kind == "recap":        # the night has happened: the recap replaces the preview
                r.kind, r.caption, r.image, r.image_mime, r.image_model = kind, caption, data, mime, model
                r.created_by, r.created_at = _uuid(user_id), func.now()
                s.execute(delete(PlanRecapVideo).where(PlanRecapVideo.recap_id == r.id))      # the clip animated the old picture
            else:                                                # two people asked at once: the first one wins
                return _summary(r, False)
            s.flush()
            s.refresh(r)
            out = _summary(r, True)
    except IntegrityError:
        with session_scope() as s:
            return _summary(s.scalar(select(PlanRecap).where(PlanRecap.plan_id == pid)), False)
    if chat is not None:
        save_message(str(chat), user_id, caption, sender_type="agent", plan_id=str(pid),
                     card={"recap_id": out["id"], "plan_id": str(pid), "kind": kind, "caption": caption}, card_type="recap")
    return out


# ---------------------------------------------------------------- compare the ways of drawing the friends, then pick one
COMPARE_FRESH_MINUTES = 30
LABELS = {"neutral": "Neutral", "original": "Original"}


def _candidates_out(plan_id, rows: list[PlanRecapCandidate], has_card: bool) -> dict:
    by = {r.characters: r for r in rows}
    return {"plan_id": str(plan_id), "has_card": has_card, "default": characters_setting(),
            "candidates": [{"characters": c, "label": LABELS[c], "kind": by[c].kind, "caption": by[c].caption,
                            "image_url": f"/api/plans/{plan_id}/recap/candidates/{c}/image"} for c in CHARACTERS if c in by]}


def _fresh(session, plan_id) -> list[PlanRecapCandidate]:
    since = datetime.now(timezone.utc) - timedelta(minutes=COMPARE_FRESH_MINUTES)
    return list(session.scalars(select(PlanRecapCandidate).where(PlanRecapCandidate.plan_id == plan_id,
                                                                 PlanRecapCandidate.created_at >= since)))


def get_candidates(plan_id: str, user_id: str) -> dict:
    """The pictures waiting to be picked (none when nothing was drawn, or the drawing is older than COMPARE_FRESH_MINUTES)."""
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        has_card = s.scalar(select(PlanRecap.id).where(PlanRecap.plan_id == plan.id)) is not None
        return _candidates_out(plan.id, _fresh(s, plan.id), has_card)


def candidate_image(plan_id: str, user_id: str, characters: str) -> tuple[bytes, str]:
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        r = next((c for c in _fresh(s, plan.id) if c.characters == characters), None)
        if r is None:
            raise PlanActionError("not_found", "No such picture to pick.")
        return bytes(r.image), r.image_mime


def draw_candidates(plan_id: str, user_id: str, *, image_fn=None, llm=None) -> dict:
    """Draw the card both ways at once (one caption, one picture per way) and keep them to pick from. Asking again within
    COMPARE_FRESH_MINUTES returns the pictures already drawn, so tapping twice pays once. If either picture fails, nothing is kept."""
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        kind = kind_for(plan)
        if kind is None:
            raise PlanActionError("invalid", "A card is for a booked plan, or one whose day has passed and that was not cancelled.")
        has_card = s.scalar(select(PlanRecap.id).where(PlanRecap.plan_id == plan.id)) is not None
        fresh = _fresh(s, plan.id)
        if len(fresh) == len(CHARACTERS):
            return _candidates_out(plan.id, fresh, has_card)
        f, names, pid = facts(s, plan), names_in(s, plan), plan.id
    caption = write_caption(f, names, llm, kind)
    fn = image_fn or generate_image
    with ThreadPoolExecutor(max_workers=len(CHARACTERS)) as pool:
        futures = {c: pool.submit(fn, image_prompt(f, kind, c)) for c in CHARACTERS}
        drawn = {c: fut.result() for c, fut in futures.items()}      # a failure raises here: nothing has been saved yet
    with session_scope() as s:
        s.execute(delete(PlanRecapCandidate).where(PlanRecapCandidate.plan_id == pid))
        rows = [PlanRecapCandidate(plan_id=pid, characters=c, kind=kind, caption=caption, image=d[0], image_mime=d[1], image_model=d[2],
                                   created_by=_uuid(user_id)) for c, d in drawn.items()]
        s.add_all(rows)
        s.flush()
        return _candidates_out(pid, rows, has_card)


def pick_candidate(plan_id: str, user_id: str, characters: str) -> dict:
    """Keep one of the drawn pictures as the plan's card: it replaces the current card (and its clip), is posted in the chat like any
    card, and the pictures that were not picked are deleted."""
    with session_scope() as s:
        plan = _plan_for(s, plan_id, user_id)
        kind = kind_for(plan)
        if kind is None:
            raise PlanActionError("invalid", "A card is for a booked plan, or one whose day has passed and that was not cancelled.")
        chosen = next((c for c in _fresh(s, plan.id) if c.characters == characters), None)
        if chosen is None:
            raise PlanActionError("not_found", "Draw the two pictures first, then pick one.")
        pid, chat = plan.id, _chat_for(s, plan)
        caption, data, mime, model = chosen.caption, bytes(chosen.image), chosen.image_mime, chosen.image_model
        r = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == pid))
        if r is None:
            r = PlanRecap(plan_id=pid, kind=kind, caption=caption, image=data, image_mime=mime, image_model=model, created_by=_uuid(user_id))
            s.add(r)
        else:
            r.kind, r.caption, r.image, r.image_mime, r.image_model = kind, caption, data, mime, model
            r.created_by, r.created_at = _uuid(user_id), func.now()
            s.execute(delete(PlanRecapVideo).where(PlanRecapVideo.recap_id == r.id))          # the clip animated the old picture
        s.execute(delete(PlanRecapCandidate).where(PlanRecapCandidate.plan_id == pid))
        s.flush()
        s.refresh(r)
        out = _summary(r, True)
    if chat is not None:
        save_message(str(chat), user_id, caption, sender_type="agent", plan_id=str(pid),
                     card={"recap_id": out["id"], "plan_id": str(pid), "kind": kind, "caption": caption}, card_type="recap")
    return out
