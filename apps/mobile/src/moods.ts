// Mood boards (UX refresh B5): the inspiration pictures bundled with the app (assets/moods, Unsplash licence,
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
];
export const MIN_PICKS = 3;

export const pictureFor = (key: string) => MOOD_PICTURES.find((p) => p.key === key);

/** The vibes of some pictures, most picked first, at most 5 (a plan's limit), in our vocabulary. */
export function vibesOf(keys: string[]): string[] {
  const count = new Map<string, number>();
  keys.forEach((k) => { const v = pictureFor(k)?.vibe; if (v) count.set(v, (count.get(v) ?? 0) + 1); });
  return [...count.entries()].sort((a, b) => b[1] - a[1]).map(([v]) => v).filter((v) => VIBES.includes(v)).slice(0, 5);
}

const label = (v: string) => v.replace(/_/g, " ");
const and = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/** "Romantic & cozy", for a new mood's title. */
export const moodTitle = (vibes: string[]) => {
  const t = vibes.slice(0, 2).map(label).join(" & ");
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : "My mood";
};

/** What the mood asks SeatAll: "Find somewhere romantic and cozy, with live music: candlelit, hidden gem". */
export function moodRequest(m: { pictures: string[]; vibes: string[]; context?: string | null }): string {
  const extras = [...new Set(m.pictures.map((k) => pictureFor(k)?.words).filter(Boolean) as string[])];
  const forBrunch = extras.includes("brunch") ? " for brunch" : "";
  const music = extras.includes("live music") ? ", with live music" : "";
  const vibes = m.vibes.length ? ` ${and(m.vibes.map(label))}` : "";
  return `Find somewhere${vibes}${forBrunch}${music}${m.context ? `: ${m.context}` : ""}`;
}

/** What a mood asks for when the evening is an event rather than a table: "Find events that feel romantic and cozy: candlelit". */
export function moodEventRequest(m: { pictures: string[]; vibes: string[]; context?: string | null }): string {
  const extras = [...new Set(m.pictures.map((k) => pictureFor(k)?.words).filter(Boolean) as string[])];
  const music = extras.includes("live music") ? ", with live music" : "";
  const vibes = m.vibes.length ? ` that feel ${and(m.vibes.map(label))}` : "";
  return `Find events${vibes}${music}${m.context ? `: ${m.context}` : ""}`;
}
