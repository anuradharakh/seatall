# Events ranking eval

How well SeatAll ranks events for a group, measured the way the mood board was (`apps/moonshot_mood_board/eval/`):
people agree on pairs where one event is clearly right and a look-alike is clearly wrong, and we count how often the
ranking agrees with them. Script: `apps/api/scripts/eval_events.py`. Run with `make eval-events`.

## The two results

| Result | Question it answers | Floor |
|---|---|---|
| **Pairwise accuracy** | Of the agreed pairs, how often is the right event ranked above the wrong one? | random = 50% |
| **Top-3 leak rate** | In what share of queries does an event agreed to be wrong reach the top 3? | lower is better |

Pairwise accuracy is checked twice:
- **Meaning:** the mood's similarity alone, with no weights.
- **Ranking:** the app's final order (meaning + soon + confidence + free).

A pair that passes on meaning but fails on the ranking was broken by the weights. Every result prints a 95% interval;
with about 40 pairs that is roughly ±12 points, so a smaller difference is noise.

The top 3 is what the search lists first: the chat's list and the pool Home picks from. Home then re-sorts its top 8
by who's free (`curated.picks`); that step is not measured yet.

## Files

| File | What it is | In git |
|---|---|---|
| `queries.json` | Who the events are for: the demo groups' top interests and single interests, as outing keys | yes |
| `snapshot.json` | The frozen events, their embeddings, "today", and each query's mood embedded | no (local) |
| `pairs_candidates.csv` | Suggested pairs to review | no (local) |
| `pairs.csv` | The agreed pairs: `pair_id, query_id, type, winner_id, winner_title, loser_id, loser_title, note` | to decide |
| `bad.csv` | Optional: more events agreed to be wrong for a query (`query_id, event_id, title, why`), for the leak rate | to decide |

Pair losers count as "wrong" for the leak rate automatically. Hand-written pairs get ids starting with `h`, so
`accept` keeps them when it rewrites `pairs.csv`.

## Steps

1. `make eval-events ARGS=snapshot` freezes the events table and embeds the moods (needs the local database and
   `gcloud auth application-default login`). After this, every step is offline and free.
2. `make eval-events ARGS=suggest` writes `pairs_candidates.csv`.
   - Each event that looks wrong (work words, an off-interest exhibit, an off-interest free event) is paired with the
     right-looking event **closest to it in meaning**, whichever ranks higher today. Pairs are not picked by where the
     ranking fails, which would make it look worse than it is.
3. **Review (two people):** set `keep` to `y`, `flip` (the other event is the right one), or leave it blank to drop.
   - Drop any pair you argue about: only obvious pairs belong here.
   - Fix `type` if needed: `work_vs_fun`, `long_run`, `free_trap`, `wrong_category`, `same_words`, `bad_timing`.
   - Add your own pairs as `h1`, `h2`… in `pairs.csv`.
4. `make eval-events ARGS=accept` writes the kept rows to `pairs.csv`.
5. `make eval-events` scores five variants:

| Variant | What changes |
|---|---|
| `current` | Home's search since 2026-11-18: each interest the people picked (`picked`, else `outings`) matched on its own, events nearest an outing nobody picked pushed down (`events_search._by_interest`; the outing vectors are the snapshot's `outings`) |
| `names` | The interests' names as one mood (`curated._mood`): Home's from 2026-11-17, now its fallback |
| `examples` | The mood before 2026-11-17: each interest's example words joined |
| `no_mood` | No meaning: soon, confidence, free |
| `random` | 200 shuffles, averaged |

`--pairs <file>` scores another pairs file (for example the unreviewed candidates, as a smoke run).

## Notes

- **Queries:** Veg Friends is left out because its top four interests are the same as SeatAll Team's, so its pairs
  would be copies. `meetups` is the control: there, the meetup is the right answer, so a ranking that just buries every
  work event fails it.
- **Changes measured here (2026-11-17), on the 65 pairs:** with a mood, soon was cut from 0.10 to 0.03, confidence
  from 0.12 to 0.05 and free from 0.08 to 0 (`events_search.MOOD_WEIGHTS`), and Home's mood became the interests' names.
  Right above wrong went 37% -> 71% and wrong events in the top 3 went 8 -> 3 of 10 queries (`no_free_bonus` now
  matches `current`). The example-words text sat about as close to a
  networking meetup as to a concert. The pairs were reviewed by one person and tuned on, so expect the hold-out number
  to be lower.
- **2026-11-18, the same 65 pairs and snapshot:** matching each interest on its own, with events nearest an outing
  nobody picked pushed down, went 71% -> 79% and 3 -> 1 of 10 queries leaking (the meetups control still passes).
- **Out of the snapshot:** with the snapshot frozen, a later ingest changes nothing. Take a new snapshot (and review
  new pairs) only on purpose.
