from __future__ import annotations

from datetime import datetime


class AvailabilityService:
    """Calculate common windows across all accepted participants with submitted slots."""

    @staticmethod
    def common_slots(plan: dict) -> list[dict[str, str]]:
        slot_sets: list[list[tuple[datetime, datetime]]] = []
        for participant in plan["participants"]:
            if participant["response_status"] == "declined":
                continue
            raw_slots = participant.get("availability", [])
            if not raw_slots:
                continue
            slot_sets.append(
                [(datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"])) for item in raw_slots]
            )
        if not slot_sets:
            return []

        current = slot_sets[0]
        for next_slots in slot_sets[1:]:
            intersections: list[tuple[datetime, datetime]] = []
            for left_start, left_end in current:
                for right_start, right_end in next_slots:
                    start = max(left_start, right_start)
                    end = min(left_end, right_end)
                    if start < end:
                        intersections.append((start, end))
            current = AvailabilityService._merge(intersections)
            if not current:
                break
        return [{"start": start.isoformat(), "end": end.isoformat()} for start, end in current]

    @staticmethod
    def _merge(slots: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
        if not slots:
            return []
        ordered = sorted(slots, key=lambda item: item[0])
        merged = [ordered[0]]
        for start, end in ordered[1:]:
            previous_start, previous_end = merged[-1]
            if start <= previous_end:
                merged[-1] = (previous_start, max(previous_end, end))
            else:
                merged.append((start, end))
        return merged
