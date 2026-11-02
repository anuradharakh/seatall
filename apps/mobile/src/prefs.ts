// Preference choices and labels for the Profile tiles and onboarding (UX refresh B4). Values are what the API
// stores: dietary and usual times are fixed lists from the server; cuisines are Title Case, vibes lower case, and
// people can add their own. Home area and usual times are private: only you see them.

import { FeatherName } from "./components/ui";

export type PrefField = "dietary" | "cuisines_like" | "cuisines_dislike" | "vibes" | "budget_tier" | "home_area" | "preferred_times";
export type PrefState = "answered" | "unanswered" | "declined";
export type PrefEntry = { value: any; state: PrefState; source: string | null; updated_at: string | null };
export type Prefs = Record<PrefField, PrefEntry>;

export const PREF_FIELDS: PrefField[] = ["dietary", "cuisines_like", "cuisines_dislike", "vibes", "budget_tier", "home_area", "preferred_times"];

export const PREF_META: Record<PrefField, { title: string; icon: FeatherName; none: string; ask: string; private?: boolean; custom?: boolean }> = {
  dietary: { title: "Dietary", icon: "feather", none: "No restrictions", ask: "Anything you don't eat?" },
  cuisines_like: { title: "Cuisines you like", icon: "coffee", none: "Open to all", ask: "Which cuisines do you enjoy?", custom: true },
  cuisines_dislike: { title: "Cuisines to avoid", icon: "slash", none: "Nothing", ask: "Anything you'd rather skip?", custom: true },
  vibes: { title: "Vibe", icon: "compass", none: "Anything goes", ask: "What kind of places feel right?", custom: true },
  budget_tier: { title: "Spending style", icon: "credit-card", none: "", ask: "What do you usually like to spend?" },
  home_area: { title: "Home area", icon: "map-pin", none: "", ask: "Where in Chicago are you based?", private: true },
  preferred_times: { title: "Usual times", icon: "clock", none: "Any time", ask: "When are you usually free?", private: true },
};

export const CUISINES = ["Italian", "Japanese", "Mexican", "Mediterranean", "Indian", "Thai", "Chinese", "Korean", "French",
  "American", "Steakhouse", "Pizza", "Seafood", "Middle Eastern", "Ethiopian", "Peruvian", "Turkish", "Vegan"];
export const AVOID = ["Seafood", "Spicy", "Steakhouse", "Fast Food", "Barbecue", "Street Food"];
export const VIBES = ["cozy", "casual", "lively", "quiet", "upscale", "romantic", "trendy", "intimate", "outdoor", "artsy",
  "nightlife", "family_friendly"];
export const NEIGHBORHOODS = ["West Loop", "Logan Square", "Lincoln Park", "Wicker Park", "River North", "Fulton Market",
  "Lakeview", "Old Town", "Gold Coast", "Pilsen", "Hyde Park", "Bucktown", "South Loop", "The Loop", "Rogers Park",
  "Andersonville", "Uptown", "Evanston"];
// labels from the v2 design (Casual / Moderate / Special / Premium)
export const BUDGETS = [
  { tier: 1, sign: "$", label: "Casual", sub: "Under $25 a head" },
  { tier: 2, sign: "$$", label: "Moderate", sub: "$25 – $50" },
  { tier: 3, sign: "$$$", label: "Special", sub: "$50 – $100" },
  { tier: 4, sign: "$$$$", label: "Premium", sub: "Tasting menus and rooftops" },
];

const DIETARY_LABEL: Record<string, string> = { gluten_free: "Gluten-free", dairy_free: "Dairy-free" };
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const choiceLabel = (field: PrefField, v: string) =>
  field === "dietary" ? DIETARY_LABEL[v] ?? cap(v)
    : field === "preferred_times" ? v.split("_").map(cap).join(" ") + "s"           // "Wednesday Evenings"
      : field === "vibes" ? cap(v.replace(/_/g, " ")) : v;

// Usual times are stored per day ("wednesday_evening", 21 values, B-V3); this folds them for one line:
// "Weekday evenings, Sat mornings", "Every afternoon", "Mon, Wed evenings".
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const PARTS = ["morning", "afternoon", "evening"];
export function usualTimesSummary(values: string[]): string {
  const set = new Set(values);
  const out: string[] = [];
  for (const part of PARTS) {
    const days = DAYS.filter((d) => set.has(`${d}_${part}`));
    if (!days.length) continue;
    const weekdays = DAYS.slice(0, 5).every((d) => days.includes(d)), weekend = days.includes("saturday") && days.includes("sunday");
    if (days.length === 7) { out.push(`Every ${part}`); continue; }
    const rest = days.filter((d) => !(weekdays && DAYS.slice(0, 5).includes(d)) && !(weekend && (d === "saturday" || d === "sunday")));
    const bits = [weekdays ? "Weekday" : null, weekend ? "Weekend" : null, ...rest.map((d) => cap(d.slice(0, 3)))].filter(Boolean);
    out.push(`${bits.join(", ")} ${part}s`);
  }
  return out.join(" · ");
}

/** One line for a tile: what you answered, "None", "Prefer not to say" or "Not set yet". */
export function prefSummary(field: PrefField, e?: PrefEntry): string {
  if (!e || e.state === "unanswered") return "Not set yet";
  if (e.state === "declined") return "Prefer not to say";
  if (field === "budget_tier") { const b = BUDGETS.find((x) => x.tier === e.value); return b ? `${b.sign} · ${b.label}` : "Not set yet"; }
  if (field === "home_area") return e.value;
  if (field === "preferred_times" && (e.value ?? []).length) return usualTimesSummary(e.value);
  const list: string[] = e.value ?? [];
  return list.length ? list.map((v) => choiceLabel(field, v)).join(", ") : PREF_META[field].none;
}
