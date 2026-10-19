"""What SeatAll knows about outings, from app/registry/outings.yaml: activities in categories (WHAT), and occasions
in rule groups (the OCCASION). WHERE (out / at someone's home / not said) is fixed in app/agents/routing.py.

The YAML is generated from the team's slim sheet (scripts/build_outings.py). Its numbers are ESTIMATES: they only ever
feed gentle hints ("usually booked 1–4 weeks ahead"), never facts, filters or refusals. Real data wins.
"""

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

PATH = Path(__file__).with_name("outings.yaml")
SECTIONS = ("food_drinks", "things_to_do", "celebrations", "hangouts")


@dataclass(frozen=True)
class Outing:
    key: str                     # e.g. "bar"
    name: str                    # e.g. "Bar"
    category: str                # e.g. "Food & Drinks"
    section: str                 # the strategy section: food_drinks | things_to_do | hangouts
    facts: dict = field(default_factory=dict)   # where, how_to_book, examples, not_this, typical_*, notes, ...

    @property
    def where(self) -> str:
        """Out | Home | Either ("" for a category's "not said" entry)."""
        return self.facts.get("where", "")

    @property
    def how_to_book(self) -> str:
        """e.g. "table", "walk-in or table", "ticket for a date"."""
        return self.facts.get("how_to_book", "")

    def hint(self) -> str:
        """One short line of TYPICAL values for the agent (labelled as an estimate, never a quote)."""
        f = self.facts
        bits = [f"usually planned {f['typical_lead_time']} ahead" if f.get("typical_lead_time") else None,
                f"groups of {f['typical_group_size']}" if f.get("typical_group_size") else None,
                f"about {f['typical_price_pp']}" if f.get("typical_price_pp") else None,
                "can be outdoors" if f.get("outdoor_possible") else None]
        return "typical (team estimate): " + ", ".join(b for b in bits if b) if any(bits) else ""


@dataclass(frozen=True)
class Occasion:
    key: str                     # e.g. "birthday"
    name: str                    # e.g. "Birthday"
    rule_group: str              # e.g. "celebrate_someone"
    rule_name: str               # e.g. "Celebrate someone"
    does: str                    # what SeatAll does for this rule group
    examples: str = ""
    not_this: str = ""


@lru_cache(maxsize=1)
def _doc() -> dict:
    return yaml.safe_load(PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load() -> dict[str, Outing]:
    """Every activity by key."""
    out = {}
    for category, c in _doc()["categories"].items():
        for key, act in c["activities"].items():
            facts = {k: v for k, v in act.items() if k != "name"}
            out[key] = Outing(key=key, name=act["name"], category=category, section=c["section"], facts=facts)
    return out


def categories() -> list[str]:
    return list(dict.fromkeys(o.category for o in load().values()))


def source() -> str:
    return _doc()["source"]


def category_key(category: str) -> str:
    """The "not said or other" label of a category, e.g. "any_food_and_drinks"."""
    return "any_" + category.lower().replace("&", "and").replace("-", "_").replace(" ", "_")


@lru_cache(maxsize=1)
def unspecified() -> dict[str, Outing]:
    """One "activity not said or not in the list" entry per category ("something fun downtown")."""
    sections = {o.category: o.section for o in load().values()}
    return {category_key(c): Outing(key=category_key(c), name=f"{c}, activity not said", category=c, section=sections[c])
            for c in categories()}


def lookup(key: str | None) -> Outing | None:
    """An activity or a category's "not said" entry, by key."""
    return (load().get(key) or unspecified().get(key)) if key else None


def in_category(category: str) -> list[Outing]:
    return [o for o in load().values() if o.category == category]


@lru_cache(maxsize=1)
def occasions() -> dict[str, Occasion]:
    """Every occasion by key, including "none" and "other_occasion"."""
    groups = _doc()["rule_groups"]
    return {key: Occasion(key=key, name=o["name"], rule_group=o["rule_group"], rule_name=groups[o["rule_group"]]["name"],
                          does=groups[o["rule_group"]]["does"], examples=o.get("examples", ""), not_this=o.get("not_this", ""))
            for key, o in _doc()["occasions"].items()}


def occasion(key: str | None) -> Occasion | None:
    """A real occasion by key; None for "none", unknown keys and no key."""
    return occasions().get(key) if key and key != "none" else None
