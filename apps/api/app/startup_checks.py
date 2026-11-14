"""Refuse to start in production with a setting missing or a development switch on.

A forgotten Cloud Run secret used to show up later as one feature failing (event search reading a local address, the calendar
refusing to sign its state). Here the whole list is checked once at start-up, so the new revision fails to start with every
problem named and Cloud Run keeps serving the old one. Only `SEATALL_ENV=prod` checks anything; local runs and tests are unaffected.
Only names are ever reported, never values.
"""

import os
from typing import Mapping

REQUIRED = {
    "EVENTS_READER_DATABASE_URL": "event search would read a local address",
    "SEATALL_OAUTH_STATE_SECRET": "the calendar sign-in cannot sign its state",
    "SEATALL_KMS_KEY": "calendar tokens would be encrypted with the development key",
    "BOOKING_PROVIDER_URL": "booking would call a local address",
    "BOOKING_PROVIDER_KEY": "the booking service refuses callers without its key",
}
MUST_NOT_BE_ON = {
    "SEATALL_ALLOW_USER_ID_PARAM": "anyone could act as anyone by naming a user in the URL",
    "SEATALL_DEMO_TOOLS": "the demo endpoints that cancel bookings would be open",
}


def is_prod(env: Mapping[str, str] = os.environ) -> bool:
    return env.get("SEATALL_ENV", "local").lower() in ("prod", "production")


def prod_problems(env: Mapping[str, str] = os.environ) -> list[str]:
    """What is wrong with the settings (empty = fine, or not production)."""
    if not is_prod(env):
        return []
    problems = [f"{name} is not set ({why})" for name, why in REQUIRED.items() if not env.get(name)]
    problems += [f"{name} must not be on in production ({why})" for name, why in MUST_NOT_BE_ON.items()
                 if env.get(name, "").lower() in ("1", "true", "yes", "on")]
    return problems


def check_prod_settings(env: Mapping[str, str] = os.environ) -> None:
    problems = prod_problems(env)
    if problems:
        raise RuntimeError("Refusing to start in production:\n  - " + "\n  - ".join(problems))
