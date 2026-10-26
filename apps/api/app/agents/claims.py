"""Claims a reply makes about what was done, checked against the tools that ran (design rule 1, batch 6).

A reply said "I've updated your RSVP to declined" with no set_my_rsvp, and "I'll look for an indoor option" with no
search. A prompt line already forbade both, and the model still did it now and then. So the runner checks every reply
(runner.run_agent_stream): when a claim has no tool behind it, the agent gets one more turn to do it or to say it
wasn't done. The scenario runner uses the same list, so what is tested is what runs.
"""

import re

# (what is claimed, the words that claim it, the tools that would back it)
CLAIMS = [
    ("an RSVP", re.compile(r"\b(noted|marked|updated|recorded|set|saved)\b[^.]{0,60}\b(rsvp|declin\w*|can'?t make it|"
                           r"won'?t be able|not coming|as going|you'?re in)\b", re.I),
     ("set_my_rsvp",)),
    ("a search it promised", re.compile(r"\b(i'?ll|i will|let me)\s+(look|search|find|check)\b", re.I),
     ("scout_venues", "search_places", "rank_venues", "check_table_availability", "check_availability", "check_weather")),
]


def unbacked(reply: str, called: set[str]) -> list[tuple[str, str]]:
    """(what, the words) for each claim in `reply` that no tool in `called` backs."""
    out = []
    for what, pattern, evidence in CLAIMS:
        m = pattern.search(reply or "")
        if m and not called & set(evidence):
            out.append((what, m.group(0)))
    return out


def correction(found: list[tuple[str, str]]) -> str:
    said = "; ".join(f"\"{words}\"" for _, words in found)
    return (f"(Check before this reaches anyone: your reply says {said}, but no tool did that in this turn. Do it now "
            "with the tool, or write the reply again without saying it was done or that you will do it. The person "
            "sees only your new reply.)")
