import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { placeLine, planName } from "../planDisplay";
import { getMyPlans, getMyPreferences, getNoticed } from "../services/chatApi";
import { CuratedEvent, CuratedSection, Noticed, PlanSummary } from "../types";
import { planWhen } from "./cards";
import { AvatarStack, Body, Button, Card, ComingSoon, Skeleton, toneFor } from "./ui";
import { CuratedEventCard, sectionTitle, useCurated } from "./CuratedEvents";
import { PlanCover } from "./PlanCover";
import { VenuePhoto } from "./VenuePhoto";

// Home (the v2 design handoff, screen 4). Real: the hero's Start a plan, Quick ideas (each opens your private chat
// with the idea typed in, never sent), Coming up (your next plan) and "SeatAll noticed" (a group past its usual
// rhythm, readiness plan C7; hidden when there's nothing to notice) and curated events (C6: picked for your most active
// group from the events list, "Let's go" types it into the chat). Coming soon: "What friends are up to"; nothing invents
// an event or a friend's activity. The "Set up your preferences" card offers onboarding (B4b).

type Props = {
  userId: string;
  userName?: string;
  onStartChat: (starterText?: string) => void;
  onOpenPlan: (plan: PlanSummary) => void;
  onViewAll?: () => void;           // the Plans tab
  onSetUpPrefs?: () => void;        // onboarding, offered to someone who has answered nothing (B4b)
  onStartPlan?: () => void;         // "Who's this plan with?" (V5); else straight to the private chat
  onOpenCurated?: () => void;       // every group's curated events (C6)
  onGoToEvent?: (sec: CuratedSection, e: CuratedEvent) => void;   // "Let's go": the chat with it typed in
  onPlanInGroup?: (n: Noticed) => void;   // "SeatAll noticed": the group's chat with "@SeatAll " typed in
};

// The "Set up your preferences" card: only for someone who has answered nothing yet, until they tap Not now
// (remembered in this browser). Re-checked on coming back to Home.
const DISMISS = (u: string) => `seatall.setup_dismissed.${u}`;
function useSetUpOffer(userId: string) {
  const [show, setShow] = useState(false);
  useFocusEffect(useCallback(() => {
    if (typeof localStorage !== "undefined" && localStorage.getItem(DISMISS(userId))) { setShow(false); return; }
    getMyPreferences(userId).then((r) => setShow(Object.values(r.fields).every((e) => e.state === "unanswered")))
      .catch(() => setShow(false));
  }, [userId]));
  const dismiss = () => { if (typeof localStorage !== "undefined") localStorage.setItem(DISMISS(userId), "1"); setShow(false); };
  return { show, dismiss };
}

// "SeatAll noticed" (readiness plan C7): your quietest group past its usual rhythm with nothing planned. Not now hides
// it until that group goes out again (the key holds its last outing), remembered in this browser.
const NOTICED_KEY = (u: string, n: Noticed) => `seatall.noticed.${u}.${n.group_id}.${n.rhythm.last_at}`;
const weeks = (d: number) => (d < 14 ? `${d} days` : `${Math.round(d / 7)} weeks`);
const noticedTitle = (n: Noticed) => n.rhythm.source === "stated"
  ? `${n.group_name} usually meets ${n.rhythm.label?.startsWith("every") || n.rhythm.label?.startsWith("monthly") || n.rhythm.label === "weekly" ? n.rhythm.label : `on ${n.rhythm.label}`}.`
  : `${n.group_name} usually goes out ${n.rhythm.label}.`;
const noticedBody = (n: Noticed) => `It's been ${weeks(n.rhythm.days_since ?? 0)} since you last went out, and nothing's planned.`;

function useNoticed(userId: string) {
  const [items, setItems] = useState<Noticed[] | null>(null);       // null until loaded
  const [, rerender] = useState(0);              // after Not now, look again for the next one
  useFocusEffect(useCallback(() => { getNoticed(userId).then(setItems).catch(() => setItems([])); }, [userId]));
  const store = typeof localStorage !== "undefined" ? localStorage : null;
  const shown = (items ?? []).find((n) => !store?.getItem(NOTICED_KEY(userId, n)));
  const dismiss = () => { if (shown) store?.setItem(NOTICED_KEY(userId, shown), "1"); rerender((n) => n + 1); };
  return { noticed: shown, loaded: items !== null, dismiss };
}

const HERO = require("../../assets/moods/tapas-wine.jpg");
// the design's Quick ideas: tapping one types the idea into your private chat (bundled pictures, see CREDITS.md)
const QUICK_IDEAS: { label: string; bg: string; source: number }[] = [
  { label: "Dinner this week?", bg: "#5a2e1e", source: require("../../assets/onboarding/french.jpg") },
  { label: "Drinks tonight", bg: "#2a1f1a", source: require("../../assets/onboarding/bars.jpg") },
  { label: "Weekend coffee", bg: "#6a5a3a", source: require("../../assets/onboarding/coffee-dessert.jpg") },
  { label: "Game night in", bg: "#3a2a4a", source: require("../../assets/onboarding/game-nights.jpg") },
  { label: "Something new", bg: "#2a3a3a", source: require("../../assets/onboarding/concerts.jpg") },
];

const STATUS: Record<string, [string, string, string]> = {         // label, background, text
  booked: ["Booked", "#DDECE0", "#2F7A4D"],
  ready_to_book: ["Ready to book", "#F4E1C0", "#A36218"],
  planning: ["Planning", "#F8E3D2", "#5A1A04"],
  draft: ["Draft", "#EBDDC4", "#3F362E"],
};

export default function HomeScreen({ userId, userName, onStartChat, onOpenPlan, onViewAll, onSetUpPrefs, onStartPlan, onOpenCurated, onGoToEvent, onPlanInGroup }: Props) {
  const startPlan = onStartPlan ?? (() => onStartChat());
  const setUp = useSetUpOffer(userId);
  const { noticed, loaded: noticedLoaded, dismiss: dismissNoticed } = useNoticed(userId);
  // One card (2026-11-03): "SeatAll noticed" carries that group's curated events; with nothing noticed it's the picks
  const curated = useCurated(userId, noticed?.group_id, noticedLoaded);
  const firstPicks = curated.sections.find((x) => x.events.length > 0);
  const noticedPicks = noticed ? curated.sections.find((x) => x.group_id === noticed.group_id && x.events.length > 0) : undefined;
  const s = useStyles();
  const { colors } = useTheme();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [plansError, setPlansError] = useState(false);

  // your plans, re-read on every visit to Home
  const loadPlans = useCallback(() => {
    let alive = true;
    setPlansError(false);
    getMyPlans(userId)
      .then((p) => alive && setPlans(p))
      .catch(() => { if (alive) { setPlans([]); setPlansError(true); } });
    return () => { alive = false; };
  }, [userId]);
  useFocusEffect(loadPlans);

  const firstName = userName?.split(" ")[0];
  // the next plan: the soonest one with a time, else the newest without one
  const upcoming = (plans ?? []).filter((p) => !p.is_past);
  const next = [...upcoming].sort((a, b) => (a.start_at ?? "9999").localeCompare(b.start_at ?? "9999"))[0];

  return (
    <ScrollView style={s.scroll} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      {/* the photo hero */}
      <View style={s.hero}>
        <Image source={HERO} style={StyleSheet.absoluteFill} contentFit="cover" />
        <LinearGradient colors={["rgba(28,21,18,0.05)", "rgba(28,21,18,0.85)"]} locations={[0.2, 1]} style={StyleSheet.absoluteFill} />
        <View style={{ gap: spacing.md }}>
          <Text style={s.heroTitle}>Hey{firstName ? ` ${firstName}` : ""},{"\n"}ready for a <Text style={s.heroEm}>gathering?</Text></Text>
          <Pressable onPress={startPlan} style={({ pressed }) => [s.heroBtn, pressed && { backgroundColor: colors.brandSecondary }]} testID="home-start-plan">
            <Text style={s.heroBtnText}>Start a plan</Text>
            <Feather name="arrow-right" size={16} color="#FFFFFF" />
          </Pressable>
        </View>
      </View>

      {setUp.show && !!onSetUpPrefs && (
        <Card style={s.setUp} testID="home-setup-prefs">
          <View style={{ flexDirection: "row", gap: spacing.md, alignItems: "center" }}>
            <Feather name="sliders" size={20} color={colors.brandPrimary} />
            <View style={{ flex: 1 }}>
              <Body weight="semibold">Set up your preferences</Body>
              <Body muted style={{ fontSize: 13 }}>A few quick questions so SeatAll picks places that suit you.</Body>
            </View>
          </View>
          <View style={{ flexDirection: "row", gap: spacing.sm }}>
            <Button title="Start" small icon="arrow-right" onPress={onSetUpPrefs} testID="home-setup-start" />
            <Button title="Not now" small variant="outline" onPress={setUp.dismiss} />
          </View>
        </Card>
      )}

      {/* One card (2026-11-03). SeatAll noticed: a group past its usual rhythm with nothing planned (readiness plan C7),
          with that group's curated events, each with Let's go, and "Something else" for anything else. Nothing
          noticed: the curated picks (C6). Never two cards that both ask you to plan. */}
      {!!noticed ? (
        <View style={s.noticed} testID="home-noticed">
          <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
            <View style={s.dashedMark}><Text style={s.dashedMarkText}>S</Text></View>
            <Text style={[s.kicker, { color: colors.brandPrimary }]}>SeatAll noticed</Text>
            <View style={{ flex: 1 }} />
            <Pressable onPress={dismissNoticed} hitSlop={8} accessibilityLabel="Dismiss" testID="home-noticed-dismiss">
              <Feather name="x" size={16} color={colors.faint} />
            </Pressable>
          </View>
          <Text style={s.noticedTitle}>{noticedTitle(noticed)}</Text>
          <Text style={s.noticedBody}>
            {noticedBody(noticed)}{noticedPicks ? " Here's what's on:" : curated.status === "loading" ? "" : " Want to float something?"}
          </Text>
          {curated.status === "loading" ? <Skeleton height={190} /> : !!noticedPicks && (
            <>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.smd }} testID="home-noticed-picks">
                {noticedPicks.events.map((e) => <CuratedEventCard key={e.id} event={e} onGo={() => onGoToEvent?.(noticedPicks, e)} />)}
              </ScrollView>
            </>
          )}
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.md }}>
            <AvatarStack people={noticed.faces.map((n) => ({ name: n, avatar_tone: toneFor(n) }))} size={28} max={4} />
            <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.lg }}>
              {!!noticedPicks && !!onOpenCurated && (
                <Pressable onPress={onOpenCurated} hitSlop={12} testID="home-curated-all"><Text style={s.link}>See all</Text></Pressable>
              )}
              {!!onPlanInGroup && !!noticed.conversation_id && (noticedPicks ? (
                <Pressable onPress={() => onPlanInGroup(noticed)} hitSlop={12} testID="home-noticed-plan"
                  accessibilityLabel="Something else: opens the group chat with @SeatAll typed in">
                  <Text style={s.link}>Something else ›</Text>
                </Pressable>
              ) : curated.status !== "loading" && (
                <Button title="Plan something" small onPress={() => onPlanInGroup(noticed)} testID="home-noticed-plan" />
              ))}
            </View>
          </View>
        </View>
      ) : (
      <View style={s.section}>
        <View style={s.sectionHead}>
          <Feather name="star" size={12} color={colors.muted} />
          <Text style={[s.kicker, { flex: 1 }]}>{firstPicks ? `Picked ${sectionTitle(firstPicks).toLowerCase()}` : "SeatAll curated discovery"}</Text>
          {!!firstPicks && !!onOpenCurated && <Pressable onPress={onOpenCurated} hitSlop={8} testID="home-curated-all"><Text style={s.link}>See all</Text></Pressable>}
        </View>
        {curated.status === "loading" ? <Skeleton height={190} /> : firstPicks ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.smd }} testID="home-curated">
            {firstPicks.events.map((e) => <CuratedEventCard key={e.id} event={e} onGo={() => onGoToEvent?.(firstPicks, e)} />)}
          </ScrollView>
        ) : (
          <View style={s.curated} testID="home-curated">
            <View style={s.curatedGlow} />
            <Text style={s.curatedTitle}>Nights out, picked for your groups.</Text>
            <Text style={s.curatedSub}>{curated.status === "ok" ? "Nothing on the events list for the next two weeks yet." : "The events list isn't reachable right now."}</Text>
          </View>
        )}
      </View>
      )}

      {/* Quick ideas */}
      <View style={{ gap: spacing.smd }}>
        <Text style={[s.kicker, { paddingHorizontal: spacing.lg }]}>Quick ideas</Text>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.smd, paddingHorizontal: spacing.lg }}>
          {QUICK_IDEAS.map((q) => (
            <Pressable key={q.label} onPress={() => onStartChat(q.label.replace("?", ""))} style={[s.idea, { backgroundColor: q.bg }]} testID={`home-idea-${q.label}`}
              accessibilityLabel={`${q.label}: opens your private chat with this typed in`}>
              <Image source={q.source} style={StyleSheet.absoluteFill} contentFit="cover" />
              <LinearGradient colors={["rgba(0,0,0,0)", "rgba(0,0,0,0.6)"]} locations={[0.3, 1]} style={StyleSheet.absoluteFill} />
              <Text style={s.ideaText}>{q.label}</Text>
            </Pressable>
          ))}
        </ScrollView>
      </View>

      {/* Coming up: your next plan */}
      <View style={s.section}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
          <Text style={s.kicker}>Coming up</Text>
          {!!onViewAll && <Pressable onPress={onViewAll} hitSlop={8} style={{ height: 32, justifyContent: "center" }}><Text style={s.link}>All plans</Text></Pressable>}
        </View>
        {plans === null ? <Skeleton height={200} /> : plansError ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>Couldn't load your plans.</Body>
            <Button title="Try again" variant="secondary" small onPress={loadPlans} />
          </Card>
        ) : !next ? (
          <Card style={{ alignItems: "center", gap: spacing.md }}>
            <Body muted style={{ textAlign: "center" }}>No plans yet. Start one here, or open a group and type @SeatAll.</Body>
            <Button title="Start a plan" small icon="arrow-right" onPress={startPlan} />
          </Card>
        ) : (
          <Pressable onPress={() => onOpenPlan(next)} style={s.next} testID="home-next-plan">
            <PlanCover plan={next} width={900} />
            <LinearGradient colors={["rgba(28,21,18,0.1)", "rgba(28,21,18,0.88)"]} locations={[0.25, 1]} style={StyleSheet.absoluteFill} />
            <View style={s.nextPills}>
              {(() => { const [label, bg, fg] = next.booked ? STATUS.booked : STATUS[next.status] ?? STATUS.planning;
                return <Text style={[s.pill, { backgroundColor: bg, color: fg }]}>{label}</Text>; })()}
              {next.my_rsvp === "pending" && <Text style={[s.pill, { backgroundColor: colors.warning, color: "#FFFFFF" }]}>Are you in?</Text>}
            </View>
            <View style={{ padding: spacing.lg, gap: 6 }}>
              <Text style={s.nextWhen}>{planWhen(next)}</Text>
              <Text style={s.nextTitle} numberOfLines={2}>{planName(next)}</Text>
              <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.sm, marginTop: 4 }}>
                <AvatarStack people={(next.people_names ?? []).map((n) => ({ name: n, avatar_tone: toneFor(n) }))} size={26} ringColor="#241F1B" />
                <Text style={s.nextMeta} numberOfLines={1}>
                  {[placeLine(next), `${next.accepted} of ${next.people} confirmed`].join(" · ")}
                </Text>
              </View>
            </View>
          </Pressable>
        )}
      </View>

      {/* What friends are up to: coming soon */}
      <View style={s.section}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={s.kicker}>What friends are up to</Text>
          <ComingSoon inline />
        </View>
        <View style={s.friendsSoon} testID="home-friends-soon">
          <Feather name="users" size={18} color={colors.muted} />
          <Text style={s.friendsSoonText}>Your friends' plans, as they happen. Not live yet.</Text>
        </View>
      </View>
    </ScrollView>
  );
}

const useStyles = makeStyles((colors) => ({
  scroll: { flex: 1, backgroundColor: colors.surface },
  content: { paddingTop: spacing.mdl, paddingBottom: spacing["3xl"], gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  section: { gap: spacing.smd, paddingHorizontal: spacing.lg },
  sectionHead: { flexDirection: "row", alignItems: "center", gap: 6 },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  link: { fontFamily: fonts.semibold, fontSize: 12.5, color: colors.brandPrimary },
  hero: { marginHorizontal: spacing.lg, borderRadius: radius.xl, overflow: "hidden", minHeight: 230, justifyContent: "flex-end", padding: 18, backgroundColor: "#2a1b14" },
  heroTitle: { fontFamily: fonts.display, fontSize: 34, lineHeight: 35, color: "#FAF0E0" },
  heroEm: { fontFamily: fonts.displayItalic, color: "#F1C6A8" },
  heroBtn: { alignSelf: "flex-start", height: 46, paddingHorizontal: spacing.xlg, borderRadius: radius.mdl - 2, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", gap: spacing.sm },
  heroBtnText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  setUp: { marginHorizontal: spacing.lg, gap: spacing.md, borderWidth: 1, borderColor: colors.peachDeep, backgroundColor: colors.surfaceTertiary },
  noticed: { marginHorizontal: spacing.lg, borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.brandPrimary, backgroundColor: colors.paperDeep, borderRadius: 22, padding: spacing.lg, gap: spacing.smd },
  dashedMark: { width: 30, height: 30, borderRadius: 15, borderWidth: 2, borderStyle: "dashed", borderColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  dashedMarkText: { fontFamily: fonts.displayItalic, fontSize: 18, lineHeight: 20, color: colors.brandPrimary },
  noticedTitle: { fontFamily: fonts.display, fontSize: 24, lineHeight: 27, color: colors.onSurface },
  noticedBody: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  curated: { padding: spacing.lg, borderRadius: radius.xl, overflow: "hidden", backgroundColor: "#1C1917", gap: spacing.md, borderWidth: 1, borderColor: "rgba(67,20,7,0.4)" },
  curatedGlow: { position: "absolute", right: -40, top: -47, width: 160, height: 160, borderRadius: 80, backgroundColor: "rgba(126,40,0,0.3)" },
  curatedTitle: { fontFamily: fonts.display, fontSize: 22, lineHeight: 25, color: "#FFFFFF" },
  curatedSub: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 16, color: "#D6D3D1" },
  idea: { width: 150, height: 110, borderRadius: 18, overflow: "hidden", justifyContent: "flex-end", padding: spacing.md },
  ideaText: { fontFamily: fonts.display, fontSize: 19, lineHeight: 21, color: "#FFFFFF" },
  next: { borderRadius: 22, overflow: "hidden", minHeight: 200, justifyContent: "flex-end", backgroundColor: "#241F1B" },
  nextPills: { position: "absolute", top: 14, left: 14, flexDirection: "row", gap: 6 },
  pill: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", paddingHorizontal: 9, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden" },
  nextWhen: { fontFamily: fonts.semibold, fontSize: 12, color: "#F1C6A8" },
  nextTitle: { fontFamily: fonts.display, fontSize: 28, lineHeight: 30, color: "#FAF0E0" },
  nextMeta: { flexShrink: 1, fontFamily: fonts.regular, fontSize: 12.5, color: "#FAF0E0", opacity: 0.85 },
  friendsSoon: { flexDirection: "row", alignItems: "center", gap: spacing.smd, padding: spacing.lg, borderRadius: 20, backgroundColor: colors.paperDeep, borderWidth: 1, borderStyle: "dashed", borderColor: colors.border },
  friendsSoonText: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, color: colors.muted },
}));
