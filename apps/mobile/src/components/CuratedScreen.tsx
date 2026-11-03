import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { pictureFor } from "../moods";
import { CuratedEvent, CuratedSection } from "../types";
import { CuratedEventCard, sectionTitle, useCurated } from "./CuratedEvents";
import { AgentAvatar, Skeleton } from "./ui";

// Curated events (readiness plan C6): for each of your groups (or just you), the best events of the next two weeks
// from the events list, closest to what the group loves doing and when most of it is free (app/services/curated.py).
// "Let's go" opens that group's chat with "@SeatAll let's go to …" typed in, not sent; tickets stay at the event's
// link, nothing is booked here. Nothing is invented: an empty list says so.

export default function CuratedScreen({ userId, firstName, onBack, onAsk, onGo }: {
  userId: string; firstName?: string; onBack: () => void; onAsk: (text: string) => void;
  onGo: (sec: CuratedSection, e: CuratedEvent) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const curated = useCurated(userId);
  const withEvents = curated.sections.filter((x) => x.events.length > 0);
  return (
    <ScrollView style={s.root} showsVerticalScrollIndicator={false} testID="curated-screen">
      <View style={s.hero}>
        <Image source={pictureFor("live-jazz")!.source} style={StyleSheet.absoluteFill} contentFit="cover" />
        <LinearGradient colors={["rgba(28,21,18,0.35)", "rgba(28,21,18,0)", "rgba(28,21,18,0.2)", "rgba(28,21,18,0.92)"]}
          locations={[0, 0.3, 0.55, 1]} style={StyleSheet.absoluteFill} />
        <Pressable onPress={onBack} style={s.glass} accessibilityLabel="Back" testID="curated-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
        <View style={s.heroFoot}>
          <View style={s.pill}><Feather name="star" size={11} color="#A63700" /><Text style={s.pillText}>Curated for {firstName || "you"}</Text></View>
          <Text style={s.title}>Nights out, picked for your groups</Text>
        </View>
      </View>

      <View style={s.body}>
        <Text style={s.lead}>Events in the next two weeks, matched to what each group loves doing and when most of it is free. Tap one and SeatAll drafts the plan in the chat; tickets are on the event's own page.</Text>
        {curated.status === "loading" ? <Skeleton height={170} /> : withEvents.length === 0 ? (
          <Text style={s.lead} testID="curated-empty">{curated.status === "ok" ? "Nothing on the events list for the next two weeks yet." : "The events list isn't reachable right now."}</Text>
        ) : withEvents.map((sec) => (
          <View key={sec.group_id ?? "you"} style={{ gap: spacing.smd }} testID={`curated-section-${sec.group_id ?? "you"}`}>
            <Text style={s.stepTitle}>{sectionTitle(sec)}</Text>
            {sec.events.map((e) => <CuratedEventCard key={e.id} event={e} wide onGo={() => onGo(sec, e)} />)}
          </View>
        ))}
        <View style={s.note}>
          <AgentAvatar size={30} />
          <Text style={s.noteText}>Looking for something else? Tell me the mood and when, and I'll find events and places for it.</Text>
        </View>
        <Pressable onPress={() => onAsk("Find something fun to do this weekend")} testID="curated-ask"
          style={({ pressed }) => [s.cta, pressed && { backgroundColor: colors.brandSecondary }]}>
          <Text style={s.ctaText}>Ask SeatAll</Text>
          <Feather name="arrow-right" size={18} color="#FFFFFF" />
        </Pressable>
      </View>
    </ScrollView>
  );
}

const CREAM = "#FAF0E0";

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  hero: { height: 300, justifyContent: "flex-end", overflow: "hidden", backgroundColor: colors.surfaceInverse },
  glass: { position: "absolute", top: spacing.lg, left: spacing.lg, width: 40, height: 40, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", alignItems: "center", justifyContent: "center" },
  heroFoot: { paddingHorizontal: 20, paddingBottom: 22, gap: spacing.smd },
  pill: { alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, height: 26, paddingHorizontal: spacing.smd, borderRadius: radius.pill, backgroundColor: "rgba(255,255,255,0.92)" },
  pillText: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: "#A63700" },
  title: { fontFamily: fonts.display, fontSize: 36, lineHeight: 37, letterSpacing: -0.4, color: CREAM },
  body: { padding: 20, paddingBottom: 28, gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  lead: { fontFamily: fonts.regular, fontSize: 15.5, lineHeight: 24, color: colors.inkSoft },
  stepTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  note: { flexDirection: "row", gap: spacing.smd, alignItems: "center", padding: 14, paddingHorizontal: spacing.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl },
  noteText: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 20, color: colors.inkSoft },
  cta: { height: 54, borderRadius: radius.mdl, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  ctaText: { fontFamily: fonts.semibold, fontSize: 16, color: "#FFFFFF" },
}));
