// Where an event came from (apps/events: one key per source), for the little source icon on event cards.
//
// Logos: drop the file in assets/sources/ (a PNG, at least 64 x 64 px; see its README) and add one line to LOGOS, e.g.
//   luma: { file: require("../assets/sources/luma.png"), fit: "contain" },
// `fill`: a square logo with its own background fills the circle; `contain`: a logo on no background (or not square)
// sits inside it on white, with some room around it. Until a source has one, it shows a small badge in its colour with `mark`. Logos are the brands' trademarks: add only
// files the team has the right to use.

export type EventSource = { key: string; name: string; mark: string; color: string };

export const SOURCES: Record<string, EventSource> = {
  luma: { key: "luma", name: "Luma", mark: "L", color: "#1F1F1F" },
  muse: { key: "muse", name: "Muse (a friend's saved post)", mark: "M", color: "#7A5683" },
  grok: { key: "grok", name: "a post on X (Grok)", mark: "X", color: "#000000" },
  seatgeek: { key: "seatgeek", name: "SeatGeek", mark: "SG", color: "#FF5B49" },
  choose_chicago: { key: "choose_chicago", name: "Choose Chicago", mark: "CC", color: "#C8102E" },
  demo: { key: "demo", name: "SeatAll demo data", mark: "S", color: "#8A3B22" },
};

export type Logo = { file: number; fit: "fill" | "contain" };     // file: require(...) of a bundled file

export const LOGOS: Partial<Record<string, Logo>> = {
  luma: { file: require("../assets/sources/luma.png"), fit: "contain" },          // a wide wordmark
  muse: { file: require("../assets/sources/muse.png"), fit: "fill" },
  grok: { file: require("../assets/sources/grok.png"), fit: "contain" },
  seatgeek: { file: require("../assets/sources/seatgeek.png"), fit: "fill" },
  choose_chicago: { file: require("../assets/sources/choose_chicago.png"), fit: "fill" },
};

// The words the server puts in `listed_by` (events_search.SOURCE_LABELS): events saved before `sources` was sent only
// have those.
const BY_LABEL: Record<string, string> = {
  "Luma": "luma", "a friend's saved post": "muse", "a post on X": "grok", "SeatGeek": "seatgeek",
  "Choose Chicago": "choose_chicago", "SeatAll demo data": "demo",
};

/** The event's sources we know, in the order listed, at most `max`. */
export function sourcesOf(e: { sources?: string[] | null; listed_by?: string[] | null }, max = 3): EventSource[] {
  const keys = e.sources?.length ? e.sources : (e.listed_by ?? []).map((l) => BY_LABEL[l]).filter(Boolean);
  return [...new Set(keys)].map((k) => SOURCES[k]).filter(Boolean).slice(0, max);
}
