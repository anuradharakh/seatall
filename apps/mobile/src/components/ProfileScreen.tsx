import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { Mood, pictureFor } from "../moods";
import { MemoryNote, forgetMemoryNote, getMe, getMemoryNotes, getMyMoods, getSuggestions, resolveSuggestion, updateMe } from "../services/chatApi";
import { CalendarStatus, GoogleCalendar, disconnectCalendar, getCalendarStatus, getCalendars, selectCalendars, startCalendarConnect } from "../services/calendarApi";
import { Suggestion, User } from "../types";
import { PreferencesPanel } from "./PreferencesPanel";
import { AgentAvatar, Avatar, Caption, ComingSoon, toneFor, useToast } from "./ui";

// The Profile (the v2 design handoff, screen 18): who you are, your preference tiles, your usual week, your moods,
// "What SeatAll remembers" (the "Save to profile?" suggestions from chat and the notes it keeps, which you can
// forget), the phone for bookings, the Google Calendar connection (free/busy only) and the account. Past plans are on the Plans tab's Past chip. Notification settings wait for push
// notifications (READINESS_PLAN C9, later); deleting an account has no backend yet, so it's shown as coming soon.

type Props = {
  user: User;
  onSwitchAccount: () => void;
  onLogout: () => void;
  onSetUpPrefs?: () => void;        // onboarding (B4b): name, @username, tastes, usual times
  onOpenMoods?: () => void;
  onOpenMood?: (m: Mood) => void;
};

function SectionHead({ title, action, onAction, note, testID }: { title: string; action?: string; onAction?: () => void; note?: string; testID?: string }) {
  const s = useStyles();
  return (
    <View style={s.sectionHead}>
      <Text style={s.sectionTitle}>{title}</Text>
      {action && onAction ? <Pressable onPress={onAction} hitSlop={8} testID={testID}><Text style={s.link}>{action}</Text></Pressable>
        : note ? <Text style={s.note}>{note}</Text> : null}
    </View>
  );
}

// Your saved moods, side by side; the Moods tab has the rest.
function MoodsRow({ userId, onOpen, onAll }: { userId: string; onOpen?: (m: Mood) => void; onAll?: () => void }) {
  const s = useStyles();
  const [moods, setMoods] = useState<Mood[] | null>(null);
  useFocusEffect(useCallback(() => { getMyMoods(userId).then(setMoods).catch(() => setMoods([])); }, [userId]));
  if (!moods) return null;
  return (
    <View style={{ gap: spacing.md }}>
      <SectionHead title="Your moods" action={moods.length ? "View all" : "Create one"} onAction={onAll} testID="profile-moods-all" />
      {moods.length === 0 ? <Text style={s.empty}>No moods yet. Pick a few pictures and SeatAll turns the feeling into a request.</Text> : (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.md }}>
          {moods.map((m) => (
            <Pressable key={m.id} onPress={() => onOpen?.(m)} style={s.moodCard} testID={`profile-mood-${m.id}`}>
              <View style={s.moodImg}>
                {!!pictureFor(m.pictures[0]) && <Image source={pictureFor(m.pictures[0])!.source} style={{ width: "100%", height: "100%" }} contentFit="cover" />}
              </View>
              <Text style={s.moodTitle} numberOfLines={1}>{m.title}</Text>
              <Text style={s.moodSub}>{m.pictures.length} images</Text>
            </Pressable>
          ))}
        </ScrollView>
      )}
    </View>
  );
}

const NOTE_ICON: Record<string, React.ComponentProps<typeof Feather>["name"]> = { preference: "heart", habit: "clock", venue: "map-pin", norm: "users" };
const KIND_LABEL: Record<string, string> = { preference: "Preference", habit: "Habit", venue: "A place", norm: "Group habit" };

// "Save to profile?" (things you said in chat SeatAll isn't sure should stay) and the notes it keeps; forget any.
function Remembers({ userId }: { userId: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const [items, setItems] = useState<Suggestion[]>([]);
  const [notes, setNotes] = useState<MemoryNote[] | null>(null);
  const load = useCallback(() => {
    getSuggestions(userId).then(setItems).catch(() => {});
    getMemoryNotes(userId).then(setNotes).catch(() => setNotes([]));
  }, [userId]);
  useFocusEffect(load);

  const answer = async (id: string, accept: boolean) => {
    await resolveSuggestion(userId, id, accept).catch(() => {});
    if (accept) toast.show("Saved to your profile");
    load();
  };
  const forget = async (key: string) => {
    try { await forgetMemoryNote(userId, key); setNotes((n) => (n ?? []).filter((x) => x.key !== key)); toast.show("Forgotten"); }
    catch (e: any) { toast.show(e.message); }
  };

  return (
    <View style={{ gap: spacing.md }}>
      <SectionHead title="What SeatAll remembers" note="Only you see this" />
      {items.map((x) => (
        <View key={x.id} style={s.suggest} testID={`profile-suggestion-${x.id}`}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
            <AgentAvatar size={26} />
            <Text style={s.suggestKicker}>SAVE TO PROFILE?</Text>
          </View>
          <Text style={s.suggestText}>You said "{x.quote}". Remember <Text style={{ fontFamily: fonts.bold }}>{x.field.replace(/_/g, " ")}: {x.value}</Text>?</Text>
          <View style={{ flexDirection: "row", gap: spacing.sm }}>
            <Pressable onPress={() => answer(x.id, true)} style={[s.smallBtn, { backgroundColor: colors.brandPrimary }]}><Text style={[s.smallBtnText, { color: "#FFFFFF" }]}>Save</Text></Pressable>
            <Pressable onPress={() => answer(x.id, false)} style={[s.smallBtn, s.smallBtnOutline]}><Text style={s.smallBtnText}>Dismiss</Text></Pressable>
          </View>
        </View>
      ))}
      {notes?.map((n) => (
        <View key={n.key} style={s.memory} testID={`profile-note-${n.key}`}>
          <View style={s.memoryIcon}><Feather name={NOTE_ICON[n.kind ?? ""] ?? "bookmark"} size={16} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.memoryText}>{n.text}</Text>
            <Text style={s.memoryMeta}>
              {[KIND_LABEL[n.kind ?? ""], n.last_used_at ? `last used ${new Date(n.last_used_at).toLocaleDateString([], { month: "short", day: "numeric" })}` : null].filter(Boolean).join(" · ")}
            </Text>
          </View>
          <Pressable onPress={() => forget(n.key)} style={s.forget} accessibilityLabel={`Forget: ${n.text}`} testID={`profile-forget-${n.key}`}>
            <Feather name="x" size={16} color={colors.muted} />
          </Pressable>
        </View>
      ))}
      {notes?.length === 0 && items.length === 0 && (
        <Text style={[s.empty, { textAlign: "center", paddingVertical: spacing.lg }]}>Nothing saved. SeatAll asks before it remembers anything vague.</Text>
      )}
    </View>
  );
}

function CalendarRow({ userId }: { userId: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calError, setCalError] = useState<string>("");
  const [calendars, setCalendars] = useState<GoogleCalendar[]>([]);
  const [managing, setManaging] = useState(false);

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
  const disconnect = async () => { await disconnectCalendar(userId); setManaging(false); fetchStatus(); };
  const toggle = async (id: string) => {
    const next = calendars.map((c) => (c.id === id ? { ...c, selected: !c.selected } : c));
    const chosen = next.filter((c) => c.selected).map((c) => c.id);
    if (chosen.length === 0) { setCalError("Keep at least one calendar selected."); return; }
    setCalError("");
    setCalendars(next);
    try { await selectCalendars(userId, chosen); } catch (e: any) { setCalError(e.message); fetchStatus(); }
  };

  const status = cal?.connected ? `Connected${cal.email ? ` · ${cal.email}` : ""}` : cal?.needs_reconnect ? "Connection expired"
    : cal?.configured === false ? "Not set up on the server yet" : "Not connected";
  const statusColor = cal?.connected ? colors.success : cal?.needs_reconnect ? colors.warning : colors.muted;

  return (
    <View style={s.integration} testID="profile-calendar">
      <View style={s.intRow}>
        <View style={s.intIcon}><Feather name="calendar" size={20} color={colors.brandPrimary} /></View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={s.intTitle}>Google Calendar</Text>
          <Text style={[s.intStatus, { color: statusColor }]} numberOfLines={1}>{status}</Text>
        </View>
        {cal?.connected ? (
          <Pressable onPress={() => setManaging((m) => !m)} style={[s.pillBtn, { backgroundColor: "#EAE7E7" }]} testID="profile-calendar-manage">
            <Text style={s.pillText}>{managing ? "Done" : "Manage"}</Text>
          </Pressable>
        ) : (
          <Pressable onPress={connect} disabled={cal?.configured === false} testID="profile-calendar-connect"
            style={[s.pillBtn, { backgroundColor: colors.brandPrimary }, cal?.configured === false && { opacity: 0.45 }]}>
            <Text style={[s.pillText, { color: "#FFFFFF" }]}>{cal?.needs_reconnect ? "Reconnect" : "Connect"}</Text>
          </Pressable>
        )}
      </View>
      {cal?.connected && managing && (
        <View style={{ gap: 4 }}>
          <Caption>SeatAll only sees when you're busy, never event details. Choose the calendars that count:</Caption>
          {calendars.map((c) => (
            <Pressable key={c.id} onPress={() => toggle(c.id)} style={s.calRow}>
              <View style={[s.calBox, c.selected && s.calBoxOn]}>{c.selected && <Feather name="check" size={12} color={colors.onBrandPrimary} />}</View>
              <Text style={s.calName} numberOfLines={1}>{c.summary}{c.primary ? " (primary)" : ""}</Text>
            </Pressable>
          ))}
          <Pressable onPress={disconnect} hitSlop={6} style={{ alignSelf: "flex-start", marginTop: 4 }}><Text style={[s.link, { color: colors.error }]}>Disconnect</Text></Pressable>
        </View>
      )}
      {!cal?.connected && cal?.configured !== false && (
        <Pressable onPress={fetchStatus} hitSlop={6} style={{ alignSelf: "flex-start" }}>
          <Text style={s.refresh}>{cal?.needs_reconnect ? "I've reconnected, refresh" : "I've connected, refresh"}</Text>
        </Pressable>
      )}
      {!!calError && <Text style={s.err}>{calError}</Text>}
    </View>
  );
}

// "+13125550142" -> "(312) 555-0142"; other countries as stored
const phoneText = (e164: string) => {
  const us = /^\+1(\d{3})(\d{3})(\d{4})$/.exec(e164);
  return us ? `(${us[1]}) ${us[2]}-${us[3]}` : e164;
};

// The number a booking uses without asking (remembered from your first booking, or set here). Only you see it.
function PhoneRow({ userId }: { userId: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [phone, setPhone] = useState<string | null | undefined>(undefined);
  const [editing, setEditing] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");
  useFocusEffect(useCallback(() => { getMe(userId).then((m) => setPhone(m.phone ?? null)).catch(() => {}); }, [userId]));

  const save = async (value: string) => {
    setError("");
    try {
      const me = await updateMe(userId, { phone: value });
      setPhone(me.phone ?? null); setEditing(false);
    } catch (e: any) { setError(e.message); }
  };
  const status = phone ? phoneText(phone) : phone === null ? "Not set · asked at your next booking" : "";

  return (
    <View style={s.integration} testID="profile-phone">
      <View style={s.intRow}>
        <View style={s.intIcon}><Feather name="phone" size={20} color={colors.brandPrimary} /></View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={s.intTitle}>Phone for bookings</Text>
          <Text style={[s.intStatus, { color: phone ? colors.onSurface : colors.muted }]} numberOfLines={1} testID="profile-phone-value">{status}</Text>
        </View>
        {!editing && (
          <Pressable onPress={() => { setTyped(phone ? phoneText(phone) : ""); setError(""); setEditing(true); }}
            style={[s.pillBtn, { backgroundColor: "#EAE7E7" }]} testID="profile-phone-edit">
            <Text style={s.pillText}>{phone ? "Edit" : "Add"}</Text>
          </Pressable>
        )}
      </View>
      {editing && (
        <View style={{ gap: spacing.sm }}>
          <TextInput style={s.phoneInput} value={typed} onChangeText={setTyped} keyboardType="phone-pad" autoFocus
            placeholder="(312) 555-0101, or +44 20 7946 0958" placeholderTextColor={colors.faint} testID="profile-phone-input"
            onSubmitEditing={() => typed.trim() && save(typed)} />
          <Caption>Restaurants get it with your reservation. Your friends never see it.</Caption>
          <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.md }}>
            <Pressable onPress={() => save(typed)} disabled={!typed.trim()} testID="profile-phone-save"
              style={[s.smallBtn, { backgroundColor: colors.brandPrimary }, !typed.trim() && { opacity: 0.45 }]}>
              <Text style={[s.smallBtnText, { color: "#FFFFFF" }]}>Save</Text>
            </Pressable>
            <Pressable onPress={() => { setEditing(false); setError(""); }} style={[s.smallBtn, s.smallBtnOutline]}>
              <Text style={s.smallBtnText}>Cancel</Text>
            </Pressable>
            {!!phone && (
              <Pressable onPress={() => save("")} hitSlop={6} testID="profile-phone-remove">
                <Text style={[s.link, { color: colors.error }]}>Remove</Text>
              </Pressable>
            )}
          </View>
        </View>
      )}
      {!!error && <Text style={s.err}>{error}</Text>}
    </View>
  );
}

export default function ProfileScreen({ user, onSwitchAccount, onLogout, onSetUpPrefs, onOpenMoods, onOpenMood }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [handle, setHandle] = useState<string | null>(null);
  const [fullName, setFullName] = useState<string | null>(null);
  useFocusEffect(useCallback(() => {
    getMe(user.user_id).then((m) => { setHandle(m.handle); setFullName(m.full_name || null); }).catch(() => {});
  }, [user.user_id]));
  const full = fullName || [user.name, user.last_name].filter(Boolean).join(" ");

  return (
    <ScrollView style={s.root} contentContainerStyle={s.content} showsVerticalScrollIndicator={false} testID="profile-screen">
      <View style={s.head}>
        <View>
          <View style={s.ring}><Avatar name={full} tone={toneFor(user.name)} size={104} /></View>
          {!!onSetUpPrefs && (
            <Pressable onPress={onSetUpPrefs} style={s.editBadge} accessibilityLabel="Edit profile">
              <Feather name="edit-2" size={14} color="#FFFFFF" />
            </Pressable>
          )}
        </View>
        <Text style={s.name}>{full}</Text>
        <Text style={s.handle}>{[handle ? `@${handle}` : null, "Chicago"].filter(Boolean).join(" · ")}</Text>
        {!!onSetUpPrefs && <Pressable onPress={onSetUpPrefs} hitSlop={6} testID="profile-edit"><Text style={[s.link, { fontSize: 15 }]}>Edit profile</Text></Pressable>}
      </View>

      <PreferencesPanel userId={user.user_id} onSetUp={onSetUpPrefs} />

      <MoodsRow userId={user.user_id} onOpen={onOpenMood} onAll={onOpenMoods} />

      <Remembers userId={user.user_id} />

      <View style={{ gap: spacing.md }}>
        <SectionHead title="Integrations" />
        <PhoneRow userId={user.user_id} />
        <CalendarRow userId={user.user_id} />
      </View>

      <View style={{ gap: 4 }}>
        <Text style={[s.sectionTitle, { marginBottom: spacing.xs }]}>Notifications</Text>
        <Caption>You get every alert in the bell. Settings come with push notifications.</Caption>
      </View>

      <View style={s.actions}>
        <Pressable onPress={onSwitchAccount} hitSlop={8} accessibilityRole="button" testID="profile-switch"><Text style={s.action}>Switch account</Text></Pressable>
        <Pressable onPress={onLogout} hitSlop={8} accessibilityRole="button" testID="profile-logout"><Text style={s.action}>Log out</Text></Pressable>
        <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }} accessibilityState={{ disabled: true }}>
          <Text style={[s.action, { color: "#C96A6A", opacity: 0.6, fontSize: 15 }]}>Delete account</Text>
          <ComingSoon inline />
        </View>
      </View>
    </ScrollView>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingTop: 20, paddingBottom: spacing["3xl"], gap: 26, maxWidth: 760, width: "100%", alignSelf: "center" },
  head: { alignItems: "center", gap: 6 },
  ring: { padding: 3, borderRadius: 60, borderWidth: 2, borderColor: "#F3DFCE" },
  editBadge: { position: "absolute", right: -2, bottom: -2, width: 34, height: 34, borderRadius: 17, borderWidth: 3, borderColor: colors.surfaceDetail, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  name: { fontFamily: fonts.display, fontSize: 30, lineHeight: 33, color: colors.onSurface, marginTop: spacing.smd, textAlign: "center" },
  handle: { fontFamily: fonts.regular, fontSize: 14, color: colors.muted },
  sectionHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: spacing.sm },
  sectionTitle: { flexShrink: 1, fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  link: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandPrimary },
  note: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.faint },
  empty: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 19, color: colors.muted },
  moodCard: { width: 180, gap: spacing.sm },
  moodImg: { width: 180, height: 180, borderRadius: radius.mdl, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  moodTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  moodSub: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted, marginTop: -6 },
  suggest: { backgroundColor: "#FFF9F2", borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.brandPrimary, borderRadius: 18, padding: 14, gap: spacing.sm },
  suggestKicker: { fontFamily: fonts.bold, fontSize: 10.5, letterSpacing: 1.2, color: colors.brandPrimary },
  suggestText: { fontFamily: fonts.regular, fontSize: 14.5, lineHeight: 21, color: colors.onSurface },
  smallBtn: { height: 38, paddingHorizontal: spacing.lg, borderRadius: 10, justifyContent: "center" },
  smallBtnOutline: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary },
  smallBtnText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.inkSoft },
  memory: { flexDirection: "row", alignItems: "center", gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl, paddingVertical: spacing.md, paddingHorizontal: 14 },
  memoryIcon: { width: 36, height: 36, borderRadius: 10, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  memoryText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.onSurface },
  memoryMeta: { fontFamily: fonts.regular, fontSize: 11.5, color: colors.faint, marginTop: 2 },
  forget: { width: 36, height: 36, borderRadius: 18, backgroundColor: "#F6F3F2", alignItems: "center", justifyContent: "center" },
  integration: { backgroundColor: "#F6F3F2", borderRadius: radius.lg, borderWidth: 1, borderColor: "rgba(224,192,181,0.3)", paddingVertical: 14, paddingHorizontal: spacing.lg, gap: spacing.smd },
  intRow: { flexDirection: "row", alignItems: "center", gap: 14 },
  intIcon: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  intTitle: { fontFamily: fonts.regular, fontSize: 16, color: colors.onSurface },
  intStatus: { fontFamily: fonts.regular, fontSize: 13 },
  pillBtn: { height: 40, paddingHorizontal: spacing.lg, borderRadius: radius.pill, justifyContent: "center" },
  pillText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  refresh: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.muted },
  calRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingVertical: 6 },
  calBox: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  calBoxOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  calName: { flex: 1, fontFamily: fonts.regular, fontSize: 13.5, color: colors.onSurface },
  phoneInput: { height: 48, borderRadius: radius.mdl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: spacing.mdl, fontFamily: fonts.regular, fontSize: 16, color: colors.onSurface },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  actions: { gap: spacing.md, alignItems: "center", paddingTop: spacing.sm },
  action: { fontFamily: fonts.regular, fontSize: 16, color: colors.inkSoft },
}));
