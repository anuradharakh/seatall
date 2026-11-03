import { Image } from "expo-image";
import React from "react";
import { StyleSheet, View } from "react-native";

import { LOVE_GROUPS } from "../onboarding";
import { PlanSummary } from "../types";
import { VenuePhoto } from "./VenuePhoto";

// A plan's picture (2026-11-02): the place's own photo when it has one (booked, chosen or the vote leader), laid over
// a bundled picture of the kind of outing (plans.subcategory, set by routing: bowling, a bar, a dinner…). The
// pictures are the onboarding tiles' (Unsplash licence, assets/onboarding/CREDITS.md); nothing is fetched.

const BY_ACTIVITY: Record<string, number> = Object.fromEntries(LOVE_GROUPS.flatMap((g) => g.tiles.flatMap((t) => t.ids.map((id) => [id, t.source]))));
const pic = (key: string) => BY_ACTIVITY[key];
// the sheet's activities with no tile of their own: the nearest tile's picture
const NEAREST: Record<string, string> = {
  club_dancing: "bar", bar_crawl: "bar", tour: "museum_gallery_exhibit", volunteering: "market_street_festival",
  meetup_community_event: "market_street_festival", outdoors_hike_bike_kayak_skate: "park_beach_lakefront",
  shopping: "market_street_festival", study_work_session: "quick_bite_cafe_dessert", trip_day_trip_weekend_away_camping: "park_beach_lakefront",
};
const BY_CATEGORY: Record<string, string> = {
  "Food & Drinks": "restaurant_meal", "Things to Do": "activity_venue", "Out & About": "park_beach_lakefront",
  "At Home": "games_board_card_video", Trips: "park_beach_lakefront",
};
const GENERAL = require("../../assets/moods/tapas-wine.jpg");

// a friendly name for an outing kind: the onboarding tile's ("Dinners out", "Bars & cocktails"), else the sheet's
const LABEL: Record<string, string> = Object.fromEntries(LOVE_GROUPS.flatMap((g) => g.tiles.flatMap((t) => t.ids.map((id) => [id, t.label]))));
export const outingLabel = (key: string, fallback: string) => LABEL[key] ?? fallback;

export function outingPicture(outing?: PlanSummary["outing"]): number {
  if (!outing) return GENERAL;
  return pic(outing.key) ?? pic(NEAREST[outing.key] ?? "") ?? pic(BY_CATEGORY[outing.category] ?? "") ?? GENERAL;
}

/** Fills its parent (give the parent a size and overflow hidden). */
export function PlanCover({ plan, width = 600, shade }: { plan: Pick<PlanSummary, "outing" | "venue_place_id">; width?: number; shade?: boolean }) {
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      <Image source={outingPicture(plan.outing)} style={StyleSheet.absoluteFill} contentFit="cover" />
      <VenuePhoto placeId={plan.venue_place_id} width={width} shade={shade} />
    </View>
  );
}
