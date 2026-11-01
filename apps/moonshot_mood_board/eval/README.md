# Eval set, round 1 (20 venues x 3 boards)

Goal: measure how well the vibe score agrees with people, before changing the ontology or scoring. Raters: capstone teammates.

## Files

| File | What it is |
|---|---|
| `venues.csv` | 20 Chicago venues: our id, Google **Place ID**, venue type, our guess of the vibe (hidden from raters) |
| `boards.json` | 3 boards (romantic, nightlife, casual): 3 images from `../data/moodboard_images/` plus one sentence each |
| `hard_negatives.csv` | 4 look-alike pairs, the board each is judged on, and the expected winner (hidden from raters) |
| `make_rating_sheets.py` | writes the blank sheets in `sheets/` |
| `sheets/rating_scores.csv` | one row per board x venue (60) to fill in |
| `sheets/rating_pairs.csv`, `sheets/pair_order.json` | the 4 forced choices, and which venue is A or B |
| `sheets/rating_scores_all.csv`, `sheets/rating_pairs_all.csv` | the 4 raters' filled sheets stacked (alberto, anu, beste, minhae; `both` on a pair = abstention) |
| `compare.py` | human truth, rater agreement, Spearman / p@5 / NDCG per board, hard-negative accuracy (`--humans-only` needs no model scores) |
| `experiments.py` | scoring variants vs the human ratings in one process (photos in memory only); `--pools` = small-pool check of centering; `--subset holdout` only once |
| `split.json` | 14 tuning venues and 6 held out (seed 7), same again for round 2 under `round2` (`make_split_round2.py`); tune on the first, look at the second once |

Only Place IDs are stored (Places photo rule, see `../README.md`). Venue names, ratings and photos are never saved; raters see them on Google Maps through the links.

## How a rater rates

1. Look at the board's images and read its sentence (`boards.json`).
2. For each row in `rating_scores.csv`, open the Maps link, look through the venue's photos, and give a **1-5** score for how well the venue fits that board (1 = wrong vibe, 5 = exactly this vibe). Judge the look and feel from the photos, not the food, price or rating.
3. In `rating_pairs.csv`, for each pair open both links and write `a` or `b`: which fits the board better.
4. Each rater works alone and does not look at others' scores. Put your name in the `rater` column.

Raters see no venue names beforehand and no expected vibes; the order is shuffled per board.

## How it is scored (next step)

- Model: score each venue against each board (venue photos fetched live and embedded in memory, never stored).
- Human truth: the mean of the raters' 1-5 scores per board x venue.
- Metrics: precision@5 and NDCG per board, Spearman rank correlation, hard-negative accuracy (pairs where the raters' majority agrees), and rater agreement (to know how noisy the truth is).

## Regenerate

`python make_rating_sheets.py` (rewrites `sheets/`; do not run it after raters have started).
