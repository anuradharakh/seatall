# Moonshot Mood Board: context for Claude Code

Experiment inside SeatAll (read `README.md` here first): recommend venues by ambiance from a user's personal mood board (images plus text), using Gemini embeddings on Vertex AI and Google Places photos. SeatAll is a capstone and will not be released, but build it to fit inside SeatAll. Owner: Minhae. The root `CLAUDE.md` working agreement applies here too.

## Rules

- **Plan before code**, small steps. Show the diff and test results, then wait for an explicit "approved, commit". Never push, never change GCP.
- **Do not edit `apps/api` or `apps/mobile` from this folder's work** until an integration step has been planned and approved. Integration is a separate rollout step.
- **Measure before changing.** Every scoring or ontology change is judged on the human-labeled eval set (precision@k, NDCG or rank correlation, plus hard negatives), not by eyeballing results.
- **GCP only** for models: Gemini on Vertex AI. The embedding model is fixed for now (`gemini-embedding-2-preview`, 768 dims). Store the model id with every saved vector.
- **Secrets:** never print or commit keys. The notebook's Secret Manager read is dev-only; new code takes config from the environment.
- **Google Places photos (decision 2026-10-16):** fetch live at scoring time, embed in memory, discard. Never persist photos, photo references or photo-derived embeddings or captions (disk, git, database). Store only Place IDs. Request `authorAttributions`. Anything that must persist uses images we own or have a license for. Details in `README.md`.
- Cached embeddings of our own text (ontology) and our own mood images go in `cache/` (git-ignored, `*.pkl` too). Never cache anything derived from Google Places photos. Don't commit pickles or large generated files. Clear notebook outputs before committing.
- Conventional Commits with scope `moonshot` (e.g. `feat(moonshot): venue photo captions`), body explains why.

## Layout

```
notebooks/vibe_ontology_experiment.ipynb   the working experiment (ontology, scoring, vision board)
data/moodboard_images/                      30 curated images, 6 groups x 5
src/                                        config, ontology, embeddings, scoring: empty, to be filled from the notebook
cache/                                      git-ignored embeddings
```

## Where it meets SeatAll (read-only for now)

- Search: `apps/api/app/services/places_service.py`, `search_restaurants` in `app/agents/tools.py` (appends "restaurants", no photos requested).
- Ranking: `apps/api/app/services/consensus.py` (`score_and_rank`: rating, dietary, cuisine, budget).
- Options: `plan_options` in `apps/api/app/db/models/plans.py` (`match_score`, `match_reasons`, `snapshot`).
- Docs: `docs/DATA_MODEL.md`, `docs/MEMORY.md` (pgvector and privacy rules: the group sees summaries, never one person's details).

## Status

Experiment only. Venue-side scoring, eval set, modules in `src/` and SeatAll integration are not built. Next: build the eval set (see README "Next steps").
