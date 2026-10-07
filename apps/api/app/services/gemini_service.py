import os
import json

from google import genai
from google.genai.types import HttpOptions


class GeminiService:
    """Free-text generation (replies). Structured intent parsing lives in intent_parser.py."""

    def __init__(self):
        self.client = genai.Client(
            vertexai=True,
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION", "us-central1"),
            http_options=HttpOptions(api_version="v1"),
        )
        self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    def write_reply(self, message: str, preferences: dict, places: list,
                    group_context: str = None, user_name: str = None):
        group_section = ""
        if group_context:
            group_section = f"""
Group context:
{group_context}

Use the group information to personalize your response:
- Mention the group members by name
- Reference dietary restrictions and preferences
- If there are conflicts, suggest compromises
- If you have availability info, suggest specific times
"""

        speaker_section = ""
        if user_name:
            speaker_section = (
                f"\nThe latest message is from {user_name}. Attribute any request they make "
                f"(a cuisine, a vibe, a time) to {user_name} — do NOT credit it to anyone else. "
                f"The other people listed are {user_name}'s companions.\n"
            )

        prompt = f"""
You are SeatAll, a warm, natural group-outing planner. Talk like a friend who just
looked a few places up — not like a template.
{speaker_section}
{user_name or 'The user'}'s latest message:
{message}
{group_section}
What they're after:
{json.dumps(preferences, indent=2)}

Real Google Places results (only ever name places from this list):
{json.dumps(places, indent=2)}

Write a natural chat reply. Genuinely important:
- Vary how you open and how you're structured — do NOT reuse the same skeleton every
  time. Sometimes lead with the standout pick, sometimes with a quick take on what you
  found. Keep it tight: a couple of sentences plus at most 2-3 places worth naming.
- Weave in WHY a place fits in plain language; don't recite every field or every option.
- Attribute the request to {user_name or 'the user'} — never credit it to someone else.
- Only mention dietary needs if they're actually in "what they're after" above; if none
  are listed, don't bring up dietary or vegetarian options at all.
- If it's a bar/drinks/movie/activity, talk about it as that — not as a meal.
- If {user_name or 'the user'}'s pick clashes with a companion's known tastes, mention it
  lightly, once. Close by inviting a reaction, but phrase it differently each time (not
  always "let's vote").
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text

    def write_conversational_reply(self, message: str, history: list = None,
                                   last_places: list = None, user_name: str = None):
        """
        Free-form conversational reply for anything that isn't a fresh venue search:
        follow-ups about a previous recommendation ("why that one?"), comparisons,
        clarifying questions, and general chat. Grounded in the conversation so far
        and the most recent venues surfaced.
        """
        history = history or []
        last_places = last_places or []

        # Keep the last few turns so the model has context without an unbounded prompt.
        hist_lines = []
        for turn in history[-8:]:
            who = "SeatAll" if turn.get("role") == "assistant" else "User"
            text = (turn.get("text") or "").strip()
            if text:
                hist_lines.append(f"{who}: {text}")
        hist_text = "\n".join(hist_lines) if hist_lines else "(this is the start of the conversation)"

        # Compact, grounded venue facts + an explicit allow-list of names so the
        # model references real results instead of inventing plausible-sounding ones.
        allowed_names = []
        venue_lines = []
        for p in last_places[:5]:
            name = p.get("name")
            if not name:
                continue
            allowed_names.append(name)
            facts = []
            if p.get("rating") is not None:
                facts.append(f"rating {p['rating']}")
            if p.get("price_level"):
                facts.append(f"price {p['price_level']}")
            if p.get("address"):
                facts.append(str(p["address"]))
            venue_lines.append(f"- {name} ({', '.join(facts)})" if facts else f"- {name}")

        if venue_lines:
            places_text = "\n".join(venue_lines)
            allowed_clause = (
                "You may ONLY mention these venues, by these exact names: "
                + ", ".join(allowed_names)
                + ". Do not mention or invent any other venue."
            )
        else:
            places_text = "(no venues have been recommended yet)"
            allowed_clause = "No venues have been recommended yet, so do not name any specific venue."

        who_str = f" You're talking with {user_name}." if user_name else ""

        prompt = f"""
You are SeatAll, a warm, friendly group dining and outing planning assistant.{who_str}
Hold a natural back-and-forth conversation. Answer follow-up questions, explain your
previous recommendations, compare options, and chat like a helpful friend.

Conversation so far:
{hist_text}

Most recent venues you recommended (use these to answer follow-ups such as
"why did you pick that?", "tell me more", or "anything cheaper/closer?"):
{places_text}

User's latest message:
{message}

Guidelines:
- Reply conversationally in 1-4 short sentences. No headers or bullet lists.
- If they ask why a venue was chosen, explain using its name, rating, price level, and how it fits.
- If they want something different (cheaper, closer, a new cuisine, a new time/group), say you can
  find options and ask for the one detail you still need.
- {allowed_clause}
- If there are no venues yet and they sound like they want to plan an outing, ask a friendly
  question about what kind of outing, when, and who's coming.
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text

    def write_clarifying_question(self, message: str, booking: dict = None,
                                  missing: list = None, user_name: str = None):
        """Ask one warm, focused question to gather the missing planning essentials."""
        booking = booking or {}
        missing = missing or []

        slot_desc = {
            "what": "what kind of outing they want (dinner, drinks, coffee, a movie, etc.)",
            "when": "which day they'd like to go",
            "time": "what time that day works for them (e.g. lunch, evening, around 8pm)",
            "who": "who's coming, or how many people",
            "who_names": (
                "who's joining them by name, so SeatAll can factor in that person's "
                "preferences and suggest a spot that works for both — and it's fine if "
                "the person isn't on SeatAll"
            ),
        }
        asks = [slot_desc[m] for m in missing if m in slot_desc]

        vp = booking.get("venue_preferences") or {}
        known = {
            "outing": booking.get("booking_type"),
            "cuisine": vp.get("cuisine"),
            "when": booking.get("date_and_time"),
            "party_size": booking.get("party_size"),
            "area": booking.get("location_area"),
        }
        known = {k: v for k, v in known.items() if v}

        who_str = f" The user's name is {user_name}." if user_name else ""

        prompt = f"""
You are SeatAll, a warm, playful group-outing planner.{who_str}
The user wants to plan something but hasn't given enough detail yet.

What they just said: "{message}"
Already known (do NOT ask about these again, and don't restate them back): {known or "nothing specific yet"}
Still need to know: {"; ".join(asks)}

Ask ONE short, friendly question (1-2 sentences) for only what's still needed.
Sound like a real person continuing the conversation: don't re-greet, don't repeat a
phrasing you'd obviously have used a moment ago, and don't recap what they already told
you. Just ask the next thing naturally. No bullet lists.
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text