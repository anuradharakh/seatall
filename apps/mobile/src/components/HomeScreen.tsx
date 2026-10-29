import React, { useState, useEffect } from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  ScrollView,
  StyleSheet,
} from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { AvatarTone } from "../constants/colors";
import { API_BASE_URL } from "../constants/api";
import { getMyPlans } from "../services/chatApi";
import { GroupMember, PlanSummary } from "../types";
import Avatar from "./Avatar";
import PhotoPlaceholder from "./PhotoPlaceholder";
import {
  SparkleIcon,
  ArrowRightIcon,
  ClockIcon,
} from "./Icons";

type Props = {
  userId: string;
  userName?: string;
  onStartChat: (starterText?: string) => void;
  onOpenPlan: (plan: PlanSummary) => void;
  onViewAll?: () => void;           // the Plans tab, "My Plans" (QA P-15)
};

type QuickStart = { label: string; emoji: string; starter: string };

const QUICK_STARTS: QuickStart[] = [
  { label: "Lunch nearby", emoji: "🥪", starter: "Find a good lunch spot nearby" },
  { label: "Drinks tonight", emoji: "🍷", starter: "Find somewhere for drinks tonight" },
  { label: "Brunch Sunday", emoji: "🥞", starter: "Plan brunch this Sunday" },
  { label: "Date night", emoji: "✨", starter: "Plan a date night dinner" },
];

const TONES: AvatarTone[] = ["clay", "peach", "sand", "olive", "sky", "rose"];

// Stable tone per name so the same person looks consistent across screens.
function toneFor(name: string): AvatarTone {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
  return TONES[h % TONES.length];
}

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

function whenText(p: PlanSummary): string {
  if (!p.start_at) return "Time not set yet";
  return new Date(p.start_at).toLocaleString([], {
    weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: p.timezone,
  });
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <Text style={styles.sectionLabel}>{children}</Text>;
}

export default function HomeScreen({ userId, userName, onStartChat, onOpenPlan, onViewAll }: Props) {
  const [draft, setDraft] = useState("");
  const [placeholderIdx, setPlaceholderIdx] = useState(0);
  const [recent, setRecent] = useState<GroupMember[]>([]);
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);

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
  useEffect(() => {
    let alive = true;
    getMyPlans(userId).then((p) => alive && setPlans(p)).catch(() => alive && setPlans([]));
    return () => { alive = false; };
  }, [userId]);

  const submit = () => onStartChat(draft.trim() || undefined);

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
      keyboardShouldPersistTaps="handled"
    >
      {/* Greeting */}
      <Text style={styles.kicker}>
        WELCOME BACK{userName ? `, ${userName.toUpperCase()}` : ""}
      </Text>
      <Text style={styles.title}>
        What's the{" "}
        <Text style={styles.titleAccent}>plan</Text>?
      </Text>

      {/* The big input */}
      <View style={styles.inputCard}>
        <View style={styles.inputLabelRow}>
          <SparkleIcon color={COLORS.primary} size={14} />
          <Text style={styles.inputLabel}>Ask SeatAll anything</Text>
        </View>

        <TextInput
          style={styles.input}
          value={draft}
          onChangeText={setDraft}
          placeholder={PLACEHOLDERS[placeholderIdx]}
          placeholderTextColor={COLORS.faint}
          multiline
          textAlignVertical="top"
          returnKeyType="send"
          onSubmitEditing={submit}
          blurOnSubmit
        />

        <View style={styles.inputFooter}>
          <View style={styles.inputTags} />
          <Pressable style={styles.submitBtn} onPress={submit}>
            <ArrowRightIcon color="#fff" size={18} />
          </Pressable>
        </View>
      </View>

      {/* Quick starts */}
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={styles.quickRow}
        contentContainerStyle={styles.quickRowContent}
      >
        {QUICK_STARTS.map((q) => (
          <Pressable
            key={q.label}
            style={styles.quickChip}
            onPress={() => onStartChat(q.starter)}
          >
            <Text style={styles.quickEmoji}>{q.emoji}</Text>
            <Text style={styles.quickLabel}>{q.label}</Text>
          </Pressable>
        ))}
      </ScrollView>

      {/* Your plans: real plans from the database */}
      <View style={styles.section}>
        <View style={styles.sectionHead}>
          <SectionLabel>{plans && plans.length > 1 ? "Your plans" : "Active plan"}</SectionLabel>
          {!!onViewAll && !!plans?.length && (
            <Pressable onPress={onViewAll} hitSlop={8}><Text style={styles.viewAll}>View all</Text></Pressable>
          )}
        </View>
        {plans === null ? null : plans.length === 0 ? (
          <Text style={styles.recentEmpty}>
            No plans yet. Ask SeatAll above, or open a group and type @SeatAll.
          </Text>
        ) : (
          plans.slice(0, 3).map((p) => (
            <Pressable key={p.id} style={[styles.planRow, { marginBottom: 10 }]} onPress={() => onOpenPlan(p)}>
              <PhotoPlaceholder label="venue" tone={p.booked ? "sage" : "warm"} radius={14} style={styles.planPhoto} />
              <View style={styles.planBody}>
                <Text style={styles.planTitle} numberOfLines={1}>{p.venue_name || p.title || "Plan in progress"}</Text>
                <View style={styles.planMetaRow}>
                  <ClockIcon color={COLORS.muted} size={13} />
                  <Text style={styles.planMeta} numberOfLines={1}> {whenText(p)}</Text>
                </View>
                {p.my_rsvp === "pending" && !p.is_past && (
                  <Text style={styles.answerChip}>Your answer needed</Text>
                )}
                <Text style={styles.planConfirmText}>
                  {p.booked ? `Booked ✓${p.confirmation_number ? ` · ${p.confirmation_number}` : ""}` : `${p.accepted}/${p.people} confirmed`}
                  {p.group_name ? ` · ${p.group_name}` : ""}
                </Text>
              </View>
              <ArrowRightIcon color={COLORS.primary} size={18} />
            </Pressable>
          ))
        )}
      </View>

      {/* Recently planned with */}
      <View style={styles.section}>
        <SectionLabel>Recently planned with</SectionLabel>
        {recent.length > 0 ? (
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            style={styles.friendsRow}
            contentContainerStyle={styles.friendsRowContent}
          >
            {recent.map((p) => (
              <Pressable
                key={p.user_id}
                style={styles.friend}
                onPress={() => onStartChat(`Plan something with ${p.name}`)}
              >
                <Avatar name={p.name} size={52} tone={toneFor(p.name)} ring />
                <Text style={styles.friendName}>{p.name}</Text>
              </Pressable>
            ))}
          </ScrollView>
        ) : (
          <Text style={styles.recentEmpty}>
            People you plan with will show up here.
          </Text>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 18, paddingBottom: 96 },

  // Greeting
  kicker: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 1.4,
  },
  title: {
    fontFamily: FONT.display,
    fontSize: 38,
    lineHeight: 40,
    color: COLORS.text,
    letterSpacing: -0.6,
    marginTop: 10,
  },
  titleAccent: {
    fontFamily: FONT.displayItalic,
    color: COLORS.primary,
  },

  // Big input
  inputCard: {
    backgroundColor: COLORS.paperDeep,
    borderRadius: 24,
    borderWidth: 1,
    borderColor: COLORS.border,
    padding: 16,
    marginTop: 18,
  },
  inputLabelRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 7,
    marginBottom: 8,
  },
  inputLabel: {
    fontFamily: FONT.semibold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },
  input: {
    fontFamily: FONT.regular,
    fontSize: 16.5,
    lineHeight: 24,
    color: COLORS.text,
    minHeight: 70,
    letterSpacing: -0.15,
    padding: 0,
  },
  inputFooter: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: 12,
    paddingTop: 12,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: COLORS.border,
  },
  inputTags: { flexDirection: "row", gap: 6 },
  submitBtn: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
  },

  // Quick starts
  quickRow: { marginTop: 14, marginHorizontal: -18 },
  quickRowContent: { paddingHorizontal: 18, gap: 8 },
  quickChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 999,
    paddingVertical: 8,
    paddingLeft: 10,
    paddingRight: 14,
  },
  quickEmoji: { fontSize: 14 },
  quickLabel: { fontFamily: FONT.medium, fontSize: 13, color: COLORS.inkSoft },

  // Sections
  section: { marginTop: 22 },
  sectionLabel: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.muted,
    letterSpacing: 1.2,
    textTransform: "uppercase",
  },

  // Active plan
  planRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 22,
    padding: 14,
    marginTop: 8,
  },
  planPhoto: { width: 58, height: 58 },
  planBody: { flex: 1, minWidth: 0 },
  planTitle: {
    fontFamily: FONT.display,
    fontSize: 19,
    color: COLORS.text,
    letterSpacing: -0.2,
  },
  planMetaRow: { flexDirection: "row", alignItems: "center", marginTop: 4 },
  planMeta: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.muted },
  planConfirm: { flexDirection: "row", alignItems: "center", marginTop: 7 },
  sectionHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  viewAll: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary, textDecorationLine: "underline" },
  answerChip: { alignSelf: "flex-start", marginTop: 4, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: COLORS.amberSoft, color: COLORS.amber, fontFamily: FONT.bold, fontSize: 11 },
  planConfirmText: {
    fontFamily: FONT.semibold,
    fontSize: 11,
    color: COLORS.good,
    marginLeft: 6,
  },

  // Recently planned with
  friendsRow: { marginHorizontal: -18, marginTop: 10 },
  friendsRowContent: { paddingHorizontal: 18, gap: 14 },
  friend: { alignItems: "center", width: 60 },
  friendName: {
    fontFamily: FONT.semibold,
    fontSize: 12,
    color: COLORS.text,
    marginTop: 6,
  },
  recentEmpty: {
    fontFamily: FONT.regular,
    fontSize: 13,
    color: COLORS.muted,
    marginTop: 8,
  },
});
