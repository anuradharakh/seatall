// How a plan is named and where it is, the same on every screen (2026-11-02). The server decides both
// (persistence/plans.plan_name, plan_place): the name is the plan's title, its group's, or who else is in it,
// never a place being voted on; the place is the booked one, else the one with the most votes, else none yet.
import { PlanSummary } from "./types";

export const planName = (p: Pick<PlanSummary, "name" | "title">) => p.name || p.title || "Your plan";

/** "Beatrix" (booked) · "Top pick: Beatrix · 2 votes" · "3 places to vote on" · "Place to be decided". */
export function placeLine(p: PlanSummary): string {
  if (p.venue_name && (p.place_status === "booked" || p.place_status === "chosen" || p.booked)) return p.venue_name;
  if (p.venue_name && p.place_status === "leading") return `Top pick: ${p.venue_name} · ${p.top_votes} ${p.top_votes === 1 ? "vote" : "votes"}`;
  if (p.options_count) return `${p.options_count} ${p.options_count === 1 ? "place" : "places"} to vote on`;
  return p.venue_name ?? "Place to be decided";
}

// A place's table line (readiness plan A6: the chat's options card; C14: nearby places), from the scout's check at the booking service: a table at the
// time asked for, the closest open times, or "not checked". Cards from before the check (or a saved plan's) have none.
export const clock = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};
export function tableLine(c?: { status: string; near?: string | null; times?: string[]; party?: number | null }): [string, string] | null {
  if (!c) return null;
  const party = c.party ? `for ${c.party} ` : "";
  if (c.status === "open") return [c.near ? `Table ${party}at ${clock(c.near)} ✓` : `Tables ${party}at ${(c.times ?? []).slice(0, 3).map(clock).join(", ")}`, "#2F7A4D"];
  if (c.status === "other_times" && c.times?.length) return [`No table${c.near ? ` at ${clock(c.near)}` : ""} · closest ${c.times.slice(0, 3).map(clock).join(", ")}`, "#A36218"];
  if (c.status === "unknown") return ["Tables not checked right now", "#9A8F86"];
  return null;
}
