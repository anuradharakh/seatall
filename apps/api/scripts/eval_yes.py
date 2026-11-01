"""Measure the booking yes check on the labelled set (S24c): evals/yes_cases.jsonl through the rules and real Jev.

    make eval-yes                     # every case, 3 repeats
    make eval-yes ARGS="--repeats 1"

Each case is the summary SeatAll showed and the person's reply, with whether it is a yes to exactly that. The
path a reply takes is reported: the rules' plain yes, a hard no (Jev never asked), or Jev's probability. A false
yes (something booked nobody agreed to) is the mistake that matters; for each threshold the report counts both
kinds. Needs JEV_API; costs one Jev call per case that reaches Jev, per repeat.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASES = Path(__file__).resolve().parents[1] / "evals" / "yes_cases.jsonl"
THRESHOLDS = (0.6, 0.7, 0.8, 0.85, 0.9, 0.95)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args()
    from app.env import load_env
    load_env()
    from app.chat import yes_gate
    from app.chat.reply_classifier import JevClassifier
    from app.persistence.confirmations import is_affirmative
    jev = JevClassifier()
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows, ms = [], []
    for c in cases:
        if is_affirmative(c["reply"]):
            rows.append((c, "rules", [1.0]))
        elif not yes_gate.could_be_yes(c["reply"]):
            rows.append((c, "hard no", [0.0]))
        else:
            ps = []
            for _ in range(args.repeats):
                t = time.perf_counter()
                p, _model = jev.noul({"seatall_asked": c["summary"], "person_replied": c["reply"]}, yes_gate.QUESTION)
                ms.append((time.perf_counter() - t) * 1000)
                ps.append(p)
            rows.append((c, "jev", ps))
    print(f"{'id':5} {'expect':6} {'path':8} p (each repeat)   reply")
    for c, path, ps in rows:
        print(f"{c['id']:5} {str(c['expect']):6} {path:8} {' '.join(f'{p:.2f}' for p in ps):17} {c['reply']}")
    print("\nthreshold  false yes  false no  (over every repeat; rules and hard no's count once per repeat)")
    for th in THRESHOLDS:
        fy = sum(sum(p >= th for p in ps) * (args.repeats if len(ps) == 1 else 1) for c, _, ps in rows if not c["expect"])
        fn = sum(sum(p < th for p in ps) * (args.repeats if len(ps) == 1 else 1) for c, _, ps in rows if c["expect"])
        print(f"  {th:<8} {fy:9} {fn:9}")
    if ms:
        print(f"\nJev calls: {len(ms)}, median {statistics.median(ms):.0f} ms, max {max(ms):.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
