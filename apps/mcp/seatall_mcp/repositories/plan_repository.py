from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

from seatall_mcp.db.database import Database
from seatall_mcp.models.schemas import PlanStatus
from seatall_mcp.repositories.user_repository import UserRepository


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class PlanRepository:
    def __init__(self, database: Database, users: UserRepository):
        self.database = database
        self.users = users

    def create(
        self,
        *,
        organizer_user_id: str,
        title: str,
        group_id: str | None,
        participant_emails: list[str],
        activity_type: str,
        location: str,
        start_at: str | None,
        end_at: str | None,
        budget_per_person: float | None,
        notes: str | None,
    ) -> dict:
        plan_id = f"pln_{uuid4().hex[:12]}"
        now = utc_now()
        with self.database.transaction() as connection:
            participants: set[str] = {organizer_user_id}
            if group_id:
                group_rows = connection.execute(
                    "SELECT user_id FROM group_members WHERE group_id = ?", (group_id,)
                ).fetchall()
                if not group_rows:
                    raise ValueError("The selected group does not exist or has no members")
                participants.update(row["user_id"] for row in group_rows)
            for email in participant_emails:
                participants.add(self.users.get_or_create_by_email(email, connection)["user_id"])

            connection.execute(
                "INSERT INTO plans(plan_id, title, organizer_user_id, group_id, activity_type, "
                "location, start_at, end_at, budget_per_person, notes, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    plan_id,
                    title.strip(),
                    organizer_user_id,
                    group_id,
                    activity_type,
                    location.strip(),
                    start_at,
                    end_at,
                    budget_per_person,
                    notes,
                    PlanStatus.COLLECTING.value,
                    now,
                    now,
                ),
            )
            for participant_id in participants:
                status = "accepted" if participant_id == organizer_user_id else "pending"
                connection.execute(
                    "INSERT INTO plan_participants(plan_id, user_id, response_status, added_at) "
                    "VALUES (?, ?, ?, ?)",
                    (plan_id, participant_id, status, now),
                )
        return self.get_for_user(plan_id, organizer_user_id)

    def list_for_user(self, user_id: str) -> list[dict]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT p.* FROM plans p JOIN plan_participants pp ON pp.plan_id = p.plan_id "
                "WHERE pp.user_id = ? ORDER BY p.updated_at DESC",
                (user_id,),
            ).fetchall()
            return [self._hydrate(connection, dict(row), user_id) for row in rows]

    def get_for_user(self, plan_id: str, user_id: str) -> dict:
        with self.database.connect() as connection:
            self._require_membership(connection, plan_id, user_id)
            row = connection.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
            if not row:
                raise ValueError("Plan not found")
            return self._hydrate(connection, dict(row), user_id)

    def replace_availability(
        self,
        plan_id: str,
        user_id: str,
        response_status: str,
        slots: list[tuple[str, str]],
    ) -> dict:
        now = utc_now()
        with self.database.transaction() as connection:
            self._require_membership(connection, plan_id, user_id)
            connection.execute(
                "UPDATE plan_participants SET response_status = ? WHERE plan_id = ? AND user_id = ?",
                (response_status, plan_id, user_id),
            )
            connection.execute(
                "DELETE FROM availability_slots WHERE plan_id = ? AND user_id = ?",
                (plan_id, user_id),
            )
            for start, end in slots:
                connection.execute(
                    "INSERT INTO availability_slots(slot_id, plan_id, user_id, start_at, end_at, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"slt_{uuid4().hex[:12]}", plan_id, user_id, start, end, now),
                )
            connection.execute("UPDATE plans SET updated_at = ? WHERE plan_id = ?", (now, plan_id))
        return self.get_for_user(plan_id, user_id)

    def upsert_preferences(self, plan_id: str, user_id: str, preferences: dict) -> dict:
        now = utc_now()
        with self.database.transaction() as connection:
            self._require_membership(connection, plan_id, user_id)
            connection.execute(
                "INSERT INTO plan_preferences(plan_id, user_id, preferences_json, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(plan_id, user_id) DO UPDATE SET "
                "preferences_json = excluded.preferences_json, updated_at = excluded.updated_at",
                (plan_id, user_id, json.dumps(preferences), now),
            )
            connection.execute("UPDATE plans SET updated_at = ? WHERE plan_id = ?", (now, plan_id))
        return self.get_for_user(plan_id, user_id)

    def add_option(
        self,
        plan_id: str,
        user_id: str,
        title: str,
        option_type: str,
        details: dict,
    ) -> dict:
        now = utc_now()
        option_id = f"opt_{uuid4().hex[:12]}"
        with self.database.transaction() as connection:
            self._require_membership(connection, plan_id, user_id)
            plan = connection.execute("SELECT status FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
            if plan["status"] in {PlanStatus.FINALIZED.value, PlanStatus.CANCELLED.value}:
                raise ValueError("Options cannot be added to a finalized or cancelled plan")
            connection.execute(
                "INSERT INTO plan_options(option_id, plan_id, created_by_user_id, title, option_type, "
                "details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (option_id, plan_id, user_id, title.strip(), option_type, json.dumps(details), now),
            )
            connection.execute(
                "UPDATE plans SET status = ?, updated_at = ? WHERE plan_id = ?",
                (PlanStatus.VOTING.value, now, plan_id),
            )
        return self.get_for_user(plan_id, user_id)

    def record_vote(
        self,
        plan_id: str,
        option_id: str,
        user_id: str,
        vote: str,
        comment: str | None,
    ) -> dict:
        now = utc_now()
        with self.database.transaction() as connection:
            self._require_membership(connection, plan_id, user_id)
            option = connection.execute(
                "SELECT option_id FROM plan_options WHERE plan_id = ? AND option_id = ?",
                (plan_id, option_id),
            ).fetchone()
            if not option:
                raise ValueError("Option does not belong to this plan")
            connection.execute(
                "INSERT INTO votes(plan_id, option_id, user_id, vote, comment, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(plan_id, option_id, user_id) DO UPDATE SET "
                "vote = excluded.vote, comment = excluded.comment, updated_at = excluded.updated_at",
                (plan_id, option_id, user_id, vote, comment, now),
            )
            connection.execute("UPDATE plans SET updated_at = ? WHERE plan_id = ?", (now, plan_id))
        return self.vote_results(plan_id, user_id)

    def vote_results(self, plan_id: str, user_id: str) -> dict:
        with self.database.connect() as connection:
            self._require_membership(connection, plan_id, user_id)
            options = connection.execute(
                "SELECT * FROM plan_options WHERE plan_id = ? ORDER BY created_at", (plan_id,)
            ).fetchall()
            results = []
            weight = {"preferred": 2, "acceptable": 1, "no": -2}
            for option in options:
                votes = connection.execute(
                    "SELECT v.vote, v.comment, u.email, u.display_name FROM votes v "
                    "JOIN users u ON u.user_id = v.user_id "
                    "WHERE v.plan_id = ? AND v.option_id = ?",
                    (plan_id, option["option_id"]),
                ).fetchall()
                vote_list = [dict(row) for row in votes]
                results.append(
                    {
                        "option_id": option["option_id"],
                        "title": option["title"],
                        "option_type": option["option_type"],
                        "score": sum(weight[item["vote"]] for item in vote_list),
                        "vote_count": len(vote_list),
                        "votes": vote_list,
                    }
                )
            results.sort(key=lambda item: (item["score"], item["vote_count"]), reverse=True)
            return {"plan_id": plan_id, "ranked_options": results, "winner": results[0] if results else None}

    def finalize(self, plan_id: str, user_id: str, option_id: str) -> dict:
        now = utc_now()
        with self.database.transaction() as connection:
            plan = self._require_membership(connection, plan_id, user_id)
            if plan["organizer_user_id"] != user_id:
                raise PermissionError("Only the plan organizer can finalize the plan")
            option = connection.execute(
                "SELECT option_id FROM plan_options WHERE plan_id = ? AND option_id = ?",
                (plan_id, option_id),
            ).fetchone()
            if not option:
                raise ValueError("Option does not belong to this plan")
            connection.execute(
                "UPDATE plans SET selected_option_id = ?, status = ?, updated_at = ? WHERE plan_id = ?",
                (option_id, PlanStatus.FINALIZED.value, now, plan_id),
            )
        return self.get_for_user(plan_id, user_id)

    def _require_membership(self, connection, plan_id: str, user_id: str):
        row = connection.execute(
            "SELECT p.* FROM plans p JOIN plan_participants pp ON pp.plan_id = p.plan_id "
            "WHERE p.plan_id = ? AND pp.user_id = ?",
            (plan_id, user_id),
        ).fetchone()
        if not row:
            raise PermissionError("Plan was not found or the current user is not a participant")
        return row

    def _hydrate(self, connection, plan: dict, current_user_id: str) -> dict:
        participants = connection.execute(
            "SELECT u.user_id, u.email, u.display_name, pp.response_status "
            "FROM plan_participants pp JOIN users u ON u.user_id = pp.user_id "
            "WHERE pp.plan_id = ? ORDER BY pp.added_at",
            (plan["plan_id"],),
        ).fetchall()
        slots = connection.execute(
            "SELECT user_id, start_at, end_at FROM availability_slots WHERE plan_id = ? "
            "ORDER BY start_at",
            (plan["plan_id"],),
        ).fetchall()
        preferences = connection.execute(
            "SELECT user_id, preferences_json FROM plan_preferences WHERE plan_id = ?",
            (plan["plan_id"],),
        ).fetchall()
        options = connection.execute(
            "SELECT option_id, title, option_type, details_json, created_by_user_id, created_at "
            "FROM plan_options WHERE plan_id = ? ORDER BY created_at",
            (plan["plan_id"],),
        ).fetchall()

        participant_data = []
        slots_by_user: dict[str, list[dict]] = {}
        for slot in slots:
            slots_by_user.setdefault(slot["user_id"], []).append(
                {"start": slot["start_at"], "end": slot["end_at"]}
            )
        preferences_by_user = {
            row["user_id"]: json.loads(row["preferences_json"]) for row in preferences
        }
        for participant in participants:
            data = dict(participant)
            data["availability"] = slots_by_user.get(participant["user_id"], [])
            data["preferences"] = preferences_by_user.get(participant["user_id"], {})
            participant_data.append(data)

        plan["participants"] = participant_data
        plan["participant_count"] = len(participant_data)
        plan["pending_participant_emails"] = [
            item["email"] for item in participant_data if item["response_status"] == "pending"
        ]
        plan["options"] = [
            {
                **{key: row[key] for key in row.keys() if key != "details_json"},
                "details": json.loads(row["details_json"]),
            }
            for row in options
        ]
        plan["current_user_is_organizer"] = plan["organizer_user_id"] == current_user_id
        return plan
