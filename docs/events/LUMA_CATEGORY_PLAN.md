# Luma categories: plan

**Status:** plan written 2026-11-02 (Alberto). **L0 + L1 built** (branch `feature/luma-categories`, not committed yet); L2 not started. Two steps, one local commit each, each stops for "approved, commit".

## The problem

The first live Luma run (2026-11-02, local) landed 210 rows in `events.luma_events`, and 152 were compiled into `seatall_events`. Many have the wrong category, and many are work events that the scope filter should have dropped:

| Event | Got | Should be |
|---|---|---|
| The Trust Gap: An Evening of Conversation and Community | music | dropped (a talk) |
| Kellogg VC, Founder, and Operator Fall Alumni Happy Hour | sports | dropped (professional networking) |
| 5th Annual Turkey Trot | food_drink | sports |
| Finance Leaders Dinner, Hosted by Taxwire | arts_culture | dropped |
| Dinner & Dialogue with Confido Health | sports | dropped |

This matters because the category is used in three places:

- **The agent's search filters on it exactly** (`events_search.py`, `e.category = ANY(:cats)`). "Find live music" returns talks, and a real show with the wrong label is never found.
- **The event card's tile comes from it** (`EventCard.tsx`).
- **The scope filter drops `other`** (`scope.py`), and that is how tech and wellness events are meant to be kept out.

## Why it happens

`LumaAdapter.normalize` (`app/sources/luma/__init__.py`) sets the category from the search queries that found the event. Luma returns no category of its own.

1. **The alphabetical order decides.** `queries` is sorted, and the first query with a mapping wins. An event found by `run club` and `tech` becomes `sports` instead of `other`, so it passes the scope filter. Here, 33 compiled events were found by `tech` or `wellness` at least once.
2. **Luma's search is loose.** `art` found 30 events, the most of any query. Most are panels, founder meetups and lectures.
3. **Work events have no query of their own.** Dinners and happy hours for founders, VCs or a profession come back from the `food` and `run club` searches too. At least 22 compiled events have a clear work word in the title or hosts: AI, founders, VC, alumni, panel, oncology, fintech, and similar.
4. **Small mismatches:**
   - `run club` maps to `sports`, but run clubs are `social` since E8b (`_CATEGORY_WORDS` already says so).
   - `map_category` matches parts of words: "art" is in "st**art**up" and "p**art**y", and "game" is in "endgame".

## L0. A labelled set (before either step)

We need a check for whether a fix helps.

- Hand-label about 60 of the current Luma events: right category, or `drop`. Include the five above, the 22 work events, and some correct ones.
- Store them as public event data only (title, hosts, calendar name, venue, queries, label) in `tests/fixtures/luma_category_labels.json`.
- Add a small report: `python -m app.category_report` prints the share right per category, how many work events got through, and how many good events were dropped. No network calls.

This goes in the same commit as L1.

## L1. Rules (free, offline, small)

1. **A work query decides.** If any query that found the event maps to `other` (`tech`, `wellness`), the event is `other` and gets dropped. This replaces "first query in alphabetical order".
2. **Work words in `scope.py`.** Extend `EXCLUDE` with: founders, VC, venture, investors, operators, executives, leaders/leadership, alumni, panel, B2B, SaaS, fintech, startup, pitch, demo day, AI (whole word), chamber of commerce, and "dinner/lunch in" + a profession (oncology, finance). Match on title, venue **and summary** (the summary holds "Hosted by …", so the hosts count).
   - This applies to every source, not only Luma. Run `make compile` before and after, and list each event it would drop from the other sources too.
3. **The title breaks ties.** When the queries disagree (for example `food` + `run club`), use `map_category(title)` if it names one of them. Otherwise take the query that found the event most specifically, in a fixed order (food, wine, comedy, live music, film, art, dance party, run club), not the alphabet.
4. **Fix the small mismatches.**
   - `run club` maps to `social`.
   - `map_category` matches whole words (`\b…\b`), so "startup" is no longer art. It is shared by every source, so the same before/after compile diff covers it.
5. **Tests** in `tests/test_luma_adapter.py` and `tests/test_scope.py`: the five events above, the run club + tech case, and "startup" not being art.

**How to check it:** `make compile` on the 210 rows already stored, with no Luma calls. Then compare categories and drops before and after, and run the L0 report. Expected result: 30 to 50 of the 152 dropped, mostly work events, and the rest of the labels mostly right.

**Docs in the same commit:**
- `app/sources/luma/README.md`: how a category is chosen.
- `docs/events/DESIGN.md` §1b: the new work words.
- A row in `EVENTS_IMPLEMENTATION_PLAN.md` §7.

## L2. A model labels each Luma event (more accurate, small cost)

Only if L1 leaves too many wrong labels in the L0 report.

- **What it reads:** title, hosts, Luma calendar name, venue, price, and the queries that found it. There is no description, because Luma's search doesn't return one.
- **What it returns:** one of our categories, or `other` for work, classes and anything not for a group of friends. JSON only, checked against the `Category` list. Anything else counts as no answer.
- **Model:** a Gemini Flash model on Vertex AI, set by `EVENTS_CLASSIFY_MODEL`. It uses the same sign-in as `app/embed.py` (`gcloud auth application-default login`), so there is no new key. Calls are batches of 25 events, so about 6 to 10 calls a month cover the current ~200 rows.
- **When it runs:** a new step `python -m app.classify` (`make classify`), like `make embed`. It labels only rows that have no label yet, or whose input or prompt has changed. Ingest runs it after landing. If it fails, the run still finishes and logs the failure.
- **Where the label is kept:** a new column `luma_events.model_category`, plus `model_category_hash` (input + prompt version), in migration `0009`. The compile reads the column next to `raw` and passes it to `normalize`. `normalize` stays pure and uses the label when there is one. Without one, it falls back to the L1 rules.
- **Guards:** a monthly call cap, like Grok's spend cap (`ingest_runs` records the calls). The prompt is a file kept with the code, and the prompt version is part of the hash.
- **Tests:** a fake model client (a right label, a made-up category, a timeout). The compile uses the label when present and the rules without one. Migration up and down.
- **How to check it:** the L0 report on the L1 rules versus the model labels. Keep L2 only if it is clearly better. The labelled set then becomes the model's eval set.

Later, if it works, the same step could label Choose Chicago events too. Grok already returns a category.

## Notes

- A changed category changes the embedded text (`embed.event_text` includes it), so `make embed` re-embeds the events that changed. This costs a few cents.
- Teammates get the fix through git and the new categories through `make compile`. The 210 Luma rows themselves travel as a dump (see `TESTING.md`), not through git.
- Nothing here touches GCP. L2 calls Vertex AI with the existing local sign-in, as the embeddings already do.

## Result of L0 + L1 (2026-11-02)

Built as planned, with three changes found while labelling the data:

- **Only `tech` drops an event outright.** `wellness` also found a 5K, a brunch and a party, so it now names no category instead of
  meaning `other`. Breathwork and yoga found only by `wellness` still end up `other` (no title words, no other query).
- **The title comes first, not only as a tie-break.** The title's words decide whenever they name a category; the queries are the fallback.
- **Hosts and the Luma calendar are checked only for Luma** (in `luma_category`), not added to `scope.py`'s summary check: other sources put
  their own descriptions in `summary` (Choose Chicago), and a description mentioning a panel or a workshop would have dropped real events.

Labelled set: 72 events (39 work, 33 good; the labels are a first draft by Claude, to be reviewed by Alberto).

| | Old rule | L1 |
|---|---|---|
| Right | 19 (26%) | 56 (78%) |
| Work events kept | 37 of 39 | 9 of 39 |
| Good events dropped | 0 | 2 (LAN JAM, Run Club - Chicago Sports Tech: both found by `tech`) |
| Good events, wrong category | 16 | 5 |

On the local data (`make compile`, no Luma calls): Luma 152 -> 98 compiled events; Choose Chicago 67 -> 67, no category changed.
SeatGeek was not checked (its key needs the Google project). Still kept: yoga and kathak classes, a few company dinners and happy hours
whose words say nothing (a communication talk, a radiology dinner listed under a person's calendar). That is what L2 would be for.
