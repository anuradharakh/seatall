"""Stop the agent repeating the same tool call in one turn.

The model can get stuck: in the evals it called set_plan_time 8 times in one turn with the same details, got the
same answer each time, and never replied (the turn ended on the step cap's "That took more steps…"). A model that
reasons does not always notice it is repeating itself, so code does:

  - a call runs, however often it was made, while its answer keeps changing (a plan can change between two calls
    of one turn: get_plan_status after a vote);
  - the second identical answer to the same call (same tool, same details) says so, and that nothing more is to
    be gained by calling it;
  - the next identical call does not run: it returns `not_run`, and the runner ends the turn there with one
    tool-free reply (runner._write_reply), instead of letting the model spend the rest of the step cap.

"Identical" leaves out what changes on every call without meaning anything (times, the guard's own marks). The
history lives in the run's state (context.run_state), so it is per turn; the runner starts it afresh for each pass
(start), including the extra pass a reply with an unbacked claim gets; a tool called outside an agent run is never
guarded. The step cap (SEATALL_MAX_TOOL_CALLS) stays as the last backstop.
"""

import json
import logging
import threading

log = logging.getLogger(__name__)

KEY = "repeat_calls"                       # in the run state: {call key: [answer fingerprints]}
ANSWERS_BEFORE_STOP = 2                    # identical answers to the same call before the next one is not run
_IGNORED = {"repeated", "repeat_note", "not_run", "expires_in_minutes"}
_lock = threading.Lock()                   # tools called together in one round may run at the same time

REPEAT_NOTE = ("Same call, same details and the same answer as before in this turn: calling it again changes "
               "nothing. Reply now with what you have.")
NOT_RUN = ("Not run: this exact call already gave the same answer twice in this turn. Don't call it again; reply "
           "to the person now with what you have.")


def _ignored(name: str) -> bool:
    return name in _IGNORED or name.endswith("_at")


def _strip(value):
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if not _ignored(str(k))}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _dump(value) -> str:
    return json.dumps(_strip(value), sort_keys=True, default=str)


def call_key(tool_name: str, kwargs: dict) -> str:
    """The tool and the details the model passed (the injected config is not a detail)."""
    return tool_name + ":" + _dump({k: v for k, v in kwargs.items() if k != "config"})


def _history(run: dict, key: str) -> list:
    return run[KEY].setdefault(key, [])


def _run(kwargs: dict) -> dict | None:
    """This turn's shared state when the runner turned the guard on for it (start); None otherwise: a tool called
    outside an agent run (tests, scripts) is never guarded."""
    config = kwargs.get("config") or {}
    run = (config.get("configurable") or {}).get("run")
    return run if isinstance(run, dict) and isinstance(run.get(KEY), dict) else None


def before(tool_name: str, kwargs: dict) -> dict | None:
    """None: run the call. Otherwise the result to return instead (the call is not run)."""
    run = _run(kwargs)
    if run is None:
        return None
    key = call_key(tool_name, kwargs)
    with _lock:
        answers = list(_history(run, key))
    recent = answers[-ANSWERS_BEFORE_STOP:]
    if len(recent) < ANSWERS_BEFORE_STOP or len(set(recent)) != 1:
        return None
    _log(tool_name, kwargs, len(answers))
    return {"done": False, "not_run": True, "repeated": True, "message": NOT_RUN}


def after(tool_name: str, kwargs: dict, result):
    """Record the answer; a repeat of the previous identical answer is marked so the model sees it."""
    run = _run(kwargs)
    if run is None:
        return result
    fingerprint = _dump(result)
    with _lock:
        answers = _history(run, call_key(tool_name, kwargs))
        same_as_last = bool(answers) and answers[-1] == fingerprint
        answers.append(fingerprint)
    if same_as_last and isinstance(result, dict):
        return {**result, "repeated": True, "repeat_note": REPEAT_NOTE}
    return result


def start(run: dict) -> None:
    """Turn the guard on for this pass of a turn, with no calls remembered (the runner calls it before each pass)."""
    run[KEY] = {}


def stopped(result) -> bool:
    """Whether a tool result is the guard's 'not run'."""
    return isinstance(result, dict) and result.get("not_run") is True


def _log(tool_name: str, kwargs: dict, calls: int) -> None:
    log.info("repeat guard: %s not run after %d identical calls", tool_name, calls)
    try:
        from app.agents import decisions
        from app.agents.context import current_ids
        config = kwargs.get("config")
        user_id, chat_id = current_ids(config)
        details = {k: v for k, v in kwargs.items() if k != "config"}
        decisions.log_decision("repeat_guard", plan_id=(_run(kwargs) or {}).get("plan_id"), conversation_id=chat_id,
                               user_id=user_id, input_summary=f"{tool_name} {_dump(details)}",
                               output={"tool": tool_name, "identical_calls": calls, "not_run": True})
    except Exception:                      # the log must never break the turn
        log.warning("repeat guard: could not log the decision", exc_info=True)
