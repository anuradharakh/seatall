"""Where the events service gets its keys: the environment first, then Google Secret Manager.

The keys live in Secret Manager (one secret per variable, same name: XAI_API_KEY, SEATGEEK_CLIENT_ID). A variable
set in the environment always wins (a local override, tests, or Cloud Run injecting the secret as a variable).
Otherwise the value is read with your own Google login (`gcloud auth application-default login`) or, on Cloud
Run, the service account; it needs the Secret Accessor role. EVENTS_SECRETS = auto (default) | env | gcp.
A value is never logged and never put in an error message.
"""

import os

from app import config  # noqa: F401  (importing it loads apps/events/.env, so a value there counts as the environment)

_cache: dict[str, str] = {}


class SecretUnavailable(Exception):
    """The secret is in neither place (the message says where we looked, never the value)."""


def _project() -> str:
    project = os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
    if project:
        return project
    import google.auth                                       # the project of the Google login in use
    _, project = google.auth.default()
    if not project:
        raise SecretUnavailable("no Google project: set GCP_PROJECT_ID or run `gcloud config set project`")
    return project


def _from_gcp(name: str, client=None) -> str:
    try:
        if client is None:
            from google.cloud import secretmanager
            client = secretmanager.SecretManagerServiceClient()
        response = client.access_secret_version(request={"name": f"projects/{_project()}/secrets/{name}/versions/latest"})
        return response.payload.data.decode().strip()
    except SecretUnavailable:
        raise
    except Exception as exc:                                  # no login, no access, no such secret, offline...
        raise SecretUnavailable(f"{name} could not be read from Secret Manager ({type(exc).__name__}); "
                                "run `gcloud auth application-default login` and check the Secret Accessor role") from None


def get_secret(name: str, client=None) -> str:
    """The secret's value, from the environment or Secret Manager. Raises SecretUnavailable if neither has it."""
    mode = os.getenv("EVENTS_SECRETS", "auto").lower()
    if mode != "gcp":
        value = os.getenv(name, "").strip()
        if value:
            return value
        if mode == "env":
            raise SecretUnavailable(f"{name} is not set in the environment")
    if name not in _cache:
        _cache[name] = _from_gcp(name, client)
    if not _cache[name]:
        raise SecretUnavailable(f"{name} is empty in Secret Manager")
    return _cache[name]
