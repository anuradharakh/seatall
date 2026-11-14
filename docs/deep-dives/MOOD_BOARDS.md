# Mood boards and the ambiance moonshot

[← Back to the README](../../README.md)

Pictures in, a request out, plus the research experiment that ranks venues by ambiance from their photos.

## Mood boards

Sometimes you know the feeling you want, not the cuisine. A mood board lets you show it.

1. **Pick pictures.** The Moods tab is an Inspiration Gallery of 51 pictures bundled with the app (candlelit dinners, cocktail bars, rooftop terraces, retro diners, live jazz, family tables and more). Pick 5 to 12. Each picture is tagged with one of SeatAll's vibe words: `romantic`, `intimate`, `cozy`, `quiet`, `casual`, `lively`, `nightlife`, `trendy`, `upscale`, `artsy`, `outdoor`, `family_friendly`.
2. **Add context (optional).** A few words that pictures can't say ("hidden gem, not too loud").
3. **SeatAll reads the vibes.** The most-picked vibes come first (up to 5) and name the mood ("Romantic & cozy").
4. **Find places with this mood.** SeatAll asks **who's coming**: just you (your private SeatAll chat), one of your groups (the group chat, with `@SeatAll` in front), or a new group with friends. That chat opens with the request typed in, like *"Find somewhere romantic and cozy, with live music: hidden gem"*. Nothing is sent until you send it, and the mood itself stays private: only the request text goes into the chat.
5. **Keep it.** Save the mood (up to 50) to use again, rename it, change its pictures, or delete it.

A mood never searches by itself. It becomes a normal request, so the agent, Jev routing and the usual ranking do the finding, and every rule (privacy, confirmation, availability) still applies. Moods are private to you: someone else's mood is "not found", never "forbidden". The pictures are inspiration under the Unsplash License (`apps/mobile/assets/moods/CREDITS.md`), never photos of real venues.

| Where | What |
|---|---|
| `apps/mobile/src/moods.ts` | The pictures, their vibe words, and the request a mood becomes |
| `apps/mobile/src/components/MoodScreens.tsx` | The Moods tab (Inspiration Gallery), `mood/create`, `mood/result` |
| `apps/mobile/src/components/MoodWho.tsx` | `mood/who`: "Who's coming?" before the request is typed in |
| `apps/api/app/memory/moods.py` | `GET / POST / PUT / DELETE /api/me/moods` (PUT renames a mood or changes its pictures), table `moods` (migration `0009_moods`) |

### The moonshot: ranking venues by ambiance

[`apps/moonshot_mood_board`](../../apps/moonshot_mood_board/README.md) is a separate experiment that goes further: it scores venues by **ambiance** from their Google Places photos. A board becomes a "vibe profile" over 35 dimensions (12 atmosphere, 17 decor, 6 occasion) using Gemini image and text embeddings (768 dims, one shared space), and venues would be ranked against it as one more factor next to rating, diet, cuisine and budget. Venue photos are fetched live, embedded in memory and discarded; only Place IDs are stored. The evaluation and integration status are in [Results](RESULTS.md#results); the venue side is not wired into SeatAll yet. The events table already uses the same embedding model so the two can meet later.

---

### Moonshot results

### Mood board moonshot (round 2: 40 venues × 5 boards, 4 raters, 5 photos per venue)

| Board | Rater agreement | `profile_match` | `direct_cosine` | `centered_cosine` |
|---|---|---|---|---|
| romantic | 0.65 | 0.57 | 0.64 | **0.75** |
| nightlife | 0.65 | 0.68 | 0.57 | 0.68 |
| casual | 0.47 | 0.70 | 0.29 | 0.66 |
| upscale | 0.86 | 0.81 | 0.84 | 0.83 |
| outdoor | 0.75 | 0.48 | 0.71 | **0.77** |
| **mean** | 0.68 | 0.65 | 0.61 | **0.74** |

On the held-out venues, centered cosine with 5 photos raised mean Spearman from 0.51–0.54 to 0.76. A fixed reference beat pool centering at every pool size (0.65 / 0.68 / 0.70 for pools of 5 / 8 / 12).

![Mood board results chart](../images/chart-mood-board.png)

| Board text | Mean Spearman, all 40 venues |
|---|---|
| Full sentence, 60% images / 40% text (chosen) | **0.74** |
| Short keywords, 60/40 | 0.72 |
| Images only | 0.67 |
| Text only | 0.65 |
| The wrong board's sentence (control) | 0.26 |
