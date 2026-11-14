# Privacy, memory and responsible use

[← Back to the README](../../README.md)

What SeatAll remembers, what the group can and cannot see, and how third-party data is handled.

## Memory and your data

- **The group sees summaries, never one person's details.** SeatAll says "one vegetarian, budget $$", not who. One person's profile is never quoted to the group, and every tool result passes the privacy filter before the model sees it.
- **What someone says about a friend never changes the friend's profile.** "Jen hates mushrooms" applies to that plan only.
- **Your profile changes only when you say so.** Something clear and lasting ("I'm vegetarian") is saved. Something vague ("I'm trying to eat less meat") becomes a "Save to profile?" suggestion you accept or dismiss.
- **"Prefer not to say" is respected.** A declined field is never asked about again, and consolidation drops any note that touches it.
- **Short-term memory:** one checkpoint thread per plan; the last 24 messages are shown; plan facts come from tables on every step.
- **Long-term memory:** preferences with where each value came from, group norms and rhythm, and semantic notes in pgvector. After a plan completes, Gemini proposes memories and code filters them.
- **Calendars.** SeatAll asks Google only for free/busy, never titles or details, and busy times are not stored. Your calendar token is stored encrypted (Cloud KMS in production, a local Fernet key in development). You choose which calendars count and can disconnect at any time.
- **You can see what SeatAll remembers about you and delete its notes.**
- **Booking is guarded.** Only the organizer can book, you confirm explicitly, and cancellation fees are shown before you agree.

Details: [`docs/MEMORY.md`](../MEMORY.md).

---
---

## Data, licensing, and responsible use

- **Google Places** data and photos are fetched live, shown with attribution, and not stored beyond what a plan option needs; the mood-board experiment stores Place IDs only and discards photos after scoring.
- **Events** belong to their sources; SeatAll links to the event's own page and never buys tickets. Event data stays on local machines until each source's terms allow more.
- **Mood pictures** are from Unsplash under the Unsplash License, listed in `apps/mobile/assets/moods/CREDITS.md`; they are inspiration, never photos of real venues.
- **Weather** comes from the National Weather Service.
- **Calendar** access is free/busy only; tokens are encrypted.
- **Preferences** are shared with the group only in aggregate; people can view and delete what SeatAll remembers.

