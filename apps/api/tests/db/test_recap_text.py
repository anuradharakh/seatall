"""The recap card's words and picture prompt (R2): only group-visible facts go in, no name or private need can come out, and a
bad caption is replaced by a fixed line (a fake model; no Gemini).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import select

from app.db.models import Booking, Plan, PlanOption
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.services import recap
from scripts.seed import sid

BESTE, ANU, ALBERTO = (str(sid("user", h)) for h in ("beste", "anu", "alberto"))


class FakeLLM:
    def __init__(self, text=None, boom=False):
        self.text, self.boom, self.prompts = text, boom, []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        if self.boom:
            raise RuntimeError("model down")
        return self.text


def booked_plan(chat, place="Aba", party=3):
    plan_store.record_participants(chat, BESTE, None, [BESTE, ANU, ALBERTO])
    pid = plan_store.current_plan_id(chat)
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        plan.start_at = datetime.now(timezone.utc) - timedelta(days=3)
        plan.subcategory, plan.occasion = "restaurant", "birthday"
        plan_store.save_options(s, plan, [{"place_id": "recap-aba", "name": place, "group_match_score": 80, "match_reasons": []}])
        opt = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id))
        plan.status, plan.selected_option_id = "booked", opt.id
        s.add(Booking(plan_id=plan.id, option_id=opt.id, booked_by=uuid.UUID(BESTE), status="confirmed", start_at=plan.start_at,
                      party_size=party, booking_phone_e164="+13125550100", idempotency_key=f"recap-{uuid.uuid4().hex}",
                      confirmation_number="SA-RECAP1"))
    return pid


def test_facts_hold_only_what_the_group_sees(seeded):
    pid = booked_plan("recap-facts")
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        f = recap.facts(s, plan)
        names = recap.names_in(s, plan)
    assert f["place"] == "Aba" and f["party"] == 3 and f["outing"] == "restaurant" and f["occasion"] == "birthday" and f["weekday"]
    assert set(f) == {"place", "is_event", "outing", "weekday", "party", "occasion"}          # nothing else can get through
    flat = " ".join(str(v) for v in f.values()).lower()
    assert not any(n in flat for n in names)                                                  # no one's name
    assert {"beste", "anu", "alberto"} <= names                                               # but names are known, to reject them


def test_a_caption_that_names_someone_or_touches_a_private_need_is_not_safe():
    names = {"beste", "anu"}
    assert recap.is_safe("Three friends, one very good pasta night.", names)
    assert not recap.is_safe("Beste finished everyone's pasta again.", names)
    assert not recap.is_safe("Good thing the vegetarian found a menu.", names)
    assert not recap.is_safe("Nobody was drunk, mostly.", names)
    assert not recap.is_safe("", names)
    assert not recap.is_safe("x" * (recap.MAX_CAPTION + 1), names)


def test_the_model_caption_is_used_when_safe_and_replaced_when_not(seeded):
    pid = booked_plan("recap-caption")
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        f, names = recap.facts(s, plan), recap.names_in(s, plan)
    ok = FakeLLM("Three friends, one table, zero leftovers.")
    assert recap.write_caption(f, names, ok) == "Three friends, one table, zero leftovers."
    assert "Aba" in ok.prompts[0] and "never name a person" in ok.prompts[0]
    assert not any(n in ok.prompts[0].lower() for n in names)                                 # the model never saw a name
    for bad in (FakeLLM("Anu ate the last slice."), FakeLLM(""), FakeLLM(boom=True)):
        assert recap.write_caption(f, names, bad) == recap.fallback_caption(f)
    assert recap.is_safe(recap.fallback_caption(f), names)


def test_the_fallback_caption_reads_well_with_and_without_facts():
    assert recap.fallback_caption({"party": 6, "place": "Aba", "weekday": "Friday"}) == "6 friends at Aba on a Friday. One night worth remembering."
    assert recap.fallback_caption({}) == "The group. One night worth remembering."


def test_the_picture_prompt_asks_for_cartoons_the_right_count_and_no_text():
    p = recap.image_prompt({"outing": "restaurant", "place": "Aba", "party": 6, "occasion": "birthday", "is_event": False})
    assert "exactly 6 cartoon friends" in p and "Aba" in p and "birthday" in p
    assert "do not draw any text" in p and "not realistic people" in p
    assert "exactly 8 cartoon friends" in recap.image_prompt({"outing": "karaoke", "party": 20})   # a crowd is capped
    assert "at Aba" not in recap.image_prompt({"outing": "concert", "place": "Aba", "party": 3, "is_event": True})


def test_the_friends_are_drawn_neutral_by_default_and_the_original_leaves_it_to_the_model(monkeypatch):
    f = {"outing": "restaurant", "place": "Aba", "party": 2, "occasion": None, "is_event": False}
    monkeypatch.delenv("SEATALL_RECAP_CHARACTERS", raising=False)
    neutral = recap.image_prompt(f)
    assert "gender-neutral" in neutral and "Do not assume or show anyone's gender" in neutral and "exactly 2 cartoon friends" in neutral
    assert "gender" not in recap.image_prompt(f, characters="original")               # the model decides, as before
    monkeypatch.setenv("SEATALL_RECAP_CHARACTERS", "original")
    assert recap.characters_setting() == "original" and "gender" not in recap.image_prompt(f)
    assert "gender-neutral" in recap.image_prompt(f, characters="neutral")             # an explicit choice wins over the setting
    monkeypatch.setenv("SEATALL_RECAP_CHARACTERS", "nonsense")
    assert recap.characters_setting() == "neutral"                                    # anything else is the safe default
    assert "do not draw any text" in neutral and "not realistic people" in neutral    # the other rules still hold
