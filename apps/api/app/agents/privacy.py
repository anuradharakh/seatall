"""What a tool result may tell the model about people (design rule 4, docs/AGENT_DESIGN.md "The six design rules").

Every tool's result passes through `for_model` (tools.py wraps every tool where they are registered), so a new tool is
covered too. Genuinely private profile data never reaches the model: one person's home area, travel limit, way of
getting around or usual times, and someone else's guessed preferences. Prompt rules ("never say whose need it is") are
then only a backstop, not the protection. What everyone already sees in the app (who is in the plan, who hasn't
answered, who to ask) stays.

Found in the audit: `travel` listed each named person's home area and travel limit; `confirm_inferred` said who had
which guessed preference; usual times were repeated ("Minhae usually prefers weekday evenings").
"""

PRIVATE_KEYS = {"home_area", "max_travel_minutes", "transport", "preferred_times", "travel"}


def for_model(result, speaker_id: str | None = None):
    """The result with private profile data removed, anywhere in it. Never raises; non-dict results pass through."""
    if not isinstance(result, dict):
        return result
    out = _strip(result)
    budget = out.get("budget")
    if isinstance(budget, dict) and (out.get("member_count") or 0) < 3 and ("min" in budget or "max" in budget):
        # with two people, "budgets range from $ to $$$" tells each the other's budget
        out["budget"] = {k: v for k, v in budget.items() if k not in ("min", "max")}
        out["conflicts"] = [{**c, "description": "Budgets differ."} if isinstance(c, dict) and c.get("type") == "budget"
                            else c for c in out.get("conflicts") or []]
    gaps = out.get("data_gaps")
    if isinstance(gaps, dict) and gaps.get("confirm_inferred"):
        # a guessed preference is confirmed with the person it is about, so only the speaker's own are shown
        mine = [c for c in gaps["confirm_inferred"] if isinstance(c, dict) and c.get("user_id") == speaker_id]
        out["data_gaps"] = {**gaps, "confirm_inferred": mine}
    return out


def _strip(value):
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value
