# Moonshot Mood Board: context for Claude Code

Experiment inside SeatAll (read `README.md` here first): recommend venues by ambiance from a user's personal mood board (images plus text), using Gemini embeddings on Vertex AI and Google Places photos. SeatAll is a capstone and will not be released, but build it to fit inside SeatAll. Owner: Minhae. The root `CLAUDE.md` working agreement applies here too.

## Rules

- **Plan before code**, small steps. Show the diff and test results, then wait for an explicit "approved, commit". Never push, never change GCP.
- **Do not edit `apps/api` or `apps/mobile` from this folder's work** until an integration step has been planned and approved. Integration is a separate rollout step.
- **Measure before changing.** Every scoring or ontology change is judged on the human-labeled eval set (precision@k, NDCG or rank correlation, plus hard negatives), not by eyeballing results.
- **GCP only** for models: Gemini on Vertex AI. The embedding model is fixed for now (`gemini-embedding-2`, GA, 768 dims; served from the `us` location, not `us-central1`). Store the model id with every saved vector.
- **Secrets:** never print or commit keys. The notebook's Secret Manager read is dev-only; new code takes config from the environment.
- **Google Places photos (decision 2026-10-16):** fetch live at scoring time, embed in memory, discard. Never persist photos, photo references or photo-derived embeddings or captions (disk, git, database). Store only Place IDs. Request `authorAttributions`. Anything that must persist uses images we own or have a license for. Exception (2026-11-02): the root `README.md` has one demo screenshot of the app's cards with photos and a caption. Details in `README.md`.
- Cached embeddings of our own text (ontology) and our own mood images go in `cache/` (git-ignored, `*.pkl` too). Never cache anything derived from Google Places photos. Don't commit pickles or large generated files. Clear notebook outputs before committing.
- Conventional Commits with scope `moonshot` (e.g. `feat(moonshot): venue photo captions`), body explains why.

## Layout

```
notebooks/vibe_ontology_experiment.ipynb   the original experiment
data/moodboard_images/                      30 curated images, 6 groups x 5
src/                                        config, ontology (35 dims), embeddings (Vertex), scoring (pure numpy), places (live photo fetch)
eval/                                       eval set round 1 (see eval/README.md); score_venues.py writes git-ignored eval/results/
tests/                                      unit tests for the scoring maths
cache/                                      git-ignored: embeddings of our own text and mood images only
.venv/                                      own venv (google-genai 2.x clashes with apps/api): python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Commands (from this folder): `.venv/bin/python -m pytest tests`, `.venv/bin/python -m eval.score_venues [--venues v01,v05] [--fetch-only]`. Scoring needs `gcloud auth application-default login` and `GCP_PROJECT_ID`, `GCP_LOCATION`, `GOOGLE_PLACES_API_KEY` in `apps/api/.env`.

## Where it meets SeatAll (read-only for now)

- Search: `apps/api/app/services/places_service.py`, `search_restaurants` in `app/agents/tools.py` (appends "restaurants", no photos requested).
- Ranking: `apps/api/app/services/consensus.py` (`score_and_rank`: rating, dietary, cuisine, budget).
- Options: `plan_options` in `apps/api/app/db/models/plans.py` (`match_score`, `match_reasons`, `snapshot`).
- Docs: `docs/DATA_MODEL.md`, `docs/MEMORY.md` (pgvector and privacy rules: the group sees summaries, never one person's details).

## Status

Eval set rounds 1 and 2 committed (40 venues x 5 boards, 4 raters; ratings stacked in `eval/sheets/**/rating_scores_all.csv`). Scores: `profile_match`, `direct_cosine`, and `centered_cosine` (cosine after subtracting a fixed venue reference; mean Spearman 0.74 vs 0.65 / 0.61, holdout used once; details in `README.md`). Venue vector = mean of 5 live-fetched Places photos; embedding model `gemini-embedding-2` in `us`. Board = 0.6 images + 0.4 text (kept after a text ablation: keywords work, no text is OK at 0.67, wrong text breaks it). Holdout is used up: new tuning needs new venues. Next: choose the reference venue list, then the UX frames; integration into SeatAll is a separate approved step.
