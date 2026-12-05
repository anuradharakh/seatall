# app/agents/runner.py
# Drives the ReAct orchestrator for the HTTP layer and translates its live tool
# activity into the same {step}/{result} shape the frontend already consumes. Each
# tool the agent calls becomes a real "thinking" step (not hand-authored filler),
# and the venue cards are pulled from the search/rank tool outputs.

import json
import logging
import os
import time
from datetime import datetime, timezone

from langgraph.errors import GraphRecursionError

from app.agents import claims, repeat_guard
from app.agents.orchestrator import agent
from app.persistence import plans as plan_store
from app.data.directory import USERS
from app.persistence.messages import save_message
from app.services import booking_sync
from app.services.resolution import group_for_chat


log = logging.getLogger(__name__)

# Bounded cost: a turn may make at most this many tool-call rounds (tools called together in one round count once;
# a round is 2 graph steps). No finished eval turn has needed more than 7, so it only stops a loop; an identical
# repeated call is stopped sooner by app/agents/repeat_guard.py.

MAX_TOOL_CALLS = int(os.getenv("SEATALL_MAX_TOOL_CALLS", "15"))
GAVE_UP = "That took more steps than I'm allowed in one go — tell me what to focus on and I'll continue."


def _tag_sender(user_id: str, chat_id: str, message: str, shared: bool = False) -> str:
    """In a shared group chat, prefix each message with its sender so the agent knows
    WHO said "I'm vegan this week". Private chats are left untouched."""
    if not (shared or group_for_chat(chat_id)):
        return message
    u = USERS.get(user_id) or {}
    label = u.get("name", user_id) + (f" {u['last_name'][0]}." if u.get("last_name") else "")
    return f"[{label} · {user_id}] {message}"


def _with_background(tagged: str, background: list[tuple[str, str]] | None, chat_id: str) -> str:
    """The message as the model sees it: the chat since its last reply (said by people, not to the agent) first.

    The agent answers only when mentioned, but it reads the rest so "402-999-9999" typed a moment before
    "@SeatAll" is not lost. Only what the model reads changes: the confirmation check still judges the raw message."""
    if not background:
        return tagged
    lines = "\n".join(_tag_sender(uid, chat_id, text, True) for uid, text in background)
    return ("[Recent chat since your last reply. It was NOT addressed to you: use it as context only and do not "
            f"answer it separately]\n{lines}\n\n[Addressed to you now]\n{tagged}")


def _msg_text(msg) -> str:
    """Extract plain text from a message whose content may be a string or a list
    of Gemini content parts."""
    c = getattr(msg, "content", "")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(
            p.get("text", "") for p in c
            if isinstance(p, dict) and p.get("type") == "text"
        )
    return str(c or "")


def _parse_tool_result(msg):
    """A ToolMessage's content is the JSON-serialized dict the tool returned."""
    raw = getattr(msg, "content", None)
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {}


def _step_for_tool(name: str, result: dict) -> str | None:
    """Human-readable step from a tool result (mirrors the old per-node steps)."""
    if name == "resolve_participants":
        if result.get("invited"):
            return f"Invited {' and '.join(result['invited'])}" + (
                " and re-ranked the places for everyone" if result.get("options_reranked_for_everyone") else "")
        if result.get("resolved") and result.get("status") != "solo":
            who = result.get("group_name") or "who's coming"
            return f"Resolved {who} ({result.get('member_count')} members)"
        return None  # solo — no signal, stay quiet
    if name == "check_availability":
        by = result.get("people_by_source") or {}
        without = sum(by.get(k, 0) for k in ("entered_times", "usual_times", "nothing"))
        if without:
            return f"Checked calendars ({without} without one connected)"
        return "Checked everyone's calendars" if by.get("calendar") else None
    if name == "search_places":
        n = result.get("count", 0)
        return f"Found {n} venue{'' if n == 1 else 's'}" if n else None
    if name == "rank_venues":
        n = result.get("count", 0)
        return f"Ranked {n} option{'' if n == 1 else 's'} by group fit" if n else None
    if name == "scout_venues":
        n, checked = result.get("count", 0), result.get("checked", 0)
        if result.get("status") == "availability_unknown":
            return "Couldn't reach the booking system to check tables"
        if checked:
            return f"Checked tables at {checked} places: {n} can seat you" if n else f"Checked tables at {checked} places: none free"
        return f"Found {n} venue{'' if n == 1 else 's'}" if n else None
    if name == "set_plan_time" and result.get("done"):
        return f"Set the time: {result['when']}" if result.get("when") else "Moved the plan"
    if name == "set_plan_time" and result.get("suggested"):
        return "Suggested the time to the organizer"
    if name == "check_weather":
        if result.get("status") == "ok":
            return f"Checked the forecast: {result['risk']} likely" if result.get("mention") else "Checked the forecast"
        return {"too_far_ahead": "The forecast doesn't reach that far yet",
                "unknown": "Couldn't reach the weather service"}.get(result.get("status"))
    if name == "check_table_availability":
        status = result.get("status")
        venue = result.get("venue_name") or "the venue"
        labels = {
            "available": f"{venue} has a table",
            "no_table_at_time": f"{venue} has no table at that time",
            "party_over_max": f"{venue} is too small for the group",
            "no_tables_that_day": f"{venue} has no tables that day",
            "timeout": f"Couldn't reach {venue}'s booking system",
        }
        return labels.get(status)
    if name == "book_reservation":
        if result.get("booked"):
            return "Booked the table"
        return "Checked the table, waiting for a yes" if result.get("needs_confirmation") else None   # a refusal: quiet
    if name == "get_plan_status" and result.get("found"):
        r = result["rsvp"]
        return f"Checked the plan: {r['accepted']} of {r['participants']} in, {result['votes']['voted']} voted"
    if name == "remind_to_vote" and result.get("done"):
        n = result.get("reminded", 0)
        return f"Reminded {n} {'person' if n == 1 else 'people'} to vote" if n else "Everyone has voted"
    if name == "cast_my_vote" and result.get("voted"):
        return f"Recorded the vote for {result.get('voted_for') or 'that option'}"
    if name == "set_plan_budget" and result.get("done"):
        return f"Set the budget to {'$' * result['budget_tier']}"
    if name == "recommend_place" and result.get("done"):
        return f"Marked {result['recommended']} as a recommendation"
    if name == "cancel_booking":
        if result.get("cancelled"):
            return "Cancelled the booking"
        return "Checked the cancellation policy" if result.get("needs_confirmation") else None
    return None


def _places_from_tool(name: str, result: dict) -> list | None:
    """Venue cards for the UI: prefer ranked venues, fall back to raw search."""
    if name == "rank_venues":
        return result.get("ranked_venues")
    if name == "scout_venues":
        return result.get("venues") or None
    if name == "search_places":
        return result.get("venues")
    if name == "search_events":
        return [_event_card(e) for e in result.get("events") or []] or None
    return None


def _event_card(e: dict) -> dict:
    """An event as a card, in the venue cards' shape (vote buttons, match) plus what an event shows."""
    return {"kind": "event", "option_id": e.get("option_id"), "name": e["title"], "address": e.get("venue"),
            "group_match_score": e.get("group_match_score"), "match_reasons": [e["fits"]] if e.get("fits") else [],
            "when": e.get("when"), "venue": e.get("venue"), "price": e.get("price"), "is_free": e.get("is_free"), "link": e.get("link"),
            "listed_by": e.get("listed_by"), "sources": e.get("sources"), "confirmed": e.get("confirmed", True), "category": e.get("category"), "fits": e.get("fits"),
            "ongoing": e.get("ongoing"), "until": e.get("until")}


def _messages(thread_key: str) -> list:
    return agent.get_state({"configurable": {"thread_id": thread_key}}).values.get("messages", []) or []


def _carry_over(start_key: str, end_key: str, already: int, move: bool = False) -> None:
    """A run can start in one memory and end on another plan (it created a plan, or switched to one).
    The next message will be handled in the memory of the plan it ended on, so the turn that led there
    (the question just asked, the options just shown) is copied into it. Otherwise "yes, do it" would
    arrive in a memory that never saw the question. `move`: the turn started a separate plan (start_new_plan), so
    it is about that plan only and leaves the plan it started on (its memory doesn't keep the other outing's talk)."""
    try:
        turn = _messages(start_key)[already:]
        if turn:
            agent.update_state({"configurable": {"thread_id": end_key}}, {"messages": turn}, as_node="agent")
            if move:
                from langchain_core.messages import RemoveMessage
                gone = [RemoveMessage(id=m.id) for m in turn if getattr(m, "id", None)]
                if gone:
                    agent.update_state({"configurable": {"thread_id": start_key}}, {"messages": gone}, as_node="agent")
    except Exception:
        log.exception("could not carry this turn over to the plan's memory (%s -> %s)", start_key, end_key)


def run_agent_stream(user_id: str, group_id: str, message: str, user_timezone: str = None,
                     shared: bool = False, persist: bool = True, plan_id: str | None = None,
                     background: list[tuple[str, str]] | None = None, shown: str | None = None):
    """Yield (event_type, payload) tuples: ('step', {...}) as tools run, then a
    final ('result', {...}) with the reply and venues. The checkpointer persists
    conversation state by thread_id (the plan's id once there is a plan) — no manual history handling.

    `user_timezone` is where the sender's device is right now. Injected like the
    ids so day words resolve on the user's calendar while clock times stay on the
    venue's; the model can't override it.

    `background` is the chat people had since the agent's last reply without mentioning it, as (user_id, text).

    `shared` marks a group/plan thread (messages get the sender's name). `persist=False`
    leaves saving the messages to the caller (the conversation API already saved the
    user's message and saves the reply itself). `shown` is what the person typed, saved in place of `message` when
    the server added context to it ("Plan it again", app/chat/again.py)."""
    # The server decides which plan this message is about (the model never does). The agent's memory is
    # that plan's own thread, so a new plan starts clean; until the chat has a plan it is the chat's.
    plan = plan_id or plan_store.run_default_plan_id(group_id, user_id)
    booking_sync.reconcile_plan(plan)     # did the venue cancel since we last looked? (best effort, throttled)
    start_key = plan or group_id
    already = len(_messages(start_key))   # where this turn begins in the starting memory
    # Shared by every tool call of this run. `started_at` and `user_message` are what the confirmation gate
    # checks: the person's own words in THIS run, and that a proposal came from an earlier one.
    # `pinned`: the server named the plan (a plan's own chat), so start_new_plan refuses there.
    run = {"plan_id": plan, "started_at": datetime.now(timezone.utc), "user_message": message, "pinned": plan_id is not None}
    from app.agents import routing                     # S24b: shadow = label in the background only; on = guide the prompt
    run["routing_note"] = {}                           # what routing wrote this turn (start_new_plan moves it)
    run["routing"] = routing.for_run(group_id, plan, user_id, message, note=run["routing_note"])
    config = {"configurable": {
        "thread_id": start_key,           # the agent's memory
        "chat_id": group_id,              # the chat the message belongs to (plans and chat messages are keyed by it)
        "group_id": group_id,
        "user_id": user_id,
        "user_timezone": user_timezone,
        "shared": shared,                 # a group or plan chat (everyone there already sees the conversation)
        "run": run,
    }, "recursion_limit": 2 * MAX_TOOL_CALLS + 1}

    usage = {"model_calls": 0, "counted_calls": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0,
             "thinking_tokens": 0, "total_tokens": 0}
    started = time.monotonic()

    if persist:
        save_message(group_id, user_id, shown or message)

    state = {"reply": "", "places": [], "shared_chat": None, "called": set()}

    def drain(content: str):
        """Stream one agent turn: yield its steps, and keep its reply, venue cards and the tools that ran."""
        state["reply"] = ""
        repeat_guard.start(run)               # each pass starts with no calls remembered
        chunks = agent.stream({"messages": [{"role": "user", "content": content}]}, config=config, stream_mode="updates")
        while True:
            try:
                chunk = next(chunks)
            except StopIteration:
                break
            except GraphRecursionError:
                state["reply"] = GAVE_UP
                break
            stopped = False
            for node, update in chunk.items():
                for msg in (update or {}).get("messages", []) or []:
                    kind = msg.__class__.__name__
                    if kind == "ToolMessage":
                        name = getattr(msg, "name", "")
                        state["called"].add(name)
                        result = _parse_tool_result(msg)
                        stopped = stopped or repeat_guard.stopped(result)
                        step = _step_for_tool(name, result)
                        if step:
                            yield "step", {"type": "step", "text": step}
                        got = _places_from_tool(name, result)
                        if got:
                            state["places"] = got
                        if name == "resolve_participants" and isinstance(result, dict) \
                                and result.get("invited") and result.get("plan_chat_id"):
                            state["shared_chat"] = {"conversation_id": result["plan_chat_id"], "with": result["invited"]}
                    elif kind == "AIMessage":
                        _add_usage(usage, msg)
                        # The final assistant turn has text and no pending tool calls.
                        if not getattr(msg, "tool_calls", None):
                            text = _msg_text(msg)
                            if text.strip():
                                state["reply"] = text
            if stopped:
                # the repeat guard refused an identical call: end the pass here instead of letting the model spend the
                # step cap on it; a run with no words gets one tool-free reply below (_write_reply)
                chunks.close()
                break

    carried = _carry_out_yes(config, run, user_id, group_id)
    content = message
    if carried:
        name, result, summary = carried
        state["called"].add(name)
        step = _step_for_tool(name, result)
        if step:
            yield "step", {"type": "step", "text": step}
        content = f"{message}\n\n{YES_DONE.format(summary=summary, tool=name, result=_short_json(result))}"
    yield from drain(_with_background(_tag_sender(user_id, group_id, content, shared), background, group_id))
    found = claims.unbacked(state["reply"], state["called"]) if state["reply"] != GAVE_UP else []
    if found:
        # a reply that says something was done (or will be) with no tool behind it gets one more turn: do it, or
        # say it plainly (batch 6; the prompt line alone didn't hold)
        log.info("reply claims %s with no tool behind it; one more turn", [w for w, _ in found])
        first = state["reply"]
        yield from drain(claims.correction(found))
        if not state["reply"].strip() or claims.unbacked(state["reply"], state["called"]):
            # the extra turn came back empty (Gemini, now and then) or still claims it: the first reply used to go
            # out as it was ("I'll find dinner options… Looking for places now!" with no search, search-fails run)
            state["reply"] = _rewrite_reply(config, start_key, first, found) or CLAIM_FALLBACK
    reply, places, shared_chat = state["reply"], state["places"], state["shared_chat"]

    _log_usage(run, group_id, user_id, message, usage, started, gave_up=reply == GAVE_UP)
    end_key = run.get("plan_id") or group_id
    if end_key != start_key:
        _carry_over(start_key, end_key, already, move=run.get("new_plan_id") == end_key)
    if run.get("plan_id") and routing.mode() != "off":
        routing.remember_outing(run["plan_id"], group_id)    # a plan made in this run gets the outing it's about

    if not reply.strip():
        # The model can end a turn with no words after a tool call. A tool's message is written for the model ("Read
        # this back to the organizer…", "show this summary…"), so it is never the reply: the model writes
        # one, in one more call with no tools, and a neutral line only if that fails (audit H5).
        reply = _write_reply(config, end_key) or "Done."
    if shared_chat and not shared and reply != GAVE_UP:
        reply = f"{invite_line(shared_chat['with'])}\n\n{reply}"
    if reply and persist:
        save_message(group_id, user_id, reply, sender_type="agent", plan_id=run.get("plan_id"))
    if shared_chat and not shared:
        _post_to_shared_chat(shared_chat, user_id, run.get("plan_id"))

    yield "result", {
        "type": "result",
        "reply": reply,
        "places": places,
        "plan_id": run.get("plan_id"),    # the plan this run ended on (it may have created or switched one)
        **({"shared_chat": shared_chat} if shared_chat and not shared else {}),   # the app offers to continue there
    }


CLAIM_FALLBACK = "I couldn't do that just now. Ask me again and I'll give it another go."
REWRITE = ("(Your last reply was: \"{reply}\". It says {said}, but no tool did that. Write it again for the person "
           "without saying it was done or that you are doing it: say what is true now, and what they can ask for. "
           "Don't call any tools.)")


def _rewrite_reply(config: dict, thread_key: str, reply: str, found: list) -> str:
    """One tool-free call that writes the reply again without a claim no tool backs; '' if that fails or the new
    reply claims something too (the caller then says something plain)."""
    from langchain_core.messages import AIMessage, HumanMessage
    from app.agents.orchestrator import _prompt
    llm = getattr(agent, "seatall_llm", None)
    if llm is None:
        return ""
    try:
        cfg = {**config, "configurable": {**config["configurable"], "thread_id": thread_key}}
        said = ", ".join(f"\"{words}\"" for _, words in found)
        messages = _prompt({"messages": _messages(thread_key)}, cfg) + [HumanMessage(content=REWRITE.format(reply=reply, said=said))]
        text = _msg_text(llm.invoke(messages)).strip()
        if not text or claims.unbacked(text, set()):
            return ""
        agent.update_state({"configurable": {"thread_id": thread_key}}, {"messages": [AIMessage(content=text)]},
                           as_node="agent")
        return text
    except Exception:
        log.warning("could not rewrite a reply that claimed something no tool did", exc_info=True)
        return ""


REPLY_NOW = ("(No new message. Write your reply to the person now, in a few words: what was just done, from the "
             "tool results above, and what happens next. Don't call any tools.)")


def _write_reply(config: dict, thread_key: str) -> str:
    """One model call, with no tools, for a run that ended with no words; added to the agent's memory as its own reply
    so the next turn knows what it said. '' when that isn't possible (then the caller says something neutral)."""
    from langchain_core.messages import AIMessage, HumanMessage
    from app.agents.orchestrator import _prompt
    llm = getattr(agent, "seatall_llm", None)
    if llm is None:
        return ""
    try:
        cfg = {**config, "configurable": {**config["configurable"], "thread_id": thread_key}}
        messages = _prompt({"messages": _messages(thread_key)}, cfg) + [HumanMessage(content=REPLY_NOW)]
        text = _msg_text(llm.invoke(messages)).strip()
        if text:
            agent.update_state({"configurable": {"thread_id": thread_key}}, {"messages": [AIMessage(content=text)]},
                               as_node="agent")
        return text
    except Exception:
        log.warning("could not write a reply for a run that ended silently", exc_info=True)
        return ""


# The tool that carries out each kind of proposal (persistence/confirmations.py) when called after the person's yes:
# each one reads the proposal it made and does exactly that, so no details are passed.
YES_TOOLS = {"book": ("book_reservation", {}), "reschedule": ("set_plan_time", {}), "hand_off": ("hand_off_plan", {"to_name": ""}),
             "cancel_plan": ("cancel_plan", {}), "cancel_booking": ("cancel_booking", {})}
YES_DONE = ('(Their message is their go-ahead to: "{summary}". SeatAll already carried it out before this turn: '
            "{tool} returned {result}. Tell them what happened in your own words (if it asks for a new go-ahead, show "
            "that summary). Don't call {tool} again for it; if their message asks for anything else too, do that.)")


def _carry_out_yes(config: dict, run: dict, user_id: str, chat_id: str):
    """A yes to a summary this person was shown carries it out here, in code, before the model runs: (tool, result,
    summary), or None. The model used to have to call the tool again, and when it called another one instead
    ("yep do it" started a new plan) nothing was booked. The tool still checks everything itself: the same person,
    the same proposal, not expired, organizer only, and their words read as a yes (confirmations.said_yes)."""
    from app.agents import decisions, tools as agent_tools
    from app.persistence import confirmations
    plan = run.get("plan_id")
    if not plan or not (run.get("user_message") or "").strip():
        return None
    try:
        w = confirmations.waiting(plan, user_id, run["started_at"])
        if w is None or w["kind"] not in YES_TOOLS or not confirmations.said_yes(run, w["summary"], plan, user_id):
            return None
        name, args = YES_TOOLS[w["kind"]]
        result = getattr(agent_tools, name).invoke(args, config=config)
    except Exception:
        log.exception("could not carry out the yes (plan=%s)", plan)
        return None
    decisions.log_decision("yes_carried_out", plan_id=plan, conversation_id=chat_id, user_id=user_id,
                           input_summary=run.get("user_message") or "", route=w["kind"],
                           output={"tool": name, "result": _short_json(result, 300)})
    return name, result, w["summary"]


def _short_json(value, limit: int = 1500) -> str:
    text = json.dumps(value, default=str)
    return text if len(text) <= limit else text[:limit] + "…"


def _add_usage(usage: dict, msg) -> None:
    """Add one model call's token counts (Gemini's own, from the reply's usage_metadata) to this run's total.
    Gemini 2.5 also "thinks": those tokens are billed as output but are not in output_tokens, only in the details
    and in total_tokens."""
    usage["model_calls"] += 1
    counts = getattr(msg, "usage_metadata", None) or {}
    if counts:
        usage["counted_calls"] += 1
        usage["input_tokens"] += int(counts.get("input_tokens") or 0)
        usage["cached_input_tokens"] += int((counts.get("input_token_details") or {}).get("cache_read") or 0)
        usage["output_tokens"] += int(counts.get("output_tokens") or 0)
        usage["thinking_tokens"] += int((counts.get("output_token_details") or {}).get("reasoning") or 0)
        usage["total_tokens"] += int(counts.get("total_tokens") or 0)


def _log_usage(run: dict, chat_id: str, user_id: str, message: str, usage: dict, started: float, gave_up: bool) -> None:
    """One decision-log row per agent run with what it cost (S24b2): the "before" number for per-outing
    instructions and tools, and the way to compare routing off and on. Never raises."""
    from app.agents import decisions, routing
    from app.agents.model import model_name
    from app.agents.tools import tools_for
    try:
        routed = run.get("routing") or {}
        decisions.log_decision(
            "usage", plan_id=run.get("plan_id"), conversation_id=chat_id, user_id=user_id, input_summary=message,
            output={**usage, "routing_mode": routing.mode(), "sections": routed.get("sections") or [],
                    "restaurants": routed.get("restaurants", "full"), "tools": len(tools_for(run.get("routing")))},
            route="gave_up" if gave_up else "done", latency_ms=int((time.monotonic() - started) * 1000),
            model=model_name())
    except Exception:
        log.warning("usage: could not log the run (chat=%s)", chat_id, exc_info=True)


def invite_line(names: list[str]) -> str:
    """What SeatAll says when this run invited people from a private chat, written by code, not the model: the model
    used to be told to say it and ended its turn there. Only what is true: the private reply is NOT posted in the
    plan chat (a summary from the plan's data is, _post_to_shared_chat)."""
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"I invited {who}, and you now share a plan chat where you can all carry on."


def _post_to_shared_chat(shared_chat: dict, user_id: str, plan_id: str | None) -> None:
    """Someone was just invited from a private chat: open the shared plan chat with where the plan stands, so the
    people invited can catch up and the conversation can carry on there (the agent's memory is the plan's either way).

    Built from the plan's data only (plan_summary), never from the private conversation or the agent's reply to it:
    what the organizer said in private stays private."""
    from app.agents.plan_summary import handoff_summary
    from app.chat.agent_runner import plan_options_card
    text = handoff_summary(plan_id) if plan_id else None
    if not text:
        return
    card = plan_options_card(plan_id)
    save_message(shared_chat["conversation_id"], user_id, text, sender_type="agent", plan_id=plan_id,
                 card=card, card_type="options" if card else None)


def run_agent(user_id: str, group_id: str, message: str, user_timezone: str = None) -> dict:
    """Non-streaming convenience: run the agent and return the final result dict."""
    final = {"reply": "", "places": []}
    for event_type, payload in run_agent_stream(user_id, group_id, message, user_timezone):
        if event_type == "result":
            final = payload
    return final
