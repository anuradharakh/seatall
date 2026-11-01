"""Gemini embeddings on Vertex AI. Needs `gcloud auth application-default login`."""
import hashlib
import pickle
from pathlib import Path

import numpy as np

from . import config
from .ontology import VIBE_ONTOLOGY
from .scoring import l2_normalize

_client = None


def _gemini():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(vertexai=True, project=config.PROJECT_ID, location=config.EMBEDDING_LOCATION)
    return _client


def _embed(contents) -> np.ndarray:
    from google.genai import types
    response = _gemini().models.embed_content(
        model=config.EMBEDDING_MODEL,
        contents=contents,
        config=types.EmbedContentConfig(output_dimensionality=config.EMBEDDING_DIM),
    )
    return l2_normalize(response.embeddings[0].values)


def embed_text(text: str) -> np.ndarray:
    return _embed(text)


def embed_image_bytes(data: bytes, mime_type: str = "image/jpeg") -> np.ndarray:
    """Embed an image held in memory. Nothing is written anywhere."""
    from google.genai import types
    return _embed([types.Part.from_bytes(data=data, mime_type=mime_type)])


def _jpeg_bytes(path: Path, max_size: int = 1600) -> bytes:
    from io import BytesIO

    from PIL import Image
    with Image.open(path) as img:
        img = img.convert("RGB")
        img.thumbnail((max_size, max_size))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=90, optimize=True)
    return buf.getvalue()


def _cached(name: str, key: str, build):
    """Cache for our OWN text and OUR OWN mood images only (never Places photos), keyed by model id."""
    config.CACHE_DIR.mkdir(exist_ok=True)
    tag = hashlib.sha1(f"{config.EMBEDDING_MODEL}|{config.EMBEDDING_DIM}|{key}".encode()).hexdigest()[:12]
    path = config.CACHE_DIR / f"{name}_{tag}.pkl"
    if path.exists():
        return pickle.loads(path.read_bytes())
    value = build()
    path.write_bytes(pickle.dumps(value))
    return value


def ontology_anchors() -> dict:
    """Positive and negative description embeddings for every dimension."""
    def build():
        return {s: {d: {k: [embed_text(t) for t in texts[k]] for k in ("positive", "negative")}
                    for d, texts in dims.items()} for s, dims in VIBE_ONTOLOGY.items()}
    return _cached("ontology", repr(VIBE_ONTOLOGY), build)


def mood_image_embedding(filename: str) -> np.ndarray:
    path = config.MOOD_IMAGE_DIR / filename
    return _cached(f"mood_{filename}", filename, lambda: _embed_mood(path))


def _embed_mood(path: Path) -> np.ndarray:
    from google.genai import types
    return _embed([types.Part.from_bytes(data=_jpeg_bytes(path), mime_type="image/jpeg")])
