"""Load the API's environment from exactly one file: apps/api/.env.

python-dotenv's default search walks up from the *calling* module's folder and
stops at the first .env it finds, so a stray file (e.g. apps/api/app/.env) could
silently win. Loading by absolute path removes that ambiguity. Real environment
variables (Cloud Run, CI) always take precedence over the file.
"""

from pathlib import Path

from dotenv import load_dotenv

API_DIR = Path(__file__).resolve().parents[1]   # apps/api
ENV_FILE = API_DIR / ".env"


def load_env() -> Path | None:
    """Load apps/api/.env if it exists; never overrides variables already set."""
    if ENV_FILE.is_file():
        load_dotenv(ENV_FILE, override=False)
        return ENV_FILE
    return None
