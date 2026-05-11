import os
import json
from google import genai
from google.genai.types import HttpOptions


class GeminiService:
    def __init__(self):
        self.client = genai.Client(
            vertexai=True,
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION", "us-central1"),
            http_options=HttpOptions(api_version="v1"),
        )
        self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    def extract_preferences(self, message: str):
        prompt = f"""
Extract restaurant booking preferences from this message.

Return ONLY valid JSON:
{{
  "city": "Chicago",
  "cuisine": string or null,
  "budget": string or null,
  "date_time": string or null,
  "group_size": number or null,
  "dietary": list of strings,
  "vibe": string or null,
  "search_query": string
}}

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
                "search_query": message,
            }

    def write_reply(self, message: str, preferences: dict, places: list):
        prompt = f"""
You are SeatAll, a friendly group booking assistant.

User message:
{message}

Extracted preferences:
{json.dumps(preferences, indent=2)}

Real Google Places results:
{json.dumps(places, indent=2)}

Write a short chat reply:
- mention what you found
- show top 3 options
- ask the group to vote
"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        return response.text