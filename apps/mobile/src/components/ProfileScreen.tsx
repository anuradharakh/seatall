import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable, Linking, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { getMyPlans, getSuggestions, resolveSuggestion } from "../services/chatApi";
import { CalendarStatus, GoogleCalendar, disconnectCalendar, getCalendarStatus, getCalendars, selectCalendars, startCalendarConnect } from "../services/calendarApi";
import { PlanSummary, Suggestion, User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import { PrimaryButton, GhostButton } from "./Buttons";
import { CalendarIcon } from "./Icons";

type Props = {
  user: User;
  onSwitchAccount: () => void;
  onLogout: () => void;
  onOpenPlan?: (plan: PlanSummary) => void;
};

// Plans whose time has gone by (they left Home): tap to look back, read-only.
function PastPlans({ userId, onOpen }: { userId: string; onOpen?: (plan: PlanSummary) => void }) {
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  useEffect(() => { getMyPlans(userId, true).then(setPlans).catch(() => setPlans([])); }, [userId]);
  if (!plans || plans.length === 0) return null;
  return (
    <View style={styles.pastCard}>
      <Text style={styles.pastLabel}>PAST PLANS</Text>
      {plans.map((p) => (
        <Pressable key={p.id} onPress={() => onOpen?.(p)} style={styles.pastRow}>
          <Text style={styles.pastTitle} numberOfLines={1}>{p.venue_name || p.title || "A plan"}</Text>
          <Text style={styles.pastMeta} numberOfLines={1}>
            {p.start_at ? new Date(p.start_at).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", timeZone: p.timezone }) : ""}
            {p.group_name ? ` · ${p.group_name}` : ""}{p.booked ? " · booked" : ""}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}

function PrefSection({
  label,
  values,
  variant = "solid",
}: {
  label: string;
  values?: (string | number)[];
  variant?: "solid" | "outline";
}) {
  if (!values || values.length === 0) return null;
  return (
    <View style={styles.prefBlock}>
      <Text style={styles.prefLabel}>{label}</Text>
      <View style={styles.prefChips}>
        {values.map((v) => (
          <Chip key={String(v)} variant={variant} size="sm">
            {String(v)}
          </Chip>
        ))}
      </View>
    </View>
  );
}

// "Save to profile?" — things you said in chat that SeatAll isn't sure should become permanent.
function SuggestionsBlock({ userId }: { userId: string }) {
  const [items, setItems] = useState<Suggestion[]>([]);
  const load = () => getSuggestions(userId).then(setItems).catch(() => {});
  useEffect(() => { load(); }, [userId]);
  if (items.length === 0) return null;

  const answer = async (id: string, accept: boolean) => {
    await resolveSuggestion(userId, id, accept).catch(() => {});
    load();
  };

  return (
    <View style={sugStyles.card}>
      <Text style={sugStyles.title}>Save to profile?</Text>
      {items.map((s) => (
        <View key={s.id} style={sugStyles.row}>
          <Text style={sugStyles.quote}>“{s.quote}”</Text>
          <Text style={sugStyles.what}>{s.field.replace(/_/g, " ")}: {s.value}</Text>
          <View style={sugStyles.buttons}>
            <Pressable style={sugStyles.save} onPress={() => answer(s.id, true)}><Text style={sugStyles.saveText}>Save</Text></Pressable>
            <Pressable style={sugStyles.skip} onPress={() => answer(s.id, false)}><Text style={sugStyles.skipText}>Not now</Text></Pressable>
          </View>
        </View>
      ))}
    </View>
  );
}

const sugStyles = StyleSheet.create({
  card: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14, marginBottom: 14 },
  title: { fontFamily: FONT.display, fontSize: 18, color: COLORS.text, marginBottom: 6 },
  row: { paddingVertical: 8, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: COLORS.hairSoft },
  quote: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.inkSoft },
  what: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.text, marginTop: 2 },
  buttons: { flexDirection: "row", gap: 8, marginTop: 8 },
  save: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, backgroundColor: COLORS.primary },
  saveText: { fontFamily: FONT.bold, fontSize: 12, color: "#fff" },
  skip: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  skipText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.muted },
});

export default function ProfileScreen({ user, onSwitchAccount, onLogout, onOpenPlan }: Props) {
  const p = user.preferences;

  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calError, setCalError] = useState<string>("");

  const [calendars, setCalendars] = useState<GoogleCalendar[]>([]);

  const fetchStatus = () => {
    getCalendarStatus(user.user_id).then(setCal).catch(() => {});
  };

  useEffect(fetchStatus, [user.user_id]);

  // When connected, list the person's calendars so they can choose which ones count.
  useEffect(() => {
    if (!cal?.connected) { setCalendars([]); return; }
    getCalendars(user.user_id).then(setCalendars).catch((e) => setCalError(e.message));
  }, [cal?.connected, user.user_id]);

  const connect = async () => {
    setCalError("");
    const problem = await startCalendarConnect(user.user_id);
    if (problem) setCalError(problem);
  };

  const disconnect = async () => {
    await disconnectCalendar(user.user_id);
    fetchStatus();
  };

  const toggle = async (id: string) => {
    const next = calendars.map((c) => (c.id === id ? { ...c, selected: !c.selected } : c));
    const chosen = next.filter((c) => c.selected).map((c) => c.id);
    if (chosen.length === 0) { setCalError("Keep at least one calendar selected."); return; }
    setCalError("");
    setCalendars(next);
    try { await selectCalendars(user.user_id, chosen); } catch (e: any) { setCalError(e.message); fetchStatus(); }
  };

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      <View style={styles.head}>
        <Avatar name={user.name} size={72} tone="clay" />
        <Text style={styles.name}>{user.name}</Text>
        <Text style={styles.memberType}>{user.member_type.replace(/_/g, " ")}</Text>
        {!!user.email && <Text style={styles.email}>{user.email}</Text>}
      </View>

      <SuggestionsBlock userId={user.user_id} />

      {/* Google Calendar */}
      <View style={styles.calCard}>
        <View style={styles.calHead}>
          <CalendarIcon color={COLORS.primary} size={18} />
          <Text style={styles.calTitle}>Google Calendar</Text>
        </View>

        {cal?.connected ? (
          <>
            <Text style={styles.calConnected}>
              Connected{cal.email ? ` · ${cal.email}` : ""}
            </Text>
            <Text style={styles.calSub}>
              SeatAll only sees when you're busy, never event details. Choose the calendars that count:
            </Text>
            {calendars.map((c) => (
              <Pressable key={c.id} onPress={() => toggle(c.id)} style={styles.calRow}>
                <View style={[styles.calBox, c.selected && styles.calBoxOn]}>{c.selected && <Text style={styles.calTick}>✓</Text>}</View>
                <Text style={styles.calName} numberOfLines={1}>{c.summary}{c.primary ? " (primary)" : ""}</Text>
              </Pressable>
            ))}
            <GhostButton onPress={disconnect} style={styles.calBtn}>
              Disconnect
            </GhostButton>
          </>
        ) : cal?.needs_reconnect ? (
          <>
            <Text style={styles.calErr}>
              Your connection{cal.email ? ` (${cal.email})` : ""} expired, so SeatAll can't see when you're free.
            </Text>
            <PrimaryButton onPress={connect} style={styles.calBtn}>
              Reconnect Google Calendar
            </PrimaryButton>
            <Pressable onPress={fetchStatus} hitSlop={8}>
              <Text style={styles.calRefresh}>I've reconnected — refresh</Text>
            </Pressable>
          </>
        ) : (
          <>
            <Text style={styles.calSub}>
              {cal?.configured === false
                ? "Calendar sync isn't configured on the server yet."
                : "Connect your calendar so SeatAll can find times that actually work — for you or your whole group."}
            </Text>
            <PrimaryButton
              onPress={connect}
              disabled={cal?.configured === false}
              style={styles.calBtn}
            >
              Connect Google Calendar
            </PrimaryButton>
            <Pressable onPress={fetchStatus} hitSlop={8}>
              <Text style={styles.calRefresh}>I've connected — refresh</Text>
            </Pressable>
          </>
        )}

        {!!calError && <Text style={styles.calErr}>{calError}</Text>}
      </View>

      {p && (
        <View style={styles.card}>
          <Text style={styles.cardLabel}>Your preferences</Text>
          <PrefSection label="Cuisines" values={p.cuisines} />
          <PrefSection label="Dietary" values={p.dietary} />
          <PrefSection label="Vibe" values={p.vibe} />
          <PrefSection label="Avoid" values={p.avoid} variant="outline" />
          {p.budget_per_person != null && (
            <PrefSection label="Budget" values={[`$${p.budget_per_person} / person`]} variant="outline" />
          )}
          {p.max_distance_miles != null && (
            <PrefSection label="Max distance" values={[`${p.max_distance_miles} mi`]} variant="outline" />
          )}
        </View>
      )}

      <PastPlans userId={user.user_id} onOpen={onOpenPlan} />

      <View style={styles.actions}>
        <PrimaryButton onPress={onSwitchAccount}>Switch account</PrimaryButton>
        <GhostButton onPress={onLogout} style={styles.logout}>
          Log out
        </GhostButton>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 18, paddingBottom: 96 },

  head: { alignItems: "center", marginBottom: 18 },
  name: {
    fontFamily: FONT.display,
    fontSize: 28,
    color: COLORS.text,
    letterSpacing: -0.4,
    marginTop: 12,
  },
  memberType: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginTop: 4,
  },
  email: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted, marginTop: 6 },

  pastCard: { backgroundColor: COLORS.card, borderRadius: 22, borderWidth: 1, borderColor: COLORS.border, padding: 18, marginTop: 14 },
  pastLabel: { fontFamily: FONT.bold, fontSize: 11, color: COLORS.muted, letterSpacing: 1.2, marginBottom: 6 },
  pastRow: { paddingVertical: 10, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: COLORS.border },
  pastTitle: { fontFamily: FONT.semibold, fontSize: 14, color: COLORS.text },
  pastMeta: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted, marginTop: 2 },
  card: {
    backgroundColor: COLORS.card,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: COLORS.border,
    padding: 18,
  },
  cardLabel: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.muted,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginBottom: 6,
  },
  prefBlock: { marginTop: 12 },
  prefLabel: {
    fontFamily: FONT.medium,
    fontSize: 12.5,
    color: COLORS.inkSoft,
    marginBottom: 6,
  },
  prefChips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },

  actions: { marginTop: 22, gap: 10 },
  logout: { borderColor: COLORS.border },

  // Google Calendar
  calCard: {
    backgroundColor: COLORS.card,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: COLORS.border,
    padding: 18,
    marginTop: 14,
  },
  calHead: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 8 },
  calTitle: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.text },
  calConnected: {
    fontFamily: FONT.semibold,
    fontSize: 13,
    color: COLORS.good,
    marginBottom: 2,
  },
  calSub: {
    fontFamily: FONT.regular,
    fontSize: 13,
    lineHeight: 19,
    color: COLORS.muted,
    marginBottom: 12,
  },
  calBtn: { marginTop: 2 },
  calRefresh: {
    fontFamily: FONT.medium,
    fontSize: 12.5,
    color: COLORS.primary,
    textAlign: "center",
    marginTop: 10,
  },
  calRow: { flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 8 },
  calBox: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: COLORS.border, alignItems: "center", justifyContent: "center" },
  calBoxOn: { backgroundColor: COLORS.primary, borderColor: COLORS.primary },
  calTick: { color: "#fff", fontSize: 12, fontFamily: FONT.bold },
  calName: { flex: 1, fontFamily: FONT.regular, fontSize: 13.5, color: COLORS.text },
  calErr: {
    fontFamily: FONT.regular,
    fontSize: 12.5,
    color: COLORS.primary,
    marginTop: 10,
  },
});
