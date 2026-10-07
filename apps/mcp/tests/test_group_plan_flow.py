from __future__ import annotations

from datetime import datetime

from seatall_mcp.models.schemas import AvailabilitySlotInput, CurrentIdentity


def identity(email: str) -> CurrentIdentity:
    return CurrentIdentity(subject=f"test:{email}", email=email, display_name=email.split("@")[0])


def test_authenticated_email_drives_group_and_plan_access(services):
    anu = services["identity"].ensure_user(identity("anu@example.com"))
    beste = services["identity"].ensure_user(identity("beste@example.com"))

    group = services["group_service"].create_group(
        anu, "Weekend Friends", ["beste@example.com", "minhae@example.com"]
    )
    assert group["member_count"] == 3

    plan = services["plan_service"].create_plan(
        anu,
        title="Saturday dinner",
        group_id=group["group_id"],
        participant_emails=[],
        activity_type="restaurant",
        location="Chicago, IL",
        start_at=None,
        end_at=None,
        budget_per_person=50,
        notes=None,
    )
    assert plan["organizer_user_id"] == anu["user_id"]
    assert plan["participant_count"] == 3

    visible_to_beste = services["plans"].get_for_user(plan["plan_id"], beste["user_id"])
    assert visible_to_beste["plan_id"] == plan["plan_id"]


def test_availability_voting_and_finalization(services):
    anu = services["identity"].ensure_user(identity("anu@example.com"))
    beste = services["identity"].ensure_user(identity("beste@example.com"))
    group = services["group_service"].create_group(anu, "Friends", ["beste@example.com"])
    plan = services["plan_service"].create_plan(
        anu,
        title="Dinner",
        group_id=group["group_id"],
        participant_emails=[],
        activity_type="restaurant",
        location="Chicago",
        start_at=None,
        end_at=None,
        budget_per_person=60,
        notes=None,
    )

    result_anu = services["plan_service"].submit_availability(
        anu,
        plan["plan_id"],
        "accepted",
        [
            AvailabilitySlotInput(
                start=datetime.fromisoformat("2026-08-08T17:00:00-05:00"),
                end=datetime.fromisoformat("2026-08-08T22:00:00-05:00"),
            )
        ],
    )
    assert result_anu["common_slots"]

    result_beste = services["plan_service"].submit_availability(
        beste,
        plan["plan_id"],
        "accepted",
        [
            AvailabilitySlotInput(
                start=datetime.fromisoformat("2026-08-08T18:00:00-05:00"),
                end=datetime.fromisoformat("2026-08-08T21:00:00-05:00"),
            )
        ],
    )
    assert result_beste["common_slots"] == [
        {
            "start": "2026-08-08T18:00:00-05:00",
            "end": "2026-08-08T21:00:00-05:00",
        }
    ]

    updated = services["plans"].add_option(
        plan["plan_id"], anu["user_id"], "Aba", "restaurant", {"price": 45}
    )
    option_id = updated["options"][0]["option_id"]
    services["plans"].record_vote(
        plan["plan_id"], option_id, anu["user_id"], "preferred", None
    )
    results = services["plans"].record_vote(
        plan["plan_id"], option_id, beste["user_id"], "acceptable", "Works for me"
    )
    assert results["winner"]["score"] == 3

    finalized = services["plans"].finalize(plan["plan_id"], anu["user_id"], option_id)
    assert finalized["status"] == "finalized"
    assert finalized["selected_option_id"] == option_id
