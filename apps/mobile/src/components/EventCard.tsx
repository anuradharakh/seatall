// An event as a card, in the restaurant cards' place: a warm category tile instead of a photo (no copyrighted pictures),
// how well the group's time fits, when, where, what it costs, who listed it, and Vote / Get tickets.

import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { Linking, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { sourcesOf } from "../eventSources";
import { OptionVenue } from "../types";
import { SourceIcons } from "./SourceIcon";
import { Button, Caption } from "./ui";

type Look = { from: string; to: string; icon: React.ComponentProps<typeof Feather>["name"]; label: string };

// One warm look per kind of event: two stops for the tile, an icon, and a short name.
const LOOKS: Record<string, Look> = {
  music: { from: "#8A3B22", to: "#4A2118", icon: "music", label: "Music" },
  comedy_theatre: { from: "#B26A1B", to: "#6B3F12", icon: "smile", label: "Comedy & theatre" },
  food_drink: { from: "#6C8450", to: "#364A2A", icon: "coffee", label: "Food & drink" },
  festival_celebration: { from: "#C2512F", to: "#7A2E1C", icon: "sun", label: "Festival" },
  arts_culture: { from: "#7A5683", to: "#3F2C4A", icon: "image", label: "Arts & culture" },
  sports: { from: "#33666B", to: "#1D3A3E", icon: "activity", label: "Sports" },
  social: { from: "#A65A3A", to: "#5A2F20", icon: "users", label: "Get-together" },
  family: { from: "#B58A2A", to: "#6B4F14", icon: "heart", label: "Family" },
};
/** The link's button: a free event is signed up for or read about, a paid one is bought, an unknown price could be either. */
export const linkLabel = (isFree?: boolean | null, price?: string | null) =>
  isFree ? "Register or details" : price ? "Get tickets" : "Tickets or register";

const OTHER: Look = { from: "#5A4638", to: "#2B2019", icon: "calendar", label: "Event" };

/** "Sun Nov 1, 10:00 AM" → ["SUN", "NOV 1"] for the little date badge; a run of days shows its first day. */
const dateBadge = (when?: string | null): [string, string] | null => {
  const m = (when ?? "").match(/^([A-Z][a-z]{2}) ([A-Z][a-z]{2}) (\d{1,2})/);
  return m ? [m[1].toUpperCase(), `${m[2].toUpperCase()} ${m[3]}`] : null;
};

/** The time part of "Sun Nov 1, 10:00 AM"; a run of days keeps the "to Nov 29" wording. */
const whenLine = (when?: string | null) => (when ?? "").replace(/^[A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2},? ?/, "") || (when ?? "");

export function EventCard({ v, votes, mine, leading, voting, busy, onVote }: {
  v: OptionVenue;
  votes?: number;                 // with a plan: how many voted for it
  mine?: boolean; leading?: boolean;
  voting?: boolean;               // vote buttons shown (the card belongs to a plan that is still open)
  busy?: boolean;
  onVote?: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const look = LOOKS[v.category ?? ""] ?? OTHER;
  // an exhibit that is already open shows "THRU NOV 29", not the day it opened (that reads as a date in the past)
  const badge = v.ongoing && v.until ? ["THRU", v.until.toUpperCase()] as [string, string] : dateBadge(v.when);
  const score = v.group_match_score;
  const fit = score == null ? colors.faint : score >= 75 ? colors.success : score >= 40 ? colors.warning : colors.faint;
  const sub = [v.ongoing ? (v.when?.startsWith("Open now") ? "Open now" : `Open until ${v.until}`) : whenLine(v.when), v.is_free ? null : v.price]
    .filter(Boolean).join(" · ");                                                                    // "Free" is already a pill
  return (
    <View style={[s.card, (leading || mine) && s.cardLeading]} testID="event-card">
      <LinearGradient colors={[look.from, look.to]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.top}>
        <Feather name={look.icon} size={96} color="#FFFFFF" style={s.bigIcon} />
        <View style={s.pills}>
          <Text style={s.pill}>{score != null ? `${score}% match` : look.label}</Text>
          {v.is_free ? <Text style={[s.pill, s.pillFree]}>Free</Text> : null}
          {leading ? (
            <View style={s.topPill}><Feather name="award" size={11} color={colors.onBrandPrimary} /><Text style={s.topText}>Most popular</Text></View>
          ) : null}
        </View>
        {badge ? (
          <View style={s.date}><Text style={s.dateDay}>{badge[0]}</Text><Text style={s.dateMonth}>{badge[1]}</Text></View>
        ) : null}
        <Text style={s.title} numberOfLines={2}>{v.name}</Text>
        <Text style={s.sub} numberOfLines={1}>{sub}</Text>
      </LinearGradient>
      <View style={s.body}>
        {!!v.venue && (
          <View style={s.row}><Feather name="map-pin" size={11} color={colors.faint} /><Text style={s.rowText} numberOfLines={1}>{v.venue}</Text></View>
        )}
        <View style={s.row}>
          <View style={[s.dot, { backgroundColor: fit }]} />
          <Text style={s.rowText} numberOfLines={1}>{v.fits || "Availability unknown"}</Text>
        </View>
        <View style={s.row}>
          {sourcesOf(v).length ? <SourceIcons event={v} size={14} /> : <Feather name="tag" size={11} color={colors.faint} />}
          <Text style={s.rowText} numberOfLines={1}>
            {v.listed_by?.length ? `via ${v.listed_by.join(", ")}` : "Event"}{v.confirmed === false ? " · unconfirmed, check the link" : ""}
          </Text>
        </View>
        <View style={s.actions}>
          {voting && !!v.option_id ? <Caption>{votes ?? 0} {(votes ?? 0) === 1 ? "vote" : "votes"}</Caption> : null}
          <View style={s.buttons}>
            {voting && !!v.option_id ? (
              <Button small title={mine ? "Your vote" : "Vote"} icon={mine ? "check" : "thumbs-up"} variant={mine ? "secondary" : "outline"}
                loading={busy} onPress={onVote} />
            ) : null}
            {!!v.link && (
              <Button small variant={voting ? "outline" : "secondary"} title={linkLabel(v.is_free, v.price)} icon="external-link"
                onPress={() => Linking.openURL(v.link as string)} testID="event-card-tickets" />
            )}
          </View>
        </View>
      </View>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  card: { width: 240, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1.5, borderColor: colors.hairSoft, overflow: "hidden" },
  cardLeading: { borderColor: colors.brandPrimary },
  top: { padding: spacing.md, gap: 4, minHeight: 148, justifyContent: "flex-end", overflow: "hidden" },
  bigIcon: { position: "absolute", right: -12, bottom: -10, opacity: 0.14 },
  pills: { flexDirection: "row", gap: 6, position: "absolute", top: spacing.md, left: spacing.md, right: 64, flexWrap: "wrap" },
  pill: {
    fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.8, textTransform: "uppercase", color: "#FFFFFF",
    backgroundColor: "rgba(0,0,0,0.32)", paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden",
  },
  pillFree: { backgroundColor: colors.success },
  topPill: { flexDirection: "row", alignItems: "center", gap: 4, backgroundColor: colors.brandPrimary, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill },
  topText: { fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.6, textTransform: "uppercase", color: colors.onBrandPrimary },
  date: { position: "absolute", top: spacing.md, right: spacing.md, backgroundColor: "#FFFFFF", borderRadius: radius.md, paddingHorizontal: 8, paddingVertical: 4, alignItems: "center" },
  dateDay: { fontFamily: fonts.bold, fontSize: 9, letterSpacing: 1, color: colors.brandPrimary },
  dateMonth: { fontFamily: fonts.bold, fontSize: 12, color: colors.onSurface },
  title: { fontFamily: fonts.display, fontSize: 21, lineHeight: 24, color: "#FFFFFF" },
  sub: { fontFamily: fonts.medium, fontSize: 12, color: "#FFFFFF", opacity: 0.88 },
  body: { padding: spacing.md, gap: spacing.sm },
  row: { flexDirection: "row", alignItems: "center", gap: 6 },
  rowText: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted, flex: 1 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  actions: { gap: spacing.sm, marginTop: 2 },
  buttons: { flexDirection: "row", gap: spacing.sm, flexWrap: "wrap" },
}));
