# app/services/intent_parser.py
# Parses the user's conversation into a structured BookingRequest.
# Accepts user profile (or group) defaults so unspecified fields fall back to known
# preferences. Anything the user explicitly says overrides the default.
#
# Also derives the concrete search inputs the recommendation pipeline consumes
# (search query, preferences dict) from a parsed BookingRequest.

import os
import re
from typing import Optional

from langchain.chat_models import init_chat_model
from langchain_core.prompts import PromptTemplate

# Reuse the canonical schema instead of redefining the models here.
from app.schemas.chat import BookingRequest
from app.services import clock


# ── Prompt template ───────────────────────────────────────────────────────────

PROMPT_TEMPLATE_STR = """
You are extracting booking intent from a user's conversation with a social planning assistant.

Today is {today}.

User profile defaults (use these ONLY if the user did not specify something else in the conversation):
{profile_defaults}

Conversation:
{conversation}

Extract the following from the conversation. If the user explicitly stated something, use that.
If they did not mention it, use the profile default if available. If neither exists, leave it null.

Fields to extract:
- party_size: number of people (count names if listed; infer 2 for "me and my partner/wife/husband")
- date_and_time: the DAY they want to book, resolved to YYYY-MM-DD (resolve relative dates like "this Sunday" using today's date). Do NOT put a time here.
- time_of_day: the TIME they want to go, separate from the day — a clock time ("19:00"), a part of day ("evening", "lunch"), or a window ("7-9pm"). Leave null if they only named a day with no time.
- booking_type: restaurant, cinema, event, nightlife, home_event, cafe, experience, wellness, active
- venue_preferences:
    - cuisine: type of food. ONLY set this if the user names a cuisine or a specific food.
      For "drinks", "a bar", "coffee", leave cuisine null (the venue type goes in booking_type).
      "vegetarian", "vegan", "halal", "gluten-free", etc. are DIETARY needs, not cuisines —
      never put them in cuisine (they belong in special_requests).
    - atmosphere: vibe (cozy, upscale, lively, intimate, outdoor, family_friendly, etc.)
    - budget_min: minimum budget per person in USD (if only one value given, set both min and max to that value)
    - budget_max: maximum budget per person in USD
- location_area: neighborhood or area (e.g. "Loop", "River North", "Wicker Park")
- friend_names: list of names mentioned
- guest_preferences: for any named person the user states preferences ABOUT (not the
  user themselves), capture {{name, cuisines, dietary, avoid, budget_per_person}}.
  e.g. "Jordan is vegan and hates cilantro" -> {{name: "Jordan", dietary: ["vegan"], avoid: ["cilantro"]}}.
  Only include people whose preferences were actually stated.
- time_flexibility: "exact", "flexible", or the window like "between 7 and 9pm"
- special_requests: dietary needs, allergies, wheelchair, dog, children
- occasion: birthday, anniversary, date_night, work_meetup, celebration, casual, game_night, etc.

Important rules:
- If the user overrides a profile default (e.g. profile says italian but user says mexican), use what the user said.
- Do NOT guess required fields. If party_size or date_and_time are truly unknown, leave them null.
- Extract details from the ENTIRE conversation. If the latest message is just a question,
  a thank-you, or small talk, STILL return every plan detail mentioned earlier in the
  conversation — only leave a field null if it was never stated anywhere.
"""


# Venue type -> the noun that goes into a Google Maps search.
VENUE_NOUNS = {
    "restaurant": "restaurants",
    "nightlife": "bars and lounges",
    "cinema": "movie theaters",
    "event": "events",
    "home_event": "party venues",
    "cafe": "coffee shops",
    "experience": "experiences",
    "wellness": "spas and wellness studios",
    "active": "activities and things to do",
}

_DIETARY_MAP = [
    ("vegetarian", "vegetarian"),
    ("vegan", "vegan"),
    ("gluten", "gluten-free"),
    ("halal", "halal"),
    ("kosher", "kosher"),
    ("dairy", "dairy-free"),
    ("pescatarian", "pescatarian"),
    ("nut", "nut-free"),
]

# Venue types where food is NOT the point, so a person's dietary needs shouldn't
# silently filter/score the search (e.g. asking for a cocktail bar shouldn't pull
# in "vegetarian friendly"). Anything not listed here is treated as food-relevant.
NON_FOOD_VENUE_TYPES = {"nightlife", "cinema", "wellness", "active"}


def is_food_context(booking_type) -> bool:
    """True when the outing is about eating, so dietary preferences are relevant.

    Only silences the *implicit* (profile/group) dietary fallback — a dietary need
    the user states explicitly still flows through via special_requests.
    """
    return (booking_type or "").lower() not in NON_FOOD_VENUE_TYPES


def scrub_dietary_from_requests(special_requests: Optional[str]) -> Optional[str]:
    """Drop dietary clauses from special_requests, keeping non-food needs (wheelchair,
    dog, kids). Used for non-food outings so a profile diet the parser echoed doesn't
    resurface in the reply."""
    if not special_requests:
        return special_requests
    clauses = [c.strip() for c in re.split(r"[,;]", special_requests) if c.strip()]
    kept = [c for c in clauses if not any(k in c.lower() for k, _ in _DIETARY_MAP)]
    return ", ".join(kept) if kept else None


# ── Parser ────────────────────────────────────────────────────────────────────

class IntentParser:
    def __init__(self):
        model = init_chat_model(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            model_provider="google_vertexai",
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION", "us-central1"),
            temperature=0,  # deterministic for parsing
        )
        self.structured_llm = model.with_structured_output(BookingRequest)
        self.prompt_template = PromptTemplate.from_template(PROMPT_TEMPLATE_STR)

    def parse(
        self,
        user_id: str,
        conversation: str,
        profile_defaults: dict = None,
        user_tz: str = None,
    ) -> BookingRequest:
        """Parse a conversation into a BookingRequest (conversation fields beat defaults).

        `user_tz` is the IANA zone of the person typing — "this Thursday" has to be
        resolved against THEIR calendar, not the server's. It previously used a naive
        datetime.now(), which silently meant "wherever this process happens to run".
        """
        defaults_str = _format_defaults(profile_defaults or {})
        prompt = self.prompt_template.format(
            today=clock.describe_day(clock.normalize_tz(user_tz, clock.VENUE_TZ)),
            profile_defaults=defaults_str,
            conversation=conversation,
        )

        try:
            result = self.structured_llm.invoke(prompt)
            result.user_id = user_id  # always set correctly
            return result
        except Exception as e:
            print(f"Intent parser error: {e}")
            return BookingRequest(user_id=user_id)


def _format_defaults(defaults: dict) -> str:
    """Format profile/group defaults as readable text for the prompt."""
    if not defaults:
        return "No profile defaults available."

    lines = []
    venue = defaults.get("venue_preferences", {}) or {}
    if defaults.get("location_area"):
        lines.append(f"- Preferred location: {defaults['location_area']}")
    if venue.get("cuisine"):
        lines.append(f"- Preferred cuisine: {venue['cuisine']}")
    if venue.get("atmosphere"):
        lines.append(f"- Preferred atmosphere: {venue['atmosphere']}")
    if venue.get("budget_min") and venue.get("budget_max"):
        lines.append(f"- Usual budget: ${venue['budget_min']}–${venue['budget_max']} per person")
    if defaults.get("special_requests"):
        lines.append(f"- Dietary/accessibility needs: {defaults['special_requests']}")

    return "\n".join(lines) if lines else "No profile defaults available."


# ── Deriving recommendation inputs from a BookingRequest ──────────────────────

def extract_dietary(special_requests: Optional[str]) -> list:
    """Pull a normalized dietary list out of the free-text special_requests."""
    if not special_requests:
        return []
    s = special_requests.lower()
    out = []
    for key, label in _DIETARY_MAP:
        if key in s and label not in out:
            out.append(label)
    return out


def build_search_query(booking: BookingRequest) -> str:
    """Build a Google Maps search phrase: <atmosphere> <cuisine> <diet-friendly> <venue noun>.

    Cuisine is included only when the user actually named one — otherwise the
    search stays broad and scoring ranks across all of the person's cuisines.
    """
    vp = booking.venue_preferences
    parts = []
    if vp and vp.atmosphere:
        parts.append(vp.atmosphere)
    if vp and vp.cuisine:
        parts.append(vp.cuisine)
    # Only fold dietary into the query for food outings — a cocktail bar shouldn't
    # become "vegetarian friendly bars" just because someone's profile is vegetarian.
    if is_food_context(booking.booking_type):
        for d in extract_dietary(booking.special_requests):
            parts.append(f"{d} friendly")
    parts.append(VENUE_NOUNS.get((booking.booking_type or "").lower(), "restaurants"))
    # Dedupe tokens (case-insensitive) so a cuisine that echoes a dietary word doesn't
    # produce "vegetarian vegetarian friendly" and destabilize the search signature.
    seen, deduped = set(), []
    for tok in " ".join(parts).split():
        low = tok.lower()
        if low in seen:
            continue
        seen.add(low)
        deduped.append(tok)
    return " ".join(deduped).strip()


def merge_booking_dicts(base: dict, override: dict) -> dict:
    """Merge a newer parse over an accumulated one (newer non-empty values win)."""
    out = dict(base or {})
    for k, v in (override or {}).items():
        if k == "venue_preferences":
            merged_vp = dict((base or {}).get("venue_preferences") or {})
            for sk, sv in (v or {}).items():
                if sv not in (None, "", []):
                    merged_vp[sk] = sv
            if merged_vp:
                out["venue_preferences"] = merged_vp
        elif v not in (None, "", []):
            out[k] = v
    return out


def missing_slots(booking: BookingRequest, group_resolved: bool = False) -> list:
    """Which of the essential planning slots (what / when / time / who) are still unknown.

    'when' is the day; 'time' is the time of day. A bare day ("Thursday") satisfies
    'when' but still leaves 'time' missing, so we ask for the time before searching.
    """
    vp = booking.venue_preferences
    have_what = bool(booking.booking_type or (vp and vp.cuisine))
    have_when = bool(booking.date_and_time)
    have_time = bool(booking.time_of_day or booking.time_flexibility)
    have_who = bool(booking.party_size or booking.friend_names or group_resolved)

    miss = []
    if not have_what:
        miss.append("what")
    if not have_when:
        miss.append("when")
    elif not have_time:
        # Only ask for the time once we at least know the day, so we gather the
        # day first and the time as a natural follow-up.
        miss.append("time")
    if not have_who:
        miss.append("who")
    return miss


def has_booking_intent(booking: BookingRequest) -> bool:
    """True if the parsed request actually asks to plan/find something."""
    vp = booking.venue_preferences
    return bool(
        booking.booking_type
        or booking.party_size
        or booking.location_area
        or booking.occasion
        or booking.friend_names
        or (vp and (vp.cuisine or vp.atmosphere or vp.budget_min or vp.budget_max))
    )


def booking_to_preferences(booking: BookingRequest) -> dict:
    """Map a BookingRequest into the preferences dict the rest of the graph consumes."""
    vp = booking.venue_preferences
    budget = None
    if vp and (vp.budget_min or vp.budget_max):
        lo = vp.budget_min or vp.budget_max
        hi = vp.budget_max or vp.budget_min
        budget = f"${lo}-${hi}/person"

    # Dietary only carries forward for food outings; the parser sometimes echoes a
    # profile-default diet into special_requests even for a bar, so gate it here too.
    dietary = extract_dietary(booking.special_requests) if is_food_context(booking.booking_type) else []

    return {
        "city": booking.location_area or "Chicago",
        "cuisine": vp.cuisine if vp else None,
        "vibe": vp.atmosphere if vp else None,
        "budget": budget,
        "date_time": booking.date_and_time,
        "time_of_day": booking.time_of_day,
        "group_size": booking.party_size,
        "dietary": dietary,
        "avoid": [],
        "search_query": build_search_query(booking),
        "occasion": booking.occasion,
        "time_flexibility": booking.time_flexibility,
        "friend_names": booking.friend_names or [],
        "special_requests": booking.special_requests,
    }
