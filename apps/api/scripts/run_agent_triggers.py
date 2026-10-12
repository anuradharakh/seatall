"""Run the event-driven nudges by hand or in a loop (until Cloud Scheduler calls them: S19).

    python -m scripts.run_agent_triggers once                  # one pass over every open group plan
    python -m scripts.run_agent_triggers loop [seconds]        # a pass every 30 s (or `seconds`) until Ctrl-C
    ... --advance-hours N                                      # pretend N hours have passed (demos)
"""

import sys
import time
from datetime import timedelta

from app.agents import triggers
from app.services import clock


def _pass() -> None:
    for done in triggers.scan():
        print(f"[{done['kind']}] plan {done['plan_id']} ({done['model']}): {done['text']}")


def main(argv: list[str]) -> int:
    if "--advance-hours" in argv:
        i = argv.index("--advance-hours")
        clock.advance(timedelta(hours=float(argv[i + 1])))
        argv = argv[:i] + argv[i + 2:]
    if argv[:1] == ["once"]:
        _pass()
        return 0
    if argv[:1] == ["loop"]:
        every = float(argv[1]) if len(argv) > 1 else 30.0
        try:
            while True:
                _pass()
                time.sleep(every)
        except KeyboardInterrupt:
            return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
