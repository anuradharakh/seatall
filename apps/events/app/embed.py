"""Embeddings for events: one vector per compiled event, so a mood ("cozy date night") can find events by meaning.

The same model and size as the moonshot mood board (Gemini on Vertex AI, 768 dims, text and images share one space), so a
user's board vector can be compared with these vectors later. We embed our own event text only, never an event photo.
Run after a compile:  python -m app.embed   (fills events with no vector or whose text changed; cheap, a few hundred a call)
Needs `gcloud auth application-default login` and GCP_PROJECT_ID (or a default project).
"""

import hashlib
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import Engine, text

DEFAULT_MODEL = "gemini-embedding-2-preview"
DIMENSIONS = 768
WORKERS = 8

_CATEGORY_WORDS = {"food_drink": "food and drink", "comedy_theatre": "comedy and theatre", "festival_celebration": "festival or celebration",
                   "arts_culture": "arts and culture", "social": "social get-together"}


def model_id() -> str:
    return os.getenv("EVENTS_EMBEDDING_MODEL", DEFAULT_MODEL)


def event_text(row: dict) -> str:
    """What gets embedded: the words that describe the feel of the event (no dates, links or ids)."""
    place = ", ".join(p for p in (row.get("venue_name"), row.get("neighborhood")) if p)
    price = "Free." if row.get("is_free") else (f"{row['price_text']}." if row.get("price_text") else "")
    parts = [f"{row['title']}.", f"{_CATEGORY_WORDS.get(row['category'], row['category'])}.", row.get("summary") or "",
             f"At {place}." if place else "", price]
    return " ".join(p for p in parts if p).strip()


def text_hash(model: str, value: str) -> str:
    return hashlib.sha1(f"{model}|{DIMENSIONS}|{value}".encode()).hexdigest()[:16]


class VertexEmbedder:
    """Gemini embeddings on Vertex AI (ADC login). Vectors come back L2-normalized."""

    def __init__(self, model: str | None = None, client=None):
        self.model = model or model_id()
        self._client = client

    def _gemini(self):
        if self._client is None:
            from google import genai
            from app.secrets import _project
            self._client = genai.Client(vertexai=True, project=_project(), location=os.getenv("GCP_LOCATION", "us-central1"))
        return self._client

    def _one(self, value: str) -> list[float]:
        from google.genai import types
        response = self._gemini().models.embed_content(
            model=self.model, contents=value, config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS))
        return normalize(response.embeddings[0].values)

    def embed(self, texts: list[str]) -> list[list[float]]:
        """One request per text: this model treats a list of texts as the parts of ONE item and returns a single vector."""
        self._gemini()                                   # create the client once, before the threads share it
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            vectors = list(pool.map(self._one, texts))
        if len(vectors) != len(texts):
            raise ValueError(f"asked for {len(texts)} embeddings, got {len(vectors)}")
        return vectors


def normalize(vector) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise ValueError("cannot normalize a zero vector")
    return [x / norm for x in vector]


def literal(vector) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"


def fill(engine: Engine, embedder, limit: int | None = None) -> dict:
    """Embed the events that have no vector yet, or whose text or model changed. Returns {embedded, unchanged}."""
    model = getattr(embedder, "model", model_id())
    with engine.connect() as c:
        rows = [dict(r) for r in c.execute(text(
            "SELECT id, title, category, summary, venue_name, neighborhood, price_text, is_free, embedding_hash "
            "FROM events.seatall_events WHERE status = 'active' ORDER BY start_at")).mappings()]
    todo = []
    for row in rows:
        body = event_text(row)
        digest = text_hash(model, body)
        if row["embedding_hash"] != digest:
            todo.append((row["id"], body, digest))
    if limit:
        todo = todo[:limit]
    if todo:
        vectors = embedder.embed([body for _, body, _ in todo])
        if len(vectors) != len(todo):
            raise ValueError(f"embedder returned {len(vectors)} vectors for {len(todo)} events")
        now = datetime.now(timezone.utc)
        with engine.begin() as c:
            for (event_id, _, digest), vector in zip(todo, vectors):
                c.execute(text(
                    "UPDATE events.seatall_events SET embedding = CAST(:v AS public.vector), embedding_model = :m, embedding_hash = :h, "
                    "embedded_at = :t WHERE id = :id"), {"v": literal(vector), "m": model, "h": digest, "t": now, "id": event_id})
    return {"embedded": len(todo), "unchanged": len(rows) - len(todo)}


def main() -> None:
    from app.db import get_engine
    print(fill(get_engine(), VertexEmbedder()))


if __name__ == "__main__":
    main()
