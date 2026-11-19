import { useFocusEffect } from "expo-router";
import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing } from "../constants/theme";
import { getCurated } from "../services/chatApi";
import { CuratedEvent, CuratedSection } from "../types";
import { outingPicture } from "./PlanCover";
import { SourceIcons } from "./SourceIcon";

// Curated events (readiness plan C6): the best events of the next two weeks for each of your groups, from the stored
// events list (server: app/services/curated.py; nothing invented). "Let's go" opens the group's chat (or your private
// chat) with "@SeatAll let's go to …" typed in, not sent.

// An event's picture: the bundled outing picture closest to its kind (no event photos are stored).
const KIND: Record<string, string> = {
  music: "concert_festival", comedy_theatre: "show_theater_comedy_drag_opera", food_drink: "restaurant_meal",
  festival_celebration: "market_street_festival", arts_culture: "museum_gallery_exhibit", sports: "sports_event",
  social: "meetup_community_event", family: "park_beach_lakefront",
};
export const eventPicture = (e: CuratedEvent) =>
  outingPicture(KIND[e.category ?? ""] ? { key: KIND[e.category ?? ""], name: "", category: "" } : undefined);

export const sectionTitle = (sec: CuratedSection) => (sec.kind === "group" ? `For ${sec.name}` : "For you");

/** `first`: a group to put first (Home's "SeatAll noticed" group); `ready`: wait until it's known. */
export function useCurated(userId: string, first?: string, ready = true) {
  const [state, setState] = useState<{ status: "loading" | "ok" | "unavailable" | "error"; sections: CuratedSection[] }>({ status: "loading", sections: [] });
  useFocusEffect(useCallback(() => {
    if (!ready) return;
    let live = true;
    getCurated(userId, first).then((r) => live && setState(r)).catch(() => live && setState({ status: "error", sections: [] }));
    return () => { live = false; };
  }, [userId, first, ready]));
  return state;
}

export function CuratedEventCard({ event, onGo, wide }: { event: CuratedEvent; onGo: () => void; wide?: boolean }) {
  const s = useStyles();
  return (
    <Pressable onPress={onGo} style={[s.card, wide && s.wide]} testID={`curated-event-${event.id}`}
      accessibilityLabel={`${event.title}, ${event.when}: let's go, opens the chat with it typed in`}>
      <Image source={eventPicture(event)} style={StyleSheet.absoluteFill} contentFit="cover" />
      <LinearGradient colors={["rgba(28,21,18,0)", "rgba(28,21,18,0.88)"]} locations={[0.25, 1]} style={StyleSheet.absoluteFill} />
      <View style={s.source}><SourceIcons event={event} size={20} ring /></View>
      <View style={s.foot}>
        <Text style={s.when} numberOfLines={1}>{event.when}{event.price ? ` · ${event.price}` : ""}</Text>
        <Text style={s.title} numberOfLines={2}>{event.title}</Text>
        {!!event.venue && <Text style={s.sub} numberOfLines={1}>{event.venue}</Text>}
        <View style={s.row}>
          {!!event.fits && <Text style={s.fits} numberOfLines={1}>{event.fits.split(", ")[0]}</Text>}
          <View style={s.go}><Text style={s.goText}>Let's go</Text></View>
        </View>
      </View>
    </Pressable>
  );
}

const useStyles = makeStyles((colors) => ({
  card: { width: 230, height: 190, borderRadius: radius.lg, overflow: "hidden", backgroundColor: "#2A211D" },
  wide: { width: "100%", height: 170 },
  source: { position: "absolute", top: spacing.sm, right: spacing.sm },
  foot: { position: "absolute", left: spacing.md, right: spacing.md, bottom: spacing.md, gap: 2 },
  when: { fontFamily: fonts.semibold, fontSize: 12, color: "#F4D9C6" },
  title: { fontFamily: fonts.display, fontSize: 19, lineHeight: 22, color: "#FFFFFF" },
  sub: { fontFamily: fonts.regular, fontSize: 13, color: "rgba(255,255,255,0.8)" },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: 6 },
  fits: { flex: 1, fontFamily: fonts.regular, fontSize: 12, color: "rgba(255,255,255,0.85)" },
  go: { marginLeft: "auto", backgroundColor: colors.brandPrimary, borderRadius: radius.pill, paddingHorizontal: 12, paddingVertical: 6 },
  goText: { fontFamily: fonts.semibold, fontSize: 13, color: "#FFFFFF" },
}));
