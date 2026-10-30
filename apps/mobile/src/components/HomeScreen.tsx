import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getMyPlans, getMyPreferences } from "../services/chatApi";
import { GroupMember, PlanSummary } from "../types";
import { planWhen, PlanCard } from "./cards";
import { Avatar, Body, Button, Card, Display, Kicker, SectionLabel, Skeleton, toneFor } from "./ui";

type Props = {
  userId: string;
  userName?: string;
  onStartChat: (starterText?: string) => void;
  onOpenPlan: (plan: PlanSummary) => void;
  onViewAll?: () => void;           // the Plans tab, "My Plans" (QA P-15)
  onSetUpPrefs?: () => void;        // onboarding, offered to someone who has answered nothing (B4b)
};

type IconName = React.ComponentProps<typeof Feather>["name"];

// The "Set up your preferences" card: only for someone who has answered nothing yet (all seven open, none
// declined), until they tap Not now (remembered in this browser). Re-checked on coming back to Home.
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
type QuickStart = { label: string; icon: IconName; starter: string };

const QUICK_STARTS: QuickStart[] = [
  { label: "Lunch nearby", icon: "sun", starter: "Find a good lunch spot nearby" },
  { label: "Drinks tonight", icon: "moon", starter: "Find somewhere for drinks tonight" },
  { label: "Brunch Sunday", icon: "sunrise", starter: "Plan brunch this Sunday" },
  { label: "Date night", icon: "heart", starter: "Plan a date night dinner" },
];

// Example prompts that cycle through the input placeholder to hint at what you can ask.
const PLACEHOLDERS = [
  "Dinner with Beste & Minhae Saturday around 7, somewhere with vegan options",
  "Cocktail bars for drinks tonight",
  "Brunch with the SeatAll team this Sunday",
  "A cozy coffee shop to catch up with Anu",
  "Casual Japanese dinner for 4, under $40 each",
  "Date night — somewhere quiet and Italian",
];

const PLACEHOLDER_INTERVAL = 3500;

export default function HomeScreen({ userId, userName, onStartChat, onOpenPlan, onViewAll, onSetUpPrefs }: Props) {
  const setUp = useSetUpOffer(userId);
  const s = useStyles();
  const { colors } = useTheme();
  const [draft, setDraft] = useState("");
  const [placeholderIdx, setPlaceholderIdx] = useState(0);
  const [recent, setRecent] = useState<GroupMember[]>([]);
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [plansError, setPlansError] = useState(false);

  // Cycle the placeholder while the input is empty; pause once the user types.
  useEffect(() => {
    if (draft) return;
    const id = setInterval(() => {
      setPlaceholderIdx((i) => (i + 1) % PLACEHOLDERS.length);
    }, PLACEHOLDER_INTERVAL);
    return () => clearInterval(id);
  }, [draft]);

  // Load the people you've most recently planned with (refreshes on each visit).
  useEffect(() => {
    let alive = true;
    fetch(`${API_BASE_URL}/users/${userId}/recent-contacts`)
      .then((res) => res.json())
      .then((data: GroupMember[]) => {
        if (alive) setRecent(Array.isArray(data) ? data : []);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [userId]);

  // The plans this person is in (refreshes on each visit to Home).
  const loadPlans = useCallback(() => {
    let alive = true;
    setPlansError(false);
    setPlans(null);
    getMyPlans(userId)
      .then((p) => alive && setPlans(p))
      .catch(() => { if (alive) { setPlans([]); setPlansError(true); } });
    return () => { alive = false; };
  }, [userId]);
  useEffect(() => loadPlans(), [loadPlans]);

  const submit = () => onStartChat(draft.trim() || undefined);
  const firstName = userName?.split(" ")[0];
  const next = plans?.find((p) => p.start_at && !p.is_past);

  return (
    <ScrollView style={s.scroll} contentContainerStyle={s.content} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
      {/* Start a plan: tell SeatAll in your own words */}
      <View style={s.cta}>
        <Kicker style={s.ctaKicker}>Welcome back{firstName ? `, ${firstName}` : ""}</Kicker>
        <Display style={s.ctaTitle}>Ready for a gathering?</Display>
        <Body style={s.ctaSub}>Tell SeatAll who, when and the mood. It finds the place.</Body>
        <View style={s.inputWrap}>
          <TextInput
            style={s.input}
            value={draft}
            onChangeText={setDraft}
            placeholder={PLACEHOLDERS[placeholderIdx]}
            placeholderTextColor={colors.faint}
            multiline
            textAlignVertical="top"
            returnKeyType="send"
            onSubmitEditing={submit}
            blurOnSubmit
          />
          <Pressable style={s.submit} onPress={submit} accessibilityLabel="Start a plan">
            <Feather name="arrow-right" size={18} color={colors.onBrandPrimary} />
          </Pressable>
        </View>
      </View>

      {setUp.show && !!onSetUpPrefs && (
        <Card style={s.setUp} testID="home-setup-prefs">
          <View style={{ flexDirection: "row", gap: spacing.md, alignItems: "center" }}>
            <Feather name="sliders" size={20} color={colors.brandPrimary} />
            <View style={{ flex: 1 }}>
              <Body weight="semibold">Set up your preferences</Body>
              <Body muted style={{ fontSize: 13 }}>A few quick questions so SeatAll picks places that suit you. Skip any of them.</Body>
            </View>
          </View>
          <View style={{ flexDirection: "row", gap: spacing.sm }}>
            <Button title="Start" small icon="arrow-right" onPress={onSetUpPrefs} testID="home-setup-start" />
            <Button title="Not now" small variant="outline" onPress={setUp.dismiss} />
          </View>
        </Card>
      )}

      {/* Quick starts */}
      <View>
        <SectionLabel>Quick starts</SectionLabel>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.md }}>
          {QUICK_STARTS.map((q) => (
            <Pressable key={q.label} style={s.quick} onPress={() => onStartChat(q.starter)}>
              <View style={s.quickIcon}><Feather name={q.icon} size={18} color={colors.brandPrimary} /></View>
              <Text style={s.quickLabel}>{q.label}</Text>
            </Pressable>
          ))}
        </ScrollView>
      </View>

      {/* Your plans: real plans from the database */}
      <View>
        <SectionLabel action={onViewAll && plans?.length ? "View all" : undefined} onAction={onViewAll}>
          {plans && plans.length > 1 ? "In-progress plans" : "Active plan"}
        </SectionLabel>
        {plans === null ? (
          <View style={{ gap: spacing.md }}><Skeleton height={150} /><Skeleton height={150} /></View>
        ) : plansError ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>Couldn't load your plans.</Body>
            <Button title="Try again" variant="secondary" small onPress={loadPlans} />
          </Card>
        ) : plans.length === 0 ? (
          <Card style={{ alignItems: "center", gap: spacing.md }}>
            <Body muted style={{ textAlign: "center" }}>No plans yet. Ask SeatAll above, or open a group and type @SeatAll.</Body>
            <Button title="Start a plan" small icon="arrow-right" onPress={() => onStartChat()} />
          </Card>
        ) : (
          <View style={{ gap: spacing.md }}>
            {plans.slice(0, 3).map((p) => <PlanCard key={p.id} plan={p} onPress={() => onOpenPlan(p)} />)}
          </View>
        )}
      </View>

      {/* Recently planned with */}
      <View>
        <SectionLabel>Recently planned with</SectionLabel>
        <Card style={{ paddingVertical: spacing.md }}>
          {recent.length > 0 ? (
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.lg }}>
              {recent.map((p) => (
                <Pressable key={p.user_id} style={s.friend} onPress={() => onStartChat(`Plan something with ${p.name}`)}>
                  <Avatar name={p.name} tone={toneFor(p.name)} size={48} ring />
                  <Text style={s.friendName} numberOfLines={1}>{p.name}</Text>
                </Pressable>
              ))}
            </ScrollView>
          ) : (
            <Body muted>People you plan with will show up here.</Body>
          )}
        </Card>
      </View>

      {next ? <Kicker style={{ textAlign: "center" }}>Next up · {planWhen(next)}</Kicker> : null}
    </ScrollView>
  );
}

const useStyles = makeStyles((colors) => ({
  scroll: { flex: 1 },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xl },
  setUp: { gap: spacing.md, borderWidth: 1, borderColor: colors.peachDeep, backgroundColor: colors.surfaceTertiary },
  cta: { backgroundColor: colors.brandPrimary, borderRadius: radius.lg, padding: spacing.xl, gap: spacing.sm },
  ctaKicker: { color: colors.onBrandPrimary, opacity: 0.8 },
  ctaTitle: { color: colors.onBrandPrimary, fontSize: 32, lineHeight: 36 },
  ctaSub: { color: colors.onBrandPrimary, opacity: 0.85, fontSize: 14 },
  inputWrap: {
    marginTop: spacing.sm, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md,
    flexDirection: "row", alignItems: "flex-end", padding: spacing.sm, gap: spacing.sm,
  },
  input: { flex: 1, minHeight: 56, fontFamily: fonts.regular, fontSize: 15, lineHeight: 21, color: colors.onSurface, padding: spacing.sm },
  submit: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.brandSecondary, alignItems: "center", justifyContent: "center" },
  quick: {
    width: 132, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1,
    borderColor: colors.hairSoft, padding: spacing.md, gap: spacing.sm,
  },
  quickIcon: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  quickLabel: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  friend: { alignItems: "center", gap: 6, width: 64 },
  friendName: { fontFamily: fonts.medium, fontSize: 12, color: colors.inkSoft },
}));
