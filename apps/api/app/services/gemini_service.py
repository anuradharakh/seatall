import os
import json
from datetime import datetime

from google import genai
from google.genai.types import HttpOptions
from langchain.chat_models import init_chat_model
from langchain_core.prompts import PromptTemplate

from app.schemas.chat import BookingRequest


class GeminiService:
    def __init__(self):
        self.client = genai.Client(
            vertexai=True,
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION", "us-central1"),
            http_options=HttpOptions(api_version="v1"),
        )
        self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

        # LangChain model for structured output (intent parsing)
        self.langchain_model = init_chat_model(
            model=self.model,
            model_provider="google_vertexai",
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION", "us-central1"),
            temperature=0,
        )
        self.structured_llm = self.langchain_model.with_structured_output(BookingRequest)

    # ── Raw Gemini calls (existing) ───────────────────────────────────────────

    def extract_preferences(self, message: str, profile_defaults: dict = None):
        defaults_text = ""
        if profile_defaults:
            vp = profile_defaults.get("venue_preferences", {})
            parts = []
            if vp.get("cuisine"):
                parts.append(f"Preferred cuisine: {vp['cuisine']}")
            if vp.get("atmosphere"):
                parts.append(f"Preferred vibe: {vp['atmosphere']}")
            if vp.get("budget_min"):
                parts.append(f"Budget: ${vp['budget_min']}-${vp['budget_max']}/person")
            if profile_defaults.get("special_requests"):
                parts.append(f"Dietary/needs: {profile_defaults['special_requests']}")
            if parts:
                defaults_text = "\n\nUser profile defaults (use if not specified in message):\n" + "\n".join(parts)

        prompt = f"""
Extract restaurant booking preferences from this message.
{defaults_text}

Return ONLY valid JSON:
{{
  "city": "Chicago",
  "cuisine": string or null,
  "budget": string or null,
  "date_time": string or null,
  "group_size": number or null,
  "dietary": list of strings,
  "vibe": string or null,
  "avoid": list of strings,
  "search_query": string
}}

If the user specified something explicitly, use that over the profile defaults.

Message:
{message}
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        text = response.text.strip().replace("```json", "").replace("```", "").strip()

        try:
            return json.loads(text)
        except Exception:
            return {
                "city": "Chicago",
                "cuisine": None,
                "budget": None,
                "date_time": None,
                "group_size": None,
                "dietary": [],
                "vibe": None,
                "avoid": [],
                "search_query": message,
            }

    def write_reply(self, message: str, preferences: dict, places: list,
                    group_context: str = None):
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

        prompt = f"""
You are SeatAll, a friendly group booking assistant.

User message:
{message}
{group_section}
Extracted preferences:
{json.dumps(preferences, indent=2)}

Real Google Places results:
{json.dumps(places, indent=2)}

Write a short chat reply:
- mention what you found
- show top 3 options with why they work for the group
- ask the group to vote
- if there are dietary restrictions, confirm each option accommodates them
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text

    # ── Structured intent parsing (new) ───────────────────────────────────────

    def parse_intent_structured(self, user_id: str, message: str,
                                 profile_defaults: dict = None) -> BookingRequest:
        """
        Parse a user message into a structured BookingRequest.
        Profile defaults fill in anything the user didn't specify.
        """
        today = datetime.now()
        defaults_str = _format_defaults(profile_defaults or {})

        prompt = f"""
Today's date is {today.strftime("%Y-%m-%d")} ({today.strftime("%A")}).

Given the following message from a user, extract booking intent.

User profile defaults (use ONLY if the user did not specify something):
{defaults_str}

User message:
{message}

Extract:
- party_size: number of people (count names if listed)
- date_and_time: resolve to YYYY-MM-DD if possible
- booking_type: restaurant, cinema, event, nightlife, home_event
- venue_preferences: cuisine, atmosphere, budget_min, budget_max
- location_area: neighborhood or area
- friend_names: names mentioned
- time_flexibility: exact, flexible, or the window
- special_requests: dietary, wheelchair, dog, children
- occasion: birthday, anniversary, date_night, work_meetup, etc.

Rules:
- If user overrides a profile default, use what the user said.
- Do NOT guess. If truly unknown, leave null.
"""

        try:
            result = self.structured_llm.invoke(prompt)
            result.user_id = user_id
            return result
        except Exception as e:
            print(f"Intent parser error: {e}")
            return BookingRequest(user_id=user_id)


def _format_defaults(defaults: dict) -> str:
    if not defaults:
        return "No profile defaults available."

    lines = []
    venue = defaults.get("venue_preferences", {}) or {}
    if defaults.get("location_area"):
        lines.append(f"- Location: {defaults['location_area']}")
    if venue.get("cuisine"):
        lines.append(f"- Cuisine: {venue['cuisine']}")
    if venue.get("atmosphere"):
        lines.append(f"- Atmosphere: {venue['atmosphere']}")
    if venue.get("budget_min") and venue.get("budget_max"):
        lines.append(f"- Budget: ${venue['budget_min']}–${venue['budget_max']}/person")
    if defaults.get("special_requests"):
        lines.append(f"- Dietary/needs: {defaults['special_requests']}")

    return "\n".join(lines) if lines else "No profile defaults available."