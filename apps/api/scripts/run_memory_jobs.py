"""Run the memory background jobs by hand (until Cloud Tasks / Scheduler call them: S19).

    python -m scripts.run_memory_jobs signals            # recompute learned signals for everyone
    python -m scripts.run_memory_jobs consolidate <plan_id>   # notes + suggestions from a finished plan
"""

import sys

from app.memory import signals


def main(argv: list[str]) -> int:
    if argv[:1] == ["signals"]:
        done = signals.refresh()
        print(f"signals refreshed for {len(done)} people ({sum(done.values())} signals)")
        return 0
    if argv[:1] == ["consolidate"] and len(argv) == 2:
        from app.memory import consolidation
        print(consolidation.consolidate_plan(argv[1]))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
