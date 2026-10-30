import Feather from "@react-native-vector-icons/feather";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getMyPlans, getSuggestions, resolveSuggestion } from "../services/chatApi";
import { CalendarStatus, GoogleCalendar, disconnectCalendar, getCalendarStatus, getCalendars, selectCalendars, startCalendarConnect } from "../services/calendarApi";
import { PlanSummary, Suggestion, User } from "../types";
import { PreferencesPanel } from "./PreferencesPanel";
import { Avatar, Badge, Body, Button, Caption, Card, Display, SectionLabel, toneFor } from "./ui";

// The Profile (the prototype's look; UX refresh step 11b): who you are, "Save to profile?" suggestions from chat,
// your preference tiles, the Google Calendar connection (free/busy only) and past plans. Same calls as before.

type Props = {
  user: User;
  onSwitchAccount: () => void;
  onLogout: () => void;
  onOpenPlan?: (plan: PlanSummary) => void;
  onSetUpPrefs?: () => void;        // onboarding (B4b)
};

// Plans whose time has gone by (they left Home): tap to look back, read-only.
function PastPlans({ userId, onOpen }: { userId: string; onOpen?: (plan: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  useEffect(() => { getMyPlans(userId, true).then(setPlans).catch(() => setPlans([])); }, [userId]);
  if (!plans || plans.length === 0) return null;
  return (
    <View style={{ gap: spacing.sm }}>
      <SectionLabel>Past plans</SectionLabel>
      <Card style={{ padding: 0 }}>
        {plans.map((p, i) => (
          <Pressable key={p.id} onPress={() => onOpen?.(p)} style={[s.pastRow, i > 0 && s.divider]}>
            <View style={{ flex: 1 }}>
              <Text style={s.pastTitle} numberOfLines={1}>{p.venue_name || p.title || "A plan"}</Text>
              <Caption numberOfLines={1}>
                {p.start_at ? new Date(p.start_at).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", timeZone: p.timezone }) : ""}
                {p.group_name ? ` · ${p.group_name}` : ""}
              </Caption>
            </View>
            {p.booked && <Badge label="Booked" tone="green" />}
            <Feather name="chevron-right" size={16} color={colors.faint} />
          </Pressable>
        ))}
      </Card>
    </View>
  );
}

// "Save to profile?": things you said in chat that SeatAll isn't sure should become permanent.
function SuggestionsBlock({ userId }: { userId: string }) {
  const s = useStyles();
  const [items, setItems] = useState<Suggestion[]>([]);
  const load = () => getSuggestions(userId).then(setItems).catch(() => {});
  useEffect(() => { load(); }, [userId]);
  if (items.length === 0) return null;

  const answer = async (id: string, accept: boolean) => {
    await resolveSuggestion(userId, id, accept).catch(() => {});
    load();
  };

  return (
    <Card style={s.suggest}>
      <Display style={{ fontSize: 22 }}>Save to profile?</Display>
      {items.map((x, i) => (
        <View key={x.id} style={[{ gap: 4, paddingTop: spacing.sm }, i > 0 && s.divider]}>
          <Body muted style={{ fontSize: 13 }}>“{x.quote}”</Body>
          <Text style={s.what}>{x.field.replace(/_/g, " ")}: {x.value}</Text>
          <View style={s.row}>
            <Button title="Save" small onPress={() => answer(x.id, true)} />
            <Button title="Not now" small variant="outline" onPress={() => answer(x.id, false)} />
          </View>
        </View>
      ))}
    </Card>
  );
}

function CalendarCard({ userId }: { userId: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calError, setCalError] = useState<string>("");
  const [calendars, setCalendars] = useState<GoogleCalendar[]>([]);

  const fetchStatus = () => { getCalendarStatus(userId).then(setCal).catch(() => {}); };
  useEffect(fetchStatus, [userId]);

  // When connected, list the person's calendars so they can choose which ones count.
  useEffect(() => {
    if (!cal?.connected) { setCalendars([]); return; }
    getCalendars(userId).then(setCalendars).catch((e) => setCalError(e.message));
  }, [cal?.connected, userId]);

  const connect = async () => {
    setCalError("");
    const problem = await startCalendarConnect(userId);
    if (problem) setCalError(problem);
  };
  const disconnect = async () => { await disconnectCalendar(userId); fetchStatus(); };
  const toggle = async (id: string) => {
    const next = calendars.map((c) => (c.id === id ? { ...c, selected: !c.selected } : c));
    const chosen = next.filter((c) => c.selected).map((c) => c.id);
    if (chosen.length === 0) { setCalError("Keep at least one calendar selected."); return; }
    setCalError("");
    setCalendars(next);
    try { await selectCalendars(userId, chosen); } catch (e: any) { setCalError(e.message); fetchStatus(); }
  };

  return (
    <Card style={{ gap: spacing.sm }}>
      <View style={s.row}>
        <View style={s.intIcon}><Feather name="calendar" size={18} color={colors.brandPrimary} /></View>
        <View style={{ flex: 1 }}>
          <Text style={s.intTitle}>Google Calendar</Text>
          <Caption style={{ color: cal?.connected ? colors.success : cal?.needs_reconnect ? colors.warning : colors.muted }}>
            {cal?.connected ? `Connected${cal.email ? ` · ${cal.email}` : ""}` : cal?.needs_reconnect ? "Connection expired" : "Not connected"}
          </Caption>
        </View>
        {cal?.connected && <Button title="Disconnect" small variant="secondary" onPress={disconnect} />}
      </View>

      {cal?.connected ? (
        <>
          <Caption>SeatAll only sees when you're busy, never event details. Choose the calendars that count:</Caption>
          {calendars.map((c) => (
            <Pressable key={c.id} onPress={() => toggle(c.id)} style={s.calRow}>
              <View style={[s.calBox, c.selected && s.calBoxOn]}>{c.selected && <Feather name="check" size={12} color={colors.onBrandPrimary} />}</View>
              <Text style={s.calName} numberOfLines={1}>{c.summary}{c.primary ? " (primary)" : ""}</Text>
            </Pressable>
          ))}
        </>
      ) : cal?.needs_reconnect ? (
        <>
          <Caption>Your connection{cal.email ? ` (${cal.email})` : ""} expired, so SeatAll can't see when you're free.</Caption>
          <View style={s.row}>
            <Button title="Reconnect Google Calendar" small onPress={connect} />
            <Button title="I've reconnected, refresh" small variant="ghost" onPress={fetchStatus} />
          </View>
        </>
      ) : (
        <>
          <Caption>
            {cal?.configured === false
              ? "Calendar sync isn't configured on the server yet."
              : "Connect your calendar so SeatAll can find times that actually work, for you or your whole group."}
          </Caption>
          <View style={s.row}>
            <Button title="Connect Google Calendar" small disabled={cal?.configured === false} onPress={connect} />
            <Button title="I've connected, refresh" small variant="ghost" onPress={fetchStatus} />
          </View>
        </>
      )}
      {!!calError && <Text style={s.err}>{calError}</Text>}
    </Card>
  );
}

export default function ProfileScreen({ user, onSwitchAccount, onLogout, onOpenPlan, onSetUpPrefs }: Props) {
  const s = useStyles();
  const full = [user.name, user.last_name].filter(Boolean).join(" ");
  return (
    <ScrollView style={s.root} contentContainerStyle={s.content} showsVerticalScrollIndicator={false} testID="profile-screen">
      <View style={s.head}>
        <View style={s.ring}><Avatar name={full} tone={toneFor(user.name)} size={96} /></View>
        <Display style={{ fontSize: 30, marginTop: spacing.sm }}>{full}</Display>
        {!!user.email && <Caption>{user.email}</Caption>}
        <View style={{ alignSelf: "center", marginTop: 4 }}>
          <Badge label={user.account_label || user.member_type.replace(/_/g, " ")} tone="peach" />
        </View>
      </View>

      <SuggestionsBlock userId={user.user_id} />

      <PreferencesPanel userId={user.user_id} onSetUp={onSetUpPrefs} />

      <View style={{ gap: spacing.sm }}>
        <SectionLabel>Integrations</SectionLabel>
        <CalendarCard userId={user.user_id} />
      </View>

      <PastPlans userId={user.user_id} onOpen={onOpenPlan} />

      <View style={s.actions}>
        <Button title="Switch account" icon="users" variant="secondary" onPress={onSwitchAccount} />
        <Pressable onPress={onLogout} hitSlop={8} accessibilityRole="button"><Text style={s.logout}>Log out</Text></Pressable>
      </View>
    </ScrollView>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xl, maxWidth: 760, width: "100%", alignSelf: "center" },
  head: { alignItems: "center", gap: 4 },
  ring: { padding: 4, borderRadius: 56, borderWidth: 2, borderColor: colors.peachDeep },
  row: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: spacing.sm },
  divider: { borderTopWidth: 1, borderTopColor: colors.hairSoft },
  suggest: { gap: spacing.sm, backgroundColor: colors.surfaceTertiary, borderColor: colors.peachDeep },
  what: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  intIcon: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  intTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  calRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingVertical: 6 },
  calBox: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  calBoxOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  calName: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, color: colors.onSurface },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  pastRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingHorizontal: spacing.lg, paddingVertical: spacing.md },
  pastTitle: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  actions: { gap: spacing.lg, alignItems: "center" },
  logout: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandSecondary },
}));
