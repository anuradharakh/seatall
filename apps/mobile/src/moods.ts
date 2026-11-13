// Mood boards (UX refresh B5): the inspiration pictures bundled with the app (assets/moods, 51, Unsplash licence,
// see CREDITS.md), each tagged with one of our vibe words from what it actually shows, and the request a mood turns
// into. A mood never searches by itself: the request goes to your private SeatAll chat, and you send it.

import { VIBES } from "./prefs";

export type MoodPicture = { key: string; scene?: string; vibe: string; words?: string; tall?: boolean; source: number };
export type Mood = { id: string; title: string; pictures: string[]; vibes: string[]; context: string | null; created_at: string };

export const MOOD_PICTURES: MoodPicture[] = [
  { key: "candlelit-dinner", scene: "dinner", vibe: "romantic", tall: true, source: require("../assets/moods/candlelit-dinner.jpg") },
  { key: "cocktail-bar", scene: "cocktails", vibe: "nightlife", source: require("../assets/moods/cocktail-bar.jpg") },
  { key: "brunch-plate", scene: "brunch", vibe: "casual", words: "brunch", tall: true, source: require("../assets/moods/brunch-plate.jpg") },
  { key: "terrace", scene: "terrace", vibe: "outdoor", source: require("../assets/moods/terrace.jpg") },
  { key: "tapas-wine", scene: "tapas", vibe: "cozy", tall: true, source: require("../assets/moods/tapas-wine.jpg") },
  { key: "dark-dining", scene: "dinner", vibe: "upscale", source: require("../assets/moods/dark-dining.jpg") },
  { key: "wine-toast", scene: "wine", vibe: "lively", source: require("../assets/moods/wine-toast.jpg") },
  { key: "industrial-hall", scene: "restaurant", vibe: "trendy", tall: true, source: require("../assets/moods/industrial-hall.jpg") },
  { key: "burgers-friends", scene: "burgers", vibe: "casual", source: require("../assets/moods/burgers-friends.jpg") },
  { key: "live-jazz", scene: "jazz", vibe: "artsy", words: "live music", source: require("../assets/moods/live-jazz.jpg") },
  { key: "glass-front-dining", scene: "restaurant", vibe: "trendy", source: require("../assets/moods/glass-front-dining.jpg") },
  { key: "umbrella-patio", scene: "patio", vibe: "outdoor", source: require("../assets/moods/umbrella-patio.jpg") },
  { key: "bar-crowd-glow", scene: "bar", vibe: "nightlife", source: require("../assets/moods/bar-crowd-glow.jpg") },
  { key: "wine-and-flowers", scene: "wine", vibe: "romantic", source: require("../assets/moods/wine-and-flowers.jpg") },
  { key: "quiet-dark-dining", scene: "dinner", vibe: "quiet", source: require("../assets/moods/quiet-dark-dining.jpg") },
  { key: "brunch-spread", scene: "brunch", vibe: "casual", words: "brunch", source: require("../assets/moods/brunch-spread.jpg") },
  { key: "pendant-lights-dining", scene: "dinner", vibe: "upscale", source: require("../assets/moods/pendant-lights-dining.jpg") },
  { key: "beers-cheers", scene: "beer", vibe: "lively", source: require("../assets/moods/beers-cheers.jpg") },
  { key: "candlelit-plate", scene: "dinner", vibe: "intimate", source: require("../assets/moods/candlelit-plate.jpg") },
  { key: "family-table-from-above", scene: "restaurant", vibe: "family_friendly", source: require("../assets/moods/family-table-from-above.jpg") },
  { key: "piazza-cafe", scene: "coffee", vibe: "cozy", source: require("../assets/moods/piazza-cafe.jpg") },
  { key: "eclectic-bar", scene: "bar", vibe: "artsy", source: require("../assets/moods/eclectic-bar.jpg") },
  { key: "spiral-stair-hall", scene: "restaurant", vibe: "trendy", source: require("../assets/moods/spiral-stair-hall.jpg") },
  { key: "green-terrace-lunch", scene: "terrace", vibe: "outdoor", source: require("../assets/moods/green-terrace-lunch.jpg") },
  { key: "backlit-bottle-bar", scene: "bar", vibe: "nightlife", source: require("../assets/moods/backlit-bottle-bar.jpg") },
  { key: "terrace-at-night", scene: "terrace", vibe: "romantic", source: require("../assets/moods/terrace-at-night.jpg") },
  { key: "bright-coffee-shop", scene: "coffee", vibe: "quiet", source: require("../assets/moods/bright-coffee-shop.jpg") },
  { key: "pink-chairs-cafe", scene: "coffee", vibe: "casual", source: require("../assets/moods/pink-chairs-cafe.jpg") },
  { key: "wood-paneled-dining", scene: "dinner", vibe: "upscale", source: require("../assets/moods/wood-paneled-dining.jpg") },
  { key: "busy-dining-room", scene: "restaurant", vibe: "lively", source: require("../assets/moods/busy-dining-room.jpg") },
  { key: "disco-ball-bar", scene: "bar", vibe: "intimate", source: require("../assets/moods/disco-ball-bar.jpg") },
  { key: "family-cheers", scene: "restaurant", vibe: "cozy", source: require("../assets/moods/family-cheers.jpg") },
  { key: "long-warm-bar", scene: "bar", vibe: "trendy", source: require("../assets/moods/long-warm-bar.jpg") },
  { key: "beach-deck", scene: "terrace", vibe: "outdoor", source: require("../assets/moods/beach-deck.jpg") },
  { key: "pub-crowd", scene: "pub", vibe: "nightlife", source: require("../assets/moods/pub-crowd.jpg") },
  { key: "rose-and-candle", scene: "dinner", vibe: "romantic", source: require("../assets/moods/rose-and-candle.jpg") },
  { key: "window-cafe", scene: "coffee", vibe: "quiet", source: require("../assets/moods/window-cafe.jpg") },
  { key: "burger-and-fries", scene: "burgers", vibe: "casual", source: require("../assets/moods/burger-and-fries.jpg") },
  { key: "festival-lights-market", scene: "market", vibe: "lively", source: require("../assets/moods/festival-lights-market.jpg") },
  { key: "candle-and-small-plates", scene: "tapas", vibe: "intimate", source: require("../assets/moods/candle-and-small-plates.jpg") },
  { key: "retro-diner", scene: "diner", vibe: "family_friendly", source: require("../assets/moods/retro-diner.jpg") },
  { key: "neon-corner-restaurant", scene: "restaurant", vibe: "trendy", source: require("../assets/moods/neon-corner-restaurant.jpg") },
  { key: "bistro-patio", scene: "patio", vibe: "outdoor", source: require("../assets/moods/bistro-patio.jpg") },
  { key: "neon-bar-corridor", scene: "bar", vibe: "nightlife", source: require("../assets/moods/neon-bar-corridor.jpg") },
  { key: "rooftop-terrace", scene: "rooftop", vibe: "outdoor", source: require("../assets/moods/rooftop-terrace.jpg") },
  { key: "red-bar", scene: "bar", vibe: "nightlife", source: require("../assets/moods/red-bar.jpg") },
  { key: "harbor-window-seats", scene: "restaurant", vibe: "cozy", source: require("../assets/moods/harbor-window-seats.jpg") },
  { key: "red-banquette-dining", scene: "dinner", vibe: "upscale", source: require("../assets/moods/red-banquette-dining.jpg") },
  { key: "curtain-framed-dinner", scene: "dinner", vibe: "artsy", source: require("../assets/moods/curtain-framed-dinner.jpg") },
  { key: "velvet-chair-lounge", scene: "lounge", vibe: "upscale", source: require("../assets/moods/velvet-chair-lounge.jpg") },
  { key: "wooden-lamp-dining", scene: "dinner", vibe: "cozy", source: require("../assets/moods/wooden-lamp-dining.jpg") },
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

const EVENING = new Set(["wine", "beer", "cocktails", "bar", "pub", "jazz", "tapas", "dinner", "lounge", "market"]);

/** A new mood's title from its top vibe and what its pictures show: "Lively wine & beer night", "Casual brunch".
 *  Without pictures' scenes it is the vibes alone ("Romantic & cozy"). The person can rename it. */
export const moodTitle = (vibes: string[], pictures: string[] = []) => {
  const count = new Map<string, number>();
  pictures.forEach((k) => { const sc = pictureFor(k)?.scene; if (sc) count.set(sc, (count.get(sc) ?? 0) + 1); });
  const scenes = [...count.entries()].sort((a, b) => b[1] - a[1]).map(([sc]) => sc).filter((sc) => sc !== vibes[0]).slice(0, 2);
  const cap = (t: string) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : "My mood");
  if (!scenes.length) return cap(vibes.slice(0, 2).map(label).join(" & "));
  const night = scenes.every((sc) => EVENING.has(sc)) ? " night" : "";
  return cap([vibes[0] ? label(vibes[0]) : "", scenes.join(" & ")].filter(Boolean).join(" ") + night);
};

// How a picture's scene reads in a request. Left out: scenes the extras already say (brunch, jazz) and ones that add
// nothing ("restaurant"). Spaces read "with a terrace", the rest "for wine and beer".
const FOR: Record<string, string> = { wine: "wine", beer: "beer", cocktails: "cocktails", bar: "drinks", pub: "drinks", tapas: "tapas",
  dinner: "dinner", coffee: "coffee", burgers: "burgers", diner: "a diner meal" };
const WITH: Record<string, string> = { terrace: "a terrace", patio: "a patio", rooftop: "a rooftop" };

/** What the mood asks SeatAll: "Find somewhere lively for wine and beer, with live music". The words typed with the
 *  mood stay with the mood (the agent gets them behind the scenes); they are not pasted into a chat. */
export function moodRequest(m: { pictures: string[]; vibes: string[] }): string {
  const extras = [...new Set(m.pictures.map((k) => pictureFor(k)?.words).filter(Boolean) as string[])];
  const forBrunch = extras.includes("brunch") ? " for brunch" : "";
  const music = extras.includes("live music") ? ", with live music" : "";
  const vibes = m.vibes.length ? ` ${and(m.vibes.map(label))}` : "";
  const count = new Map<string, number>();
  m.pictures.forEach((k) => { const sc = pictureFor(k)?.scene; if (sc) count.set(sc, (count.get(sc) ?? 0) + 1); });
  const ranked = [...count.entries()].sort((x, y) => y[1] - x[1]).map(([sc]) => sc);
  const things = [...new Set(ranked.map((sc) => FOR[sc]).filter(Boolean))].slice(0, 2);
  const forThings = !forBrunch && things.length ? ` for ${things.join(" and ")}` : "";
  const space = ranked.map((sc) => WITH[sc]).find(Boolean);
  const withSpace = space ? `${music ? " and" : ", with"} ${space}` : "";
  return `Find somewhere${vibes}${forBrunch}${forThings}${music}${withSpace}`;
}
