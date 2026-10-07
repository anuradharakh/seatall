from __future__ import annotations

import pytest

from seatall_mcp.models.schemas import CurrentIdentity


def identity(email: str) -> CurrentIdentity:
    return CurrentIdentity(subject=f"test:{email}", email=email)


def test_non_member_cannot_read_plan(services):
    owner = services["identity"].ensure_user(identity("owner@example.com"))
    outsider = services["identity"].ensure_user(identity("outsider@example.com"))
    group = services["group_service"].create_group(owner, "Private", ["member@example.com"])
    plan = services["plan_service"].create_plan(
        owner,
        title="Private plan",
        group_id=group["group_id"],
        participant_emails=[],
        activity_type="event",
        location="Chicago",
        start_at=None,
        end_at=None,
        budget_per_person=None,
        notes=None,
    )

    with pytest.raises(PermissionError):
        services["plans"].get_for_user(plan["plan_id"], outsider["user_id"])


def test_only_organizer_can_finalize(services):
    owner = services["identity"].ensure_user(identity("owner@example.com"))
    member = services["identity"].ensure_user(identity("member@example.com"))
    group = services["group_service"].create_group(owner, "Private", ["member@example.com"])
    plan = services["plan_service"].create_plan(
        owner,
        title="Plan",
        group_id=group["group_id"],
        participant_emails=[],
        activity_type="event",
        location="Chicago",
        start_at=None,
        end_at=None,
        budget_per_person=None,
        notes=None,
    )
    updated = services["plans"].add_option(
        plan["plan_id"], owner["user_id"], "Concert", "event", {}
    )
    option_id = updated["options"][0]["option_id"]

    with pytest.raises(PermissionError):
        services["plans"].finalize(plan["plan_id"], member["user_id"], option_id)
