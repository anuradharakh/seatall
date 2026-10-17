"""Settings for the moonshot code. Secrets and project ids come from apps/api/.env, never from code."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]            # apps/moonshot_mood_board
load_dotenv(ROOT.parents[1] / "apps" / "api" / ".env", override=False)

PROJECT_ID = os.getenv("GCP_PROJECT_ID")
LOCATION = os.getenv("GCP_LOCATION", "us-central1")
GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY")

# Fixed for now (decision 2026-10-16). Store the model id with every saved score.
EMBEDDING_MODEL = "gemini-embedding-2-preview"
EMBEDDING_DIM = 768

PHOTOS_PER_VENUE = 3          # venue vector = average of these photos (decision 2026-10-16)
IMAGE_WEIGHT, TEXT_WEIGHT = 0.60, 0.40
TEMPERATURE = 0.08            # sigmoid temperature for the contrastive score (a guess, to tune)

MOOD_IMAGE_DIR = ROOT / "data" / "moodboard_images"
CACHE_DIR = ROOT / "cache"    # git-ignored; only our own text and our own mood images are cached here
EVAL_DIR = ROOT / "eval"
