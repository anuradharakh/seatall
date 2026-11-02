import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { pictureFor } from "../moods";
import { AgentAvatar, ComingSoon } from "./ui";

// Curated events (the v2 design handoff, screen 6: event → who's coming → review). Asking for events already works in
// chat (the agent's search_events and choose_event, from the events service: discovery only, tickets at the event's
// link, never booked here). What is coming soon (decision D3) is SeatAll picking them for you unasked, as a feed: this
// screen says how that will work and never shows a made-up event; "Ask SeatAll now" types a request, unsent.

const STEPS: [React.ComponentProps<typeof Feather>["name"], string, string][] = [
  ["star", "A night picked for you", "A supper club, a show, a tasting: matched to what you and your group like."],
  ["users", "Say who's coming", "A group, a few friends, or just you. SeatAll checks everyone's usual times."],
  ["external-link", "Draft the plan, book at the venue", "SeatAll drafts the plan in your chat and links you to the venue's own tickets."],
];

export default function CuratedScreen({ firstName, onBack, onAsk }: { firstName?: string; onBack: () => void; onAsk: (text: string) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <ScrollView style={s.root} showsVerticalScrollIndicator={false} testID="curated-screen">
      <View style={s.hero}>
        <Image source={pictureFor("live-jazz")!.source} style={StyleSheet.absoluteFill} contentFit="cover" />
        <LinearGradient colors={["rgba(28,21,18,0.35)", "rgba(28,21,18,0)", "rgba(28,21,18,0.2)", "rgba(28,21,18,0.92)"]}
          locations={[0, 0.3, 0.55, 1]} style={StyleSheet.absoluteFill} />
        <Pressable onPress={onBack} style={s.glass} accessibilityLabel="Back" testID="curated-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
        <View style={s.heroFoot}>
          <View style={s.pill}><Feather name="star" size={11} color="#A63700" /><Text style={s.pillText}>Curated for {firstName || "you"}</Text></View>
          <Text style={s.title}>Nights out, picked for your group</Text>
          <View style={{ alignSelf: "flex-start" }}><ComingSoon onDark inline /></View>
        </View>
      </View>

      <View style={s.body}>
        <Text style={s.lead}>SeatAll will suggest events worth saying yes to together, then do the planning around them.</Text>
        <View style={{ gap: spacing.md }}>
          {STEPS.map(([icon, title, sub], i) => (
            <View key={title} style={s.step}>
              <View style={s.stepIcon}><Feather name={icon} size={18} color={colors.brandPrimary} /></View>
              <View style={{ flex: 1 }}>
                <Text style={s.stepTitle}>{i + 1}. {title}</Text>
                <Text style={s.stepSub}>{sub}</Text>
              </View>
            </View>
          ))}
        </View>
        <View style={s.note}>
          <AgentAvatar size={30} />
          <Text style={s.noteText}>You can already ask me: tell me the mood and when, and I'll find events and places for it.</Text>
        </View>
        <Pressable onPress={() => onAsk("Find something fun to do this weekend")} testID="curated-ask"
          style={({ pressed }) => [s.cta, pressed && { backgroundColor: colors.brandSecondary }]}>
          <Text style={s.ctaText}>Ask SeatAll now</Text>
          <Feather name="arrow-right" size={18} color="#FFFFFF" />
        </Pressable>
        <Pressable onPress={onBack} style={{ alignSelf: "center", padding: spacing.sm }}><Text style={s.back}>Not now</Text></Pressable>
      </View>
    </ScrollView>
  );
}

const CREAM = "#FAF0E0";

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  hero: { height: 420, justifyContent: "flex-end", overflow: "hidden", backgroundColor: colors.surfaceInverse },
  glass: { position: "absolute", top: spacing.lg, left: spacing.lg, width: 40, height: 40, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", alignItems: "center", justifyContent: "center" },
  heroFoot: { paddingHorizontal: 20, paddingBottom: 22, gap: spacing.smd },
  pill: { alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, height: 26, paddingHorizontal: spacing.smd, borderRadius: radius.pill, backgroundColor: "rgba(255,255,255,0.92)" },
  pillText: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: "#A63700" },
  title: { fontFamily: fonts.display, fontSize: 36, lineHeight: 37, letterSpacing: -0.4, color: CREAM },
  body: { padding: 20, paddingBottom: 28, gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  lead: { fontFamily: fonts.regular, fontSize: 15.5, lineHeight: 24, color: colors.inkSoft },
  step: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start" },
  stepIcon: { width: 40, height: 40, borderRadius: 12, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  stepTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  stepSub: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.muted, marginTop: 2 },
  note: { flexDirection: "row", gap: spacing.smd, alignItems: "center", padding: 14, paddingHorizontal: spacing.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl },
  noteText: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 20, color: colors.inkSoft },
  cta: { height: 54, borderRadius: radius.mdl, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  ctaText: { fontFamily: fonts.semibold, fontSize: 16, color: "#FFFFFF" },
  back: { fontFamily: fonts.medium, fontSize: 14, color: colors.muted },
}));
