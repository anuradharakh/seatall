"""The Grok adapter against fake responses shaped like the Responses API (no network, no key)."""

import json
import urllib.error
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import ingest, store
from app.sources.base import Window
from app.sources.grok import GrokAdapter, GrokError, estimate_cost, parse_items, parse_start, text_and_citations

TODAY = date(2026, 10, 19)                                  # fixed, so the tests do not age
WINDOW = Window(date(2026, 11, 1), date(2026, 11, 30))
TICKET = "https://www.ticketmaster.com/event/040065300E1914A0"
VENUE = "https://hob.example/dubbie"
POST = "https://x.com/someone/status/123"

ITEMS = [
    {"title": "Trippie Redd &amp; Friends", "category": "music", "start": "2026-11-05T19:30", "venue": "Aragon Ballroom",
     "neighborhood": "Uptown", "price_text": "from $45", "is_free": False, "url": TICKET, "source": "web", "confirmed": True},
    {"title": "Dubbie & Friends", "category": "music", "start": "2026-11-13", "venue": "House of Blues", "price_text": "$15 GA",
     "is_free": False, "url": VENUE, "source": "web", "confirmed": True},
    {"title": "KATSEYE", "category": "music", "start": "2026-11-05", "venue": "United Center", "url": POST, "source": "x", "confirmed": False},
    {"title": "Not cited", "start": "2026-11-10", "url": "https://uncited.example/x", "source": "web"},
    {"title": "Too early", "start": "2026-10-20", "url": VENUE, "source": "web"},
    {"title": "No date", "start": None, "url": VENUE, "source": "web"},
    {"title": "Plain http", "start": "2026-11-10", "url": "http://plain.example/x", "source": "web"},
]


def response(items=ITEMS, cited=(TICKET, VENUE, POST, "http://plain.example/x"), fence=True, usage=None):
    body = json.dumps(items)
    return {"output": [{"type": "custom_tool_call"},
                       {"type": "message", "content": [{"type": "output_text", "text": f"```json\n{body}\n```" if fence else body,
                                                        "annotations": [{"type": "url_citation", "url": u} for u in cited]}]}],
            "usage": usage or {"input_tokens": 10_000, "output_tokens": 2_000,
                               "server_side_tool_usage_details": {"x_posts_fetched": 40, "web_search_calls": 3}}}


def adapter(reply=None, **kw):
    kw.setdefault("tools", ("x", "web"))                # the older tests use both tools; X-only is tested below
    calls = []

    def post(url, body, headers, timeout):
        calls.append((url, body, headers))
        if isinstance(reply, Exception):
            raise reply
        return reply if reply is not None else response()

    return GrokAdapter(api_key="xai-test-secret", post=post, **kw), calls


def test_request_has_both_tools_whole_day_dates_and_at_most_20_handles():
    grok, calls = adapter(handles=[f"@h{i}" for i in range(30)])
    grok.fetch(WINDOW)
    url, body, headers = calls[0]
    assert url.endswith("/responses") and headers["Authorization"] == "Bearer xai-test-secret"
    web, x = body["tools"]
    assert web == {"type": "web_search"} and x["type"] == "x_search"
    today = date.today()                                                   # post dates, not event dates: the last 60 days
    assert (x["from_date"], x["to_date"]) == ((today - timedelta(days=60)).isoformat(), (today + timedelta(days=1)).isoformat())
    assert len(x["allowed_x_handles"]) == 20
    assert "h0" in x["allowed_x_handles"] and "@h0" not in x["allowed_x_handles"]
    assert "2026-11-01" in body["input"] and "JSON array" in body["input"]


def test_without_handles_x_search_is_open():
    grok, calls = adapter(handles=[])
    grok.fetch(WINDOW)
    assert "allowed_x_handles" not in calls[0][1]["tools"][1]


def test_only_cited_https_in_window_events_with_a_date_are_kept():
    grok, _ = adapter()
    events = [e for e in (grok.normalize(i, WINDOW) for i in grok.fetch(WINDOW)) if e]
    assert [e.title for e in events] == ["Trippie Redd & Friends", "Dubbie & Friends", "KATSEYE"]
    trippie, dubbie, katseye = events
    assert (trippie.confidence, dubbie.confidence, katseye.confidence) == ("official", "official", "unconfirmed")   # an X post alone is unconfirmed
    assert trippie.all_day is False and trippie.start_at.hour == 19 and dubbie.all_day is True
    assert (trippie.venue_name, trippie.neighborhood, trippie.price_text, trippie.is_free) == ("Aragon Ballroom", "Uptown", "from $45", False)
    assert all(e.source == "grok" and e.source_url == e.url for e in events)


def test_source_ids_are_stable_and_the_key_is_never_stored():
    first, _ = adapter()
    again, _ = adapter()
    ids = [first.normalize(i, WINDOW).source_id for i in first.fetch(WINDOW)[:2]]
    assert ids == [again.normalize(i, WINDOW).source_id for i in again.fetch(WINDOW)[:2]] and len(set(ids)) == 2
    assert "xai-test-secret" not in json.dumps([first.normalize(i, WINDOW).raw for i in first.fetch(WINDOW)[:2]])


def test_unconfirmed_flag_stops_a_web_page_being_official():
    grok, _ = adapter(response([{**ITEMS[0], "confirmed": False}]))
    assert grok.normalize(grok.fetch(WINDOW)[0], WINDOW).confidence == "unconfirmed"


def test_parsing_tolerates_fences_noise_and_garbage():
    assert len(parse_items(json.dumps(ITEMS))) == 7
    assert parse_items("Sure! Here you go:\n```json\n[{\"title\": \"A\"}]\n```\nHope that helps") == [{"title": "A"}]
    assert parse_items("no json here") == [] and parse_items("[not json]") == [] and parse_items("") == []
    assert parse_items('[1, "x", {"title": "ok"}]') == [{"title": "ok"}]
    text_out, cited = text_and_citations({"citations": ["https://a.example"], "output": [{"content": [{"type": "output_text", "text": "hi", "annotations": [{"url": "https://b.example"}]}]}]})
    assert text_out == "hi" and cited == {"https://a.example", "https://b.example"}


def test_start_parsing():
    assert parse_start("2026-11-05T19:30")[0].utcoffset().total_seconds() == -6 * 3600
    assert parse_start("2026-11-05T19:30:00Z")[0].hour == 19
    moment, all_day = parse_start("2026-11-05")
    assert (moment.hour, all_day) == (0, True)
    assert parse_start("tomorrow") == (None, False) and parse_start(None) == (None, False) and parse_start(5) == (None, False)


def test_cost_estimate_uses_tokens_posts_and_searches():
    assert estimate_cost({"input_tokens": 10_000, "output_tokens": 2_000,
                          "server_side_tool_usage_details": {"x_posts_fetched": 40, "web_search_calls": 3}}) == round(0.02 + 0.012 + 0.2 + 0.015, 4)
    assert estimate_cost({}) == 0
    grok, _ = adapter()
    grok.fetch(WINDOW)
    assert grok.last_cost_usd == 0.247 and grok.last_usage["server_side_tool_usage_details"]["x_posts_fetched"] == 40


def test_failures_have_clean_messages_without_the_key():
    http = urllib.error.HTTPError("https://api.x.ai/v1/responses", 429, "Too Many", {}, None)
    with pytest.raises(GrokError) as err:
        adapter(http)[0].fetch(WINDOW)
    assert "429" in str(err.value) and "xai-test-secret" not in str(err.value)
    with pytest.raises(GrokError):
        adapter(TimeoutError())[0].fetch(WINDOW)
    import http.client
    with pytest.raises(GrokError, match="IncompleteRead"):                    # the connection dropped mid-answer
        adapter(http.client.IncompleteRead(b"partial", 100))[0].fetch(WINDOW)
    with pytest.raises(GrokError, match="not set"):
        GrokAdapter(api_key="", post=lambda *a: {}).fetch(WINDOW)


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def test_ingest_saves_events_and_records_the_run(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    result = ingest.run(db, adapter()[0], WINDOW, today=TODAY)
    assert result["fetched"] == 7 and result["inserted"] == 3 and result["dropped"] == 4 and result["cost_usd"] == 0.247
    assert result["usage"]["input_tokens"] == 10_000                                   # the real usage is shown, to check the cost estimate
    with db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM events.seatall_events")).scalar() == 3
        run = c.execute(text("SELECT fetched, inserted, estimated_cost_usd, error FROM events.ingest_runs")).one()
    assert (run[0], run[1], float(run[2]), run[3]) == (7, 3, 0.247, None)
    assert ingest.run(db, adapter()[0], WINDOW, today=TODAY)["inserted"] == 0                      # running again adds nothing


def test_a_failed_call_is_recorded_without_the_key(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    with pytest.raises(GrokError):
        ingest.run(db, adapter(TimeoutError())[0], WINDOW)
    with db.connect() as c:
        error = c.execute(text("SELECT error FROM events.ingest_runs")).scalar()
    assert error.startswith("GrokError") and "xai-test-secret" not in error


def test_daily_spend_cap_and_cooldown_stop_a_run_before_any_call(db, monkeypatch):
    grok, calls = adapter()
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GROK_SPEND_CAP_USD", "0.20")
    ingest.run(db, grok, WINDOW, today=TODAY)                                                      # costs 0.247, over the cap
    with pytest.raises(ingest.GuardStop, match="spend cap"):
        ingest.run(db, grok, WINDOW, today=TODAY)
    assert len(calls) == 1
    monkeypatch.setenv("GROK_SPEND_CAP_USD", "50")
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "3600")
    with pytest.raises(ingest.GuardStop, match="cooldown"):
        ingest.run(db, grok, WINDOW, today=TODAY)
    assert len(calls) == 1


def test_month_windows_cover_this_month_from_today_and_the_next():
    this_month, next_month = ingest.month_windows(date(2026, 10, 19))
    assert (this_month.start, this_month.end) == (date(2026, 10, 19), date(2026, 10, 31))
    assert (next_month.start, next_month.end) == (date(2026, 11, 1), date(2026, 11, 30))
    assert [(w.start, w.end) for w in ingest.month_windows(date(2026, 12, 5))] == [(date(2026, 12, 5), date(2026, 12, 31)), (date(2027, 1, 1), date(2027, 1, 31))]
    assert len(ingest.month_windows(date(2026, 10, 19), 1)) == 1


def test_two_months_are_two_calls_and_the_cooldown_guards_only_the_start(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "3600")
    grok, calls = adapter(response([ITEMS[0]]))
    results = ingest.run_all(db, grok, [Window(date(2026, 11, 1), date(2026, 11, 30)), Window(date(2026, 12, 1), date(2026, 12, 31))])
    assert len(calls) == 2 and len(results) == 2                      # exactly two paid calls
    with pytest.raises(ingest.GuardStop, match="cooldown"):           # a second batch right away is refused
        ingest.run_all(db, grok, [Window(date(2026, 11, 1), date(2026, 11, 30))])
    assert len(calls) == 2


X_POST = "https://x.com/AragonBallroom/status/2103484841626935696"
FAN_POST = "https://x.com/someFan/status/999"
X_ONLY_ITEMS = [
    {"title": "Trippie Redd", "category": "music", "start": "2026-11-05T19:30", "venue": "Aragon Ballroom", "price_text": None,
     "post_url": X_POST, "link": TICKET},
    {"title": "KATSEYE", "category": "music", "start": "2026-11-05", "venue": "United Center", "post_url": FAN_POST, "link": None},
    {"title": "Made up", "start": "2026-11-06", "post_url": "https://x.com/ghost/status/1", "link": None},       # post not cited
    {"title": "Not a post", "start": "2026-11-06", "post_url": "https://example.com/status/1", "link": None},
    {"title": "Scam link", "start": "2026-11-07", "post_url": FAN_POST, "link": "http://phish.example/x"},
]


def test_x_only_is_the_default_and_sends_only_x_search():
    grok = GrokAdapter(api_key="k", handles=["AragonBallroom"], post=lambda *a: {"output": []})
    assert grok.tools == ("x",)
    body = grok.build_request(WINDOW)
    assert [t["type"] for t in body["tools"]] == ["x_search"] and "Use ONLY posts on X" in body["input"] and "post_url" in body["input"]
    both = GrokAdapter(api_key="k", tools=("x", "web"), post=lambda *a: {}).build_request(WINDOW)
    assert [t["type"] for t in both["tools"]] == ["web_search", "x_search"]
    assert GrokAdapter(api_key="k", tools=("bogus",), post=lambda *a: {}).tools == ("x",)


def test_the_prompt_asks_for_free_things_get_togethers_and_a_mix_and_names_the_summary_field():
    body = GrokAdapter(api_key="k", post=lambda *a: {}).build_request(WINDOW)["input"]
    both = GrokAdapter(api_key="k", tools=("x", "web"), post=lambda *a: {}).build_request(WINDOW)["input"]
    for prompt in (body, both):
        assert "FREE things" in prompt and "free pizza" in prompt and "Get-togethers" in prompt and "social" in prompt
        assert "not more than 3 from one venue" in prompt and '"summary"' in prompt and "at most 40 items" in prompt


def test_a_get_together_keeps_its_summary_and_the_free_food_note():
    item = {"title": "Trivia Night", "category": "social", "start": "2026-11-12T19:00", "venue": "Beat Kitchen", "is_free": True,
            "price_text": "Free entry, free pizza", "summary": "Weekly pub trivia, free pizza at 7.", "post_url": POST,
            "link": "https://beatkitchen.example/trivia", "_cited": ["https://x.com/i/status/123"]}
    event = GrokAdapter(api_key="k", post=lambda *a: {}).normalize(item, WINDOW)
    assert (event.category, event.is_free, event.price_text, event.summary) == ("social", True, "Free entry, free pizza", "Weekly pub trivia, free pizza at 7.")


def test_x_only_trust_comes_from_the_account_list_not_from_the_model():
    grok, _ = adapter(response(X_ONLY_ITEMS, cited=(X_POST, FAN_POST)), handles=["@AragonBallroom"], tools=("x",))
    events = [e for e in (grok.normalize(i, WINDOW) for i in grok.fetch(WINDOW)) if e]
    assert [e.title for e in events] == ["Trippie Redd", "KATSEYE", "Scam link"]          # uncited and non-X posts are dropped
    trippie, katseye, scam = events
    assert (trippie.confidence, katseye.confidence) == ("official", "unconfirmed")        # listed account vs a fan
    assert trippie.url == TICKET and trippie.source_url == X_POST                         # the post's own ticket link is kept
    assert katseye.url == FAN_POST and scam.url == FAN_POST                               # no link, or an http one: fall back to the post
    assert trippie.raw["_poster"] == "aragonballroom"


def test_x_only_without_an_account_list_everything_is_unconfirmed():
    grok, _ = adapter(response(X_ONLY_ITEMS, cited=(X_POST, FAN_POST)), handles=[], tools=("x",))
    assert {e.confidence for e in (grok.normalize(i, WINDOW) for i in grok.fetch(WINDOW)) if e} == {"unconfirmed"}


def test_the_tools_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("GROK_TOOLS", "x, web")
    assert GrokAdapter(api_key="k", post=lambda *a: {}).tools == ("x", "web")


def test_the_post_window_is_recent_posts_and_the_event_dates_are_in_the_prompt(monkeypatch):
    monkeypatch.setenv("GROK_POST_LOOKBACK_DAYS", "30")
    body = GrokAdapter(api_key="k", post=lambda *a: {}).build_request(WINDOW, today=date(2026, 10, 19))
    x = [t for t in body["tools"] if t["type"] == "x_search"][0]
    assert (x["from_date"], x["to_date"]) == ("2026-09-19", "2026-10-20")
    assert "2026-11-01" in body["input"] and "2026-11-30" in body["input"]


def test_an_empty_result_keeps_the_answer_text_for_diagnosis(db, monkeypatch):
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    result = ingest.run(db, adapter(response([], fence=False))[0], WINDOW)
    assert result["fetched"] == 0 and result["answer_head"] == "[]"


def test_x_reports_citations_without_the_account_so_posts_are_matched_by_id():
    from app.sources.grok import clean_link, status_id
    assert status_id("https://x.com/i/status/2110489194246357262") == status_id("https://x.com/HOBChicago/status/2110489194246357262") == "2110489194246357262"
    assert status_id("https://x.com/HOBChicago") is None and status_id(None) is None
    item = {"title": "Dubbie & Friends", "category": "music", "start": "2026-11-13", "venue": "House of Blues", "price_text": "$15 GA",
            "post_url": "https://x.com/HOBChicago/status/2110489194246357262", "link": "https://auravisprod.org/shows/dubbie-and-friends"}
    grok, _ = adapter(response([item, {**item, "title": "Other", "post_url": "https://x.com/HOBChicago/status/777"}],
                               cited=("https://x.com/i/status/2110489194246357262",)), handles=["HOBChicago"], tools=("x",))
    events = [e for e in (grok.normalize(i, WINDOW) for i in grok.fetch(WINDOW)) if e]
    assert [e.title for e in events] == ["Dubbie & Friends"]                              # the id 777 was never cited
    assert events[0].confidence == "official" and events[0].source_url == "https://x.com/HOBChicago/status/2110489194246357262"
    assert clean_link("https://www.ticketmaster.com/event/04?utm_source=FB&utm_term=x&id=7&fbclid=abc") == "https://www.ticketmaster.com/event/04?id=7"


def test_replay_ingests_a_saved_response_without_calling_xai_and_costs_nothing(db, monkeypatch, tmp_path):
    from app.sources.grok import replay
    saved = tmp_path / "saved.json"
    saved.write_text(json.dumps(response(X_ONLY_ITEMS[:1], cited=(X_POST,))))
    monkeypatch.setenv("GROK_COOLDOWN_SECONDS", "0")
    result = ingest.run(db, replay(saved, handles=["AragonBallroom"], tools=("x",)), WINDOW, today=date(2026, 11, 4))   # a fixed "today": the saved event is dated 5 Nov
    assert result["inserted"] == 1 and result["cost_usd"] == 0.0
