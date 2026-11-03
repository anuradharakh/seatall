# Moonshot: Mood Board

Recommend venues by **ambiance**, not only cuisine, price and rating. SeatAll is a UChicago capstone and will not be released to users, but the moonshot is built as if it will ship inside it. A user builds a personal **mood board** (a few inspiration images plus an optional sentence). The system turns it into a **vibe profile**, scores venues against it using their Google Places photos, and ranks them. Inside SeatAll, the top venues become plan options: the group votes and the organizer books, exactly as today.

Status: **experiment.** One notebook works end to end on the mood images. The venue side, evaluation and SeatAll integration are not built. Nothing in `apps/api` or `apps/mobile` uses this yet.

## Decisions (2026-10-16)

| Topic | Decision |
|---|---|
| Who it is for | A capstone project (not released to users), built to fit inside SeatAll. Success = finds places that genuinely match the visual and textual mood board |
| Board | Personal to the user (a profile asset), not per group or plan. A group view is built from members' boards and shown only as a summary ("the group leans cozy"), never one person's board |
| Venue photos | Google Places, **fetched live at scoring time, embedded in memory and discarded** (see "Google Places photos: how we handle them"). Only Place IDs are stored |
| Embeddings | Gemini on Vertex AI, on GCP only. Model currently `gemini-embedding-2` (GA since 2026-04; same vectors as the old `-preview` id, checked 2026-11-01), 768 dims, location `us` (not served from `us-central1`). The model is fixed for now (see risks) |
| Ontology | The 35 dimensions in the notebook are a working start, not final |
| Venue types | Widen beyond restaurants (bars, cafes, lounges, rooftops, live music...). Booking will support more types |
| Ranking | Vibe adds to today's ranking; it does not replace it (see below) |

## How it works today (notebook)

`notebooks/vibe_ontology_experiment.ipynb`, run on Vertex AI Workbench (project `spring-2026-seatall`).

1. **Ontology.** 35 dimensions, each with positive and negative text descriptions.
   - atmosphere (12): cozy, relaxed, intimate, romantic, lively, high_energy, conversational, casual, upscale, playful, low_key, celebratory
   - decor (17): warm_dim_lighting, candlelit, natural_light, neon_lighting, exposed_brick, warm_wood, greenery, minimalist_modern, industrial, vintage_retro, maximalist_eclectic, art_filled, plush_textiles, booth_seating, communal_seating, rooftop_skyline, patio_garden
   - occasion (6): date_night, group_hangout, birthday, casual_drinks, special_occasion, daytime_social
2. **Embeddings.** Text and images in one space (Gemini, 768 dims, L2-normalized).
3. **Contrastive score per dimension.** mean cosine similarity to the positive descriptions minus the mean to the negatives, then a sigmoid (temperature 0.08) gives a 0-1 `relative_score`. This is a heuristic, not a probability.
4. **Vision board.** Average the profiles of the selected images (the standard deviation is kept as a "disagreement" signal), then blend 60% image and 40% text into `user_vibe_score`. Saved as JSON.

Data: `data/moodboard_images/` has 30 curated images (6 groups of 5: artsy, casual, nightlife, outdoor, romantic, upscale). `src/*.py` are empty placeholders for moving the notebook code into modules.

## How SeatAll ranks venues today

- **Search** (`app/agents/tools.py` `search_restaurants`, `app/services/places_service.py`): Google Places text search, 5 results, city fixed to Chicago. The query is built from cuisine, a free-text `vibe` word, "<diet> friendly", and always ends with **"restaurants"**. Photos are not requested.
- **Ranking** (`app/services/consensus.py` `score_and_rank`): a 45-98 score from four factors, weight-normalized over the ones that apply: rating 0.30, dietary 0.30 (only Places' vegetarian flag), cuisine 0.20 (substring match on type and name), budget 0.20. An "avoid" hit multiplies the score by 0.35. Ties break on rating, then review count. There is no ambiance signal, and `vibe` only changes the search text.
- **Options** (`plan_options`): `rank`, `match_score` (0-100), `match_reasons`, and a `snapshot` of the venue. `source` is limited to `google_places` and `luma`.

So vibe would be one more factor next to these, and the "restaurants" suffix and the restaurant-centric search tool must change for venue types to widen.

## Google Places photos: how we handle them (decision 2026-10-16)

For this capstone we use the lowest-risk approach that still uses Places photos:

1. **Fetch live, score, discard.** At scoring time call Places Details for fresh photo names, download 3-5 photos, embed them **in memory**, compute the vibe score, and discard the images. Never write photos, photo references or photo-derived embeddings or captions to disk or git.
2. **Store only the Place ID** (allowed indefinitely).
3. If scores must be kept between runs, keep only `{place_id, scores, model_id}` in a git-ignored local file and delete it when the project ends. This is a grey area; prefer option 1.
4. Request `authorAttributions` with photos, and show attribution if a photo appears in the app.
5. Hard negatives and any demo venues that need persistent images use photos we own or have a license for (our own, Wikimedia / Flickr Creative Commons with the license recorded, partner-supplied).
6. State in the capstone writeup that photos were fetched at run time and not stored.
7. **One exception (2026-11-02, for review by Minhae):** a demo screenshot of the app's own cards in the root `README.md` may show Places photos, with a caption saying they are loaded live from Google Places, belong to their contributors, and are shown for demonstration. Nothing else is stored.

Other sources considered: the Yelp Open Dataset (academic, non-commercial; photos plus Ambience labels, useful to validate the method, but it probably does not cover Chicago and must not feed anything that ships) and structured Places attributes with venue-written text as a photo-free baseline.

## Eval results, round 1 (2026-10-23)

20 venues x 3 boards, 3 raters (Alberto, Beste, Minhae). Venue vector = mean of 3 live-fetched photos; scores from `eval/score_venues.py`, compared with `eval/compare.py`. Spearman vs the mean human score:

| Board | Rater agreement | `profile_match` | `direct_cosine` |
|---|---|---|---|
| romantic | 0.69 | 0.39 | 0.67 |
| nightlife | 0.74 | 0.48 | 0.35 |
| casual | 0.51 | 0.78 | 0.19 |

Hard negatives: `profile_match` 4/4, `direct_cosine` 3/4 (4 pairs; raters' majority is the truth, a "both" answer is an abstention).

Two experiments, both **negative** (14 tuning venues, 6 held out in `eval/split.json`, seed 7):

- **Formula:** cosine on raw profiles, board-emphasized dimensions only, and venue-pool-normalized variants of `profile_match` did not beat Pearson (mean Spearman 0.61).
- **Ontology:** five new dimensions (`dance_floor_or_stage`, `crowded_standing_room`, `private_secluded`, `formal_dining`, `loud_music_scene`) moved the mean by at most 0.03 on the tuning set, hurt casual when combined, and did not help the holdout.

Reading: with 14 venues a Spearman difference under about 0.2 is noise, and neither the formula nor the ontology looks like the main limit. Next candidates: more venues (about 40, at least 10 nightlife-style) and more boards, then photo selection (5 photos, skip food-only photos). The ontology file was not changed.

## Eval results, round 2 and centering (2026-11-01)

40 venues x 5 boards (adds upscale and outdoor), 4 raters (Alberto, Anu, Beste, Minhae), 5 photos per venue, `gemini-embedding-2`. Spearman vs the mean human score:

| Board | Rater agreement | `profile_match` | `direct_cosine` | `centered_cosine` |
|---|---|---|---|---|
| romantic | 0.65 | 0.57 | 0.64 | **0.75** |
| nightlife | 0.65 | 0.68 | 0.57 | 0.68 |
| casual | 0.47 | 0.70 | 0.29 | 0.66 |
| upscale | 0.86 | 0.81 | 0.84 | 0.83 |
| outdoor | 0.75 | 0.48 | 0.71 | **0.77** |
| **mean** | 0.68 | 0.65 | 0.61 | **0.74** |

Hard negatives: `centered_cosine` 3/4, the others 2/4.

`centered_cosine` subtracts a fixed reference (the mean vector of a set of venues) from the board and the venue before the cosine, which removes the "this is a restaurant photo" component all venues share. Findings (experiments in `eval/experiments.py`, which keeps photo vectors in memory only):

- **Tuning set (28 venues), then the holdout once (12 venues):** pool-centered cosine with 5 photos took the holdout mean Spearman from 0.51-0.54 (old scores, 3 photos) to 0.76. Human ceiling (one rater vs the mean of the others): 0.72 tuning, 0.86 holdout. The holdout is now used up; further tuning needs new venues.
- **Small pools (random pools of 5, 8, 12 venues, 300 trials):** a fixed reference beats pool centering and no centering at every size (0.65, 0.68, 0.70 vs 0.59, 0.63, 0.67 and 0.55, 0.56, 0.59), so scores do not depend on what else the search returned.
- **Did not help (tuning set):** dropping food photos, mean of the best two photos, image-only or text-heavy boards. Blending `profile_match` with `direct_cosine` helped a little (0.67).
- **Not best everywhere:** casual and upscale are close to or below `profile_match` / `direct_cosine`; casual is also where raters disagree most. 12 venues per board is a noisy holdout.
- **Embedding model:** `gemini-embedding-2` (GA) returns the same vectors as the preview id (cosine 1.0); the GA id is not served from `us-central1`, so embeddings use `us`.

In the eval each venue is centered on the mean of the other venues in the run. In the app the reference would be a fixed list of Place IDs (`src/reference.py`: fetched live, averaged in memory, never stored); that list still has to be chosen to resemble the venues being ranked.

## The board's text, and the final board vector (2026-11-01)

The board vector is 60% the mean of the picked images plus 40% the text, both embedded into one space. Ablation with the final method (centered cosine, 5 photos, 40 venues x 5 boards; `eval/experiments.py --text`; the weights were not tuned on the holdout). Mean Spearman over the 5 boards:

| Board text | all 40 | tune | holdout |
|---|---|---|---|
| our full sentence, 60/40 (current) | **0.74** | 0.70 | 0.77 |
| short keywords ("candlelit, intimate, warm low light, wine"), 60/40 | 0.72 | 0.70 | 0.75 |
| no text (images only) | 0.67 | 0.64 | 0.69 |
| text only, no images | 0.65 | 0.60 | 0.71 |
| keywords only, no images | 0.61 | 0.59 | 0.61 |
| image/text weight 80/20, 40/60, 20/80 | 0.71, 0.71, 0.68 | | |
| the **wrong** board's sentence (control) | 0.26 | 0.20 | 0.37 |

Decisions:
- **Keep 60/40.** The curve is flat from 80/20 to 40/60 (differences of 0.03 are noise on 40 venues), and 60/40 is at or near the top.
- **Short keywords work** almost as well as full sentences, so the app's optional box (up to 200 characters) is fine; no need to ask for sentences.
- **No text is acceptable:** the images alone score 0.67, still above the old scores (0.61-0.65), but weaker on nightlife (0.46 vs 0.68) and upscale (0.72 vs 0.83) than with text. `scoring.board_embedding` with no text embedding uses the images at full weight. A nudge to add a few words is worth having.
- **Text-only moods are not built:** text alone gets 0.65 but keywords alone are unstable (romantic 0.29), and images add about 0.09.
- **The text steers strongly:** text that contradicts the pictures wrecks the ranking (control: 0.26, casual -0.27). A mood whose text mixes vibes simply gets the blend; the app should show people that their words shape the match.

Caveats: 5 boards, 40 venues, the keyword versions were written by us (not real users), and the app's 10 bundled pictures are not the eval images.

## What is unfinished or unclear

- **No venue side.** No venue photos, no venue embeddings, no user-to-venue score. This is the core missing piece. `VENUE_CATEGORIES` in the notebook is unused.
- **Scoring is unvalidated.** Margins are small (about 0.05-0.08), so scores crowd into 0.6-0.8. Temperature and the 60/40 weights are guesses. Some dimensions overlap (relaxed / low_key / casual, lively / high_energy) and some negatives are weak ("no candlelight").
- **Venue category is missing from the ontology**, so results can fixate on "bar" instead of what the user wants overall.
- **Embedding model.** `gemini-embedding-2` is GA, so the preview-retirement risk is gone; a future model change would still invalidate every stored vector, so pin the exact model id with each stored vector. An older Vertex model, `multimodalembedding@001`, exists but was not tested.
- **Google Places terms.** Only the Place ID may be stored; other Places content (including photos) must not be cached, and photo references expire. Whether embeddings or captions derived from photos count as prohibited derived content is unconfirmed (I have not found the clause; this is not a legal determination). We handle it as described in the next section.
- **Dependency clash.** The notebook used `google-genai` 2.x; `apps/api` pins versions that want `<2.0` (`langchain-google-genai`, `google-cloud-aiplatform`).
- **Board UX**: how users pick images (the fixed 30? search?), how many, and who curates. The 30 mood images were downloaded from Google Images, so they are not license-free; fine for the experiment, replace with images we have rights to before any wider sharing.
- **Cost and latency** per venue photo embedding or caption.
- **Housekeeping**: hard-coded project id and paths in the notebook, pickles written to the working directory, stored notebook outputs.

## Next steps (proposed order)

1. **Evaluation set first.** Without it we cannot tell whether any change helps.
   - Pick about 40-60 Chicago venues across types. Collect a few reviews and the ontology definitions; venue photos are fetched live (see above), not stored.
   - Have several people rank venues for a handful of sample boards. Record inter-rater agreement.
   - Metrics: precision@k and NDCG or rank correlation of model score vs human rank.
   - **Hard negatives:** deliberately confusable pairs (a dim, noisy club vs a dim, quiet wine bar; bright cafe vs bright sports bar). Check the model separates them.
2. **Baseline.** Score the eval venues with the current notebook method and record the numbers.
3. **Improve one thing at a time, measured on the eval set:**
   - Ontology: add a **venue category** facet (use Places' structured `primaryType` and `types` as filters or features, not embeddings), fix overlapping dimensions, rewrite weak negatives.
   - **Vision model captions:** have a Gemini model caption each venue photo, embed the caption, and compare image-only vs caption-only vs both. Captions also give readable `match_reasons`.
   - Tune temperature and weights.
4. **Final scoring shape.** Atmosphere, decor and occasion from the vibe match. `user_preference` from the user's profile. `logistics` (price, hours, party size, reservable, distance) from the chat and plan. Keep logistics as filters and existing factors, and keep vibe a separate term, then tune weights on the eval set.
5. **Modularize** into `src/` (`config.py`, `ontology.py`, `embeddings.py`, `scoring.py`), env-driven config, cache in `cache/` (git-ignored), no hard-coded project.
6. **Integrate into SeatAll** (scoring at request time per the Places photo rule, not a stored vector table) as its own rollout step (plan first, then code, tests, Anu's approval): board storage (Postgres, pgvector), widen the search tool and drop the "restaurants" suffix, request photos, add the vibe factor and reasons to `plan_options`, show reasons on venue cards, update `docs/`.
7. **Board UI** in `apps/mobile`: image picker plus text box.

## Open questions

- How many images does a user pick, and where do they come from beyond the 30 curated ones?
- Which venue types does the booking service support first (needs Alberto)?
- Where should a user's board live in the data model (Anu owns the data model and memory)?
- What counts as success: a target for precision@k or human agreement?
