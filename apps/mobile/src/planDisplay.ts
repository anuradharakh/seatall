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
