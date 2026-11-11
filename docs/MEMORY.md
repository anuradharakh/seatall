# SeatAll — Memory Strategy

**Scope:** how SeatAll remembers — persistent facts, the agent's short-term memory, and long-term learning — and how user data is protected.
**Tables and columns:** [`DATA_MODEL.md`](./DATA_MODEL.md) v2 (source of truth). **Diagram:** [`ERD.md`](./ERD.md). **Build order:** [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) S6 (short-term) and S9 (long-term).
**Platform:** one Cloud SQL for PostgreSQL database (+ pgvector), Vertex AI embeddings, Cloud Tasks / Scheduler for background jobs. No Firestore.

---

## 1. Principles

1. **The database is the truth; agent memory is a view.** RSVPs, suggestions, options, bookings and preferences are rows. The agent reads them; it never "remembers" them from chat.
2. **Short-term memory is per plan**, never per group or per user. A new plan can't inherit another plan's state.
3. **Long-term memory is written in the background**, after a plan completes — not mid-conversation. The one exception: a clearly permanent statement about yourself ("I hate sushi") is saved right away (team decision PR-04).
4. **One person's data is never quoted to the group.** The group sees aggregates ("4/5 free", "one vegetarian"). A private chat is never summarised into a group: when someone is invited from one, the shared chat opens with a summary built from the plan's data only (`plan_summary.py`), not from the conversation.
5. **Nothing changes someone's profile because someone else said it.** "Jen hates sushi" applies to this plan only.
6. **Context is rebuilt every agent run** with a fixed budget, so an old group chat costs the same as a new one.
7. **Collect data when it's needed.** Phone at the reservation step; timezone from the browser; never ask for what's in `declined_fields`.

---

## 2. Layers

| Layer | What it holds | Where | Written by | Read by | Kept |
|---|---|---|---|---|---|
| **Persistent** | Users, preferences, groups, plans, participants, suggestions, options, bookings, conversations, messages | Postgres tables (`DATA_MODEL.md` §2.1–2.7) | API, agent tools, worker | API, agent tools | Life of account / group |
| **Short-term** | The agent's working state for one plan: intent, extracted slots, missing info, asked-once flags, "which Sam?" clarifications, aggregated plan profile, match scores, booking gate result | LangGraph `PostgresSaver` (schema `langgraph`) | ReAct agent | ReAct agent | 30 days after the plan closes |
| **Long-term — structured** | Stated preferences; learned signals; profile suggestions waiting for approval | `user_preferences`, `user_signals`, `memory_suggestions` | API, agent tools, background job | Agent tools | Until changed / decayed |
| **Long-term — loose facts** | "Prefers quiet places on weeknights", "this group usually does Fridays" | LangGraph `PostgresStore` + pgvector, Vertex AI embeddings | Background job | Agent tools (semantic search) | Deleted after 12 months unused |
| **Run context** | What the LLM sees this turn | In memory only | Agent at the start of a run | LLM | Discarded after the run |

```
Postgres tables (truth) ──────────────┬──────────────────────────────┐
  plans · participants · options ·    │ read fresh every tool call   │ consolidated after
  bookings · prefs · messages         ▼                              ▼ a plan completes
                               ReAct agent run  ◄──── top-k ──── PostgresStore + pgvector
                                     │                            user/{id}/notes
                                     ▼                            group/{id}/facts
                          PostgresSaver (thread = plan id)        + user_signals table
```

---

## 3. Short-term memory

| Setting | Value |
|---|---|
| Saver | `PostgresSaver` / `AsyncPostgresSaver` (`langgraph-checkpoint-postgres`) |
| Thread | `thread_id = plans.id` when a plan is in context; the chat's id while there is no plan yet. The server picks the plan before each run (the plan the last agent reply in the chat ended on if it is still going, else the newest open plan, else the newest booked one; inside a plan's own thread, that plan) and injects its id; the model never supplies it. If a run creates or switches plans, that turn is copied into the memory of the plan it ended on (built in the plan-scoped memory step after S16a); a turn that starts a separate plan (`start_new_plan`, 2026-11-09) is moved instead, so the open plan's memory doesn't keep the other outing |
| Context | Rebuilt every model step from the tables: a "This plan" block (status, time, area, party size, the plan's budget when set, people and RSVPs, ranked options with their `option_id`s, votes, booking, open suggestions, the chat's other plans) plus the most recent messages only (`SEATALL_CONTEXT_MESSAGES`, default 24). The block is authoritative; nothing important depends on old turns, so what people ask for this outing (price, area) is saved on the plan, not left in the transcript |
| Setup | Tables in schema `langgraph`, created by `make migrate` (`scripts/setup_langgraph.py`), never at app start |
| Group chat | All members of a plan thread share the plan's agent thread; each message carries `sender_user_id`, so the agent knows who said what |
| Never stored here | Messages, RSVPs, suggestions, options, bookings, preferences — tools read them from tables every time, so nothing goes stale |
| Retention | Latest checkpoint + last 20 per thread; all deleted 30 days after the plan is completed or cancelled |
| Concurrency | One agent run per conversation at a time (Postgres advisory lock) |

---

## 4. Long-term memory

### 4.1 Scopes

| Scope | Examples | Stored in | Visible to | Used when |
|---|---|---|---|---|
| User — stated | vegetarian, budget $$, dislikes sushi, home area | `user_preferences` | The user (editable) | They're `accepted` or `pending` on the plan |
| User — learned | Picks Thai often; rejects "too far" | `user_signals` | The user ("What SeatAll remembers") | Same |
| User — what they turn down | `rejects:too far`, `rejects:no parking`: why they said a place doesn't work for them, in their own short phrase (no fixed list; the same meaning by embeddings, 0.88, shares one phrase); only their own reason (`about_speaker`), never dietary or health | `activity_events` (`option_turned_down`) → `user_signals` (`app/memory/turn_downs.py`) | The user; the agent sees counts only, in groups of 4+ | Same, half-life decay |
| User — what they love doing (stated) | Bowling, concerts: picked in onboarding or on the Profile | `user_preferences.activity_interests` (the outing sheet's ids) | The user | Same; the agent sees them counted, never who, and only while no outing is named (A1) |
| User — what they do | `does:bar`, `does:activity_venue`: the outing types of past booked or done plans they said yes to ("attended", or "chosen" if never answered), a 👎 plan skipped | `user_signals` (from `plans.subcategory`, `app/memory/signals.py`) | The user | Same, half-life decay |
| Group — habits | "Usually: bars, dinners out", how often it meets, days since the last outing | No table: `rhythm.usual_outings` over the group's past plans; `recall_memory` returns it as `group_habits` | Group members (Group info) | Same |
| User — notes | "Prefers quiet places on weeknights" | Store `("user", id, "notes")` | The user only | Same; used only in aggregate |
| Group — facts | "Usually Fridays", "loved Kinmont", "skip Wicker Park" | Store `("group", id, "facts")` + `groups.summary`, `groups.norms` | Group members | Any plan in that group |
| Plan only | "Not sushi tonight", "Jen is vegan" (said by a friend), guest preferences | `plan_participants.plan_prefs` | Plan participants (aggregated) | This plan |

### 4.2 What gets saved, and when

| Statement | Example | Saved to | When |
|---|---|---|---|
| Permanent, about yourself | "I hate sushi", "I'm vegetarian" | `user_preferences` (`field_meta.source = chat`); a new dislike is removed from likes | Immediately |
| Your own edit on the Profile or in onboarding | Dietary chips, "None", "Prefer not to say" | `user_preferences`, the whole field replaced (not merged as in chat); `[]` = none, "Prefer not to say" clears it into `declined_fields`, answering takes it out; `field_meta.source = profile \| onboarding`. `GET/PUT /api/me/preferences` (`app/memory/profile_prefs.py`, UX refresh B4); liking and avoiding the same cuisine is refused | Immediately |
| Unclear, about yourself | "I'm trying to eat less meat" | `memory_suggestions` → the person taps **Save to profile?** | Immediately (suggestion) |
| One-off, about yourself | "Not sushi tonight" | `plan_participants.plan_prefs` | Immediately (plan only) |
| About someone else | "Jen hates sushi" | `plan_prefs` with `plan_prefs_source = stated_by_friend` | Immediately (plan only, never Jen's profile) |
| Behaviour | RSVPs, votes, chosen options, rejection reasons, feedback, attendance | `user_signals` | Nightly job |
| Patterns | "This group books brunch twice a month" | Store facts / notes, `groups.summary` | After a plan completes |

### 4.3 Store items (`PostgresStore`)

```
("user",  <user_id>,  "notes")   key: uuid
("group", <group_id>, "facts")   key: uuid

value = {
  "text":           "Prefers quiet places on weeknights",
  "kind":           "preference | habit | venue | norm",
  "source_plan_id": "<uuid>",
  "confidence":     0.0–1.0,
  "last_used_at":   "..."
}
```

Embeddings: Vertex AI text embeddings, stored with pgvector in the same Cloud SQL instance.

### 4.4 Read path (each agent run)

1. People = participants with `response_status IN ('accepted', 'pending')` (members and guests). **Declined people's data is not used.**
2. Load their stated preferences (aggregated) + per-plan overrides.
3. Search group facts + those users' notes, top-k by meaning (cap ~8), drop weak matches.
4. Stated preferences override notes; newer statements override older ones.
5. Update `last_used_at` on the notes used.

### 4.5 Write path (background)

Triggered when a plan completes (Cloud Tasks) and nightly (Cloud Scheduler):

1. Inputs: plan summary, plan messages, RSVPs, selected and rejected options, feedback, attendance.
2. Gemini extracts candidates labelled `group_fact`, `user_note` or `profile_candidate`.
3. Group facts and user notes are upserted into the Store (near-duplicates update the existing item).
4. Profile candidates become `memory_suggestions`; only that person can accept.
5. `groups.summary`, `groups.last_meetup_at` and `user_signals` are refreshed.

Never extracted: anything from a field in `declined_fields`; health details beyond the dietary list; anything about guests (their data stays plan-only).

### 4.6 Decay

- Store items unused for 12 months are deleted.
- `user_signals.weight` decays over time.
- A preference not updated for 3+ months gets a gentle "still accurate?" prompt (`field_meta.updated_at`).

---

## 5. Run context budget (~3–4K tokens)

| Part | Approx. size |
|---|---|
| Plan state (status, time, area, participants + RSVP, options, booking) | 350 |
| Recent messages in this conversation | 1,500 |
| Rolling plan summary (`plan_summaries`) | 250 |
| Other open plans in the group (one line each) | 50 each |
| Group summary + norms | 200 |
| Participants' preferences (aggregated) | 200 |
| Top-k long-term memories | 300 |

---

## 6. Privacy rules

| Rule | Enforced by |
|---|---|
| Group sees aggregates only (dietary, budget range, free counts) | Aggregation in tools; agent instructions |
| Calendar details never shared — counts only ("4/5 free"); busy times not stored | Availability tool |
| Home address visible only to its owner; others see `home_area` | API responses |
| A friend's statement never changes another person's profile | `plan_prefs_source = stated_by_friend` |
| Profile changes from suggestions need the person's own tap | `memory_suggestions` accept endpoint |
| Every user can view and delete what's remembered | Profile → "What SeatAll remembers about me" |
| Contacts: only matches with existing SeatAll users are saved (as `friends` rows); the address book is never stored | Contacts import / search |

### User data lifecycle

| Action | Effect |
|---|---|
| Delete one memory | Store item removed; signals recomputed nightly |
| Disconnect calendar | Token revoked with Google; row deleted |
| Leave a group | `group_members.status = left`; messages stay attributed; no further consolidation from that group |
| Delete account | Soft delete now; within 30 days delete preferences, signals, notes, suggestions, feedback, calendar connection, sessions; messages show "Deleted user"; bookings keep an anonymized reference |
| Guest data | Deleted 30 days after their last plan, unless they sign up |

---

## 7. Retention

| Data | Kept |
|---|---|
| Domain tables | Life of account / group |
| LangGraph checkpoints | 30 days after the plan closes |
| Store notes / facts | 12 months unused |
| Notifications | 90 days |
| Activity events | 1 year |
| Guests | 30 days after their last plan |
| Backups | Cloud SQL automated backups + point-in-time recovery |

---

## 8. Decisions

| # | Decision | Alternatives | Why |
|---|---|---|---|
| M1 | Postgres is the truth; agent memory is derived | Facts in agent state | Queryable, displayable, testable |
| M2 | `thread_id = plan id` | Per group / per user | Many plans per group; no leaking between plans |
| M3 | Long-term memory in `PostgresStore` + pgvector in Cloud SQL | Vertex AI Memory Bank; Mem0; separate vector DB | One database; full control of per-user privacy |
| M4 | Structured preferences in tables, loose facts in the Store | Everything in the Store | The app shows and edits preferences |
| M5 | Permanent self-statements saved immediately; everything else in the background | All in background / all immediate | Team decision PR-04; keeps chat fast and safe |
| M6 | Only accepted / pending participants' data used | All group members | Declined people don't constrain the plan |
| M7 | Busy times fetched live, never stored | Cache calendars | Less sensitive data held |
| M8 | Fixed context budget per run | Growing transcript | Flat cost as groups age |
