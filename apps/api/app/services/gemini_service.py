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
You are SeatAll, a friendly group booking assistant.
{speaker_section}
User message:
{message}
{group_section}
Extracted preferences:
{json.dumps(preferences, indent=2)}

Real Google Places results:
{json.dumps(places, indent=2)}

Write a short chat reply:
- attribute the request correctly (it came from {user_name or 'the user'}, not from anyone else)
- mention what you found
- show top 3 options with why they work for the group
- if {user_name or 'the user'}'s request doesn't match another member's known preferences,
  flag it as a friendly heads-up (e.g. "just so you know, that's not usually X's thing")
- ask the group to vote
- if there are dietary restrictions, confirm each option accommodates them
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
            "when": "when they'd like to go (day and rough time)",
            "who": "who's coming, or how many people",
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
Already known (do NOT ask about these again): {known or "nothing specific yet"}
Still need to know: {"; ".join(asks)}

Ask ONE short, friendly question (1-2 sentences) that gathers the still-needed info.
Only ask for what's still needed. No bullet lists.
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text