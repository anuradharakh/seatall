// Mood boards (UX refresh B5): the inspiration pictures bundled with the app (assets/moods, 51, Unsplash licence,
// see CREDITS.md), each tagged with one of our vibe words from what it actually shows, and the request a mood turns
// into. A mood never searches by itself: the request goes to your private SeatAll chat, and you send it.

import { VIBES } from "./prefs";

export type MoodPicture = { key: string; vibe: string; words?: string; tall?: boolean; source: number };
export type Mood = { id: string; title: string; pictures: string[]; vibes: string[]; context: string | null; created_at: string };

export const MOOD_PICTURES: MoodPicture[] = [
  { key: "candlelit-dinner", vibe: "romantic", tall: true, source: require("../assets/moods/candlelit-dinner.jpg") },
  { key: "cocktail-bar", vibe: "nightlife", source: require("../assets/moods/cocktail-bar.jpg") },
  { key: "brunch-plate", vibe: "casual", words: "brunch", tall: true, source: require("../assets/moods/brunch-plate.jpg") },
  { key: "terrace", vibe: "outdoor", source: require("../assets/moods/terrace.jpg") },
  { key: "tapas-wine", vibe: "cozy", tall: true, source: require("../assets/moods/tapas-wine.jpg") },
  { key: "dark-dining", vibe: "upscale", source: require("../assets/moods/dark-dining.jpg") },
  { key: "wine-toast", vibe: "lively", source: require("../assets/moods/wine-toast.jpg") },
  { key: "industrial-hall", vibe: "trendy", tall: true, source: require("../assets/moods/industrial-hall.jpg") },
  { key: "burgers-friends", vibe: "casual", source: require("../assets/moods/burgers-friends.jpg") },
  { key: "live-jazz", vibe: "artsy", words: "live music", source: require("../assets/moods/live-jazz.jpg") },
  { key: "glass-front-dining", vibe: "trendy", source: require("../assets/moods/glass-front-dining.jpg") },
  { key: "umbrella-patio", vibe: "outdoor", source: require("../assets/moods/umbrella-patio.jpg") },
  { key: "bar-crowd-glow", vibe: "nightlife", source: require("../assets/moods/bar-crowd-glow.jpg") },
  { key: "wine-and-flowers", vibe: "romantic", source: require("../assets/moods/wine-and-flowers.jpg") },
  { key: "quiet-dark-dining", vibe: "quiet", source: require("../assets/moods/quiet-dark-dining.jpg") },
  { key: "brunch-spread", vibe: "casual", words: "brunch", source: require("../assets/moods/brunch-spread.jpg") },
  { key: "pendant-lights-dining", vibe: "upscale", source: require("../assets/moods/pendant-lights-dining.jpg") },
  { key: "beers-cheers", vibe: "lively", source: require("../assets/moods/beers-cheers.jpg") },
  { key: "candlelit-plate", vibe: "intimate", source: require("../assets/moods/candlelit-plate.jpg") },
  { key: "family-table-from-above", vibe: "family_friendly", source: require("../assets/moods/family-table-from-above.jpg") },
  { key: "piazza-cafe", vibe: "cozy", source: require("../assets/moods/piazza-cafe.jpg") },
  { key: "eclectic-bar", vibe: "artsy", source: require("../assets/moods/eclectic-bar.jpg") },
  { key: "spiral-stair-hall", vibe: "trendy", source: require("../assets/moods/spiral-stair-hall.jpg") },
  { key: "green-terrace-lunch", vibe: "outdoor", source: require("../assets/moods/green-terrace-lunch.jpg") },
  { key: "backlit-bottle-bar", vibe: "nightlife", source: require("../assets/moods/backlit-bottle-bar.jpg") },
  { key: "terrace-at-night", vibe: "romantic", source: require("../assets/moods/terrace-at-night.jpg") },
  { key: "bright-coffee-shop", vibe: "quiet", source: require("../assets/moods/bright-coffee-shop.jpg") },
  { key: "pink-chairs-cafe", vibe: "casual", source: require("../assets/moods/pink-chairs-cafe.jpg") },
  { key: "wood-paneled-dining", vibe: "upscale", source: require("../assets/moods/wood-paneled-dining.jpg") },
  { key: "busy-dining-room", vibe: "lively", source: require("../assets/moods/busy-dining-room.jpg") },
  { key: "disco-ball-bar", vibe: "intimate", source: require("../assets/moods/disco-ball-bar.jpg") },
  { key: "family-cheers", vibe: "cozy", source: require("../assets/moods/family-cheers.jpg") },
  { key: "long-warm-bar", vibe: "trendy", source: require("../assets/moods/long-warm-bar.jpg") },
  { key: "beach-deck", vibe: "outdoor", source: require("../assets/moods/beach-deck.jpg") },
  { key: "pub-crowd", vibe: "nightlife", source: require("../assets/moods/pub-crowd.jpg") },
  { key: "rose-and-candle", vibe: "romantic", source: require("../assets/moods/rose-and-candle.jpg") },
  { key: "window-cafe", vibe: "quiet", source: require("../assets/moods/window-cafe.jpg") },
  { key: "burger-and-fries", vibe: "casual", source: require("../assets/moods/burger-and-fries.jpg") },
  { key: "festival-lights-market", vibe: "lively", source: require("../assets/moods/festival-lights-market.jpg") },
  { key: "candle-and-small-plates", vibe: "intimate", source: require("../assets/moods/candle-and-small-plates.jpg") },
  { key: "retro-diner", vibe: "family_friendly", source: require("../assets/moods/retro-diner.jpg") },
  { key: "neon-corner-restaurant", vibe: "trendy", source: require("../assets/moods/neon-corner-restaurant.jpg") },
  { key: "bistro-patio", vibe: "outdoor", source: require("../assets/moods/bistro-patio.jpg") },
  { key: "neon-bar-corridor", vibe: "nightlife", source: require("../assets/moods/neon-bar-corridor.jpg") },
  { key: "rooftop-terrace", vibe: "outdoor", source: require("../assets/moods/rooftop-terrace.jpg") },
  { key: "red-bar", vibe: "nightlife", source: require("../assets/moods/red-bar.jpg") },
  { key: "harbor-window-seats", vibe: "cozy", source: require("../assets/moods/harbor-window-seats.jpg") },
  { key: "red-banquette-dining", vibe: "upscale", source: require("../assets/moods/red-banquette-dining.jpg") },
  { key: "curtain-framed-dinner", vibe: "artsy", source: require("../assets/moods/curtain-framed-dinner.jpg") },
  { key: "velvet-chair-lounge", vibe: "upscale", source: require("../assets/moods/velvet-chair-lounge.jpg") },
  { key: "wooden-lamp-dining", vibe: "cozy", source: require("../assets/moods/wooden-lamp-dining.jpg") },
];
export const MIN_PICKS = 5;
export const MAX_PICKS = 12; // the server's limit (MAX_PICTURES in app/memory/moods.py)

export const pictureFor = (key: string) => MOOD_PICTURES.find((p) => p.key === key);

/** The vibes of some pictures, most picked first, at most 5 (a plan's limit), in our vocabulary. A vibe needs at least
 *  a quarter of the picks (and two pictures) so one odd picture doesn't set it; if none qualifies, the top two. */
export function vibesOf(keys: string[]): string[] {
  const count = new Map<string, number>();
  keys.forEach((k) => { const v = pictureFor(k)?.vibe; if (v) count.set(v, (count.get(v) ?? 0) + 1); });
  const ranked = [...count.entries()].filter(([v]) => VIBES.includes(v)).sort((a, b) => b[1] - a[1]);
  const need = Math.max(2, Math.ceil(keys.length / 4));
  const strong = ranked.filter(([, n]) => n >= need);
  return (strong.length ? strong : ranked.slice(0, 2)).map(([v]) => v).slice(0, 5);
}

const label = (v: string) => v.replace(/_/g, " ");
const and = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/** "Romantic & cozy", for a new mood's title. */
export const moodTitle = (vibes: string[]) => {
  const t = vibes.slice(0, 2).map(label).join(" & ");
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : "My mood";
};

/** What the mood asks SeatAll: "Find somewhere romantic and cozy, with live music". The words typed with the mood stay
 *  with the mood; they are not pasted into a chat. */
export function moodRequest(m: { pictures: string[]; vibes: string[] }): string {
  const extras = [...new Set(m.pictures.map((k) => pictureFor(k)?.words).filter(Boolean) as string[])];
  const forBrunch = extras.includes("brunch") ? " for brunch" : "";
  const music = extras.includes("live music") ? ", with live music" : "";
  const vibes = m.vibes.length ? ` ${and(m.vibes.map(label))}` : "";
  return `Find somewhere${vibes}${forBrunch}${music}`;
}
