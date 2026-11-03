import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { addGroupMember, getFriends, getGroups, getMyPlans, leaveGroup, makeGroupAdmin, setGroupRhythm } from "../services/chatApi";
import { FriendPerson, MyGroup, PlanSummary, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Caption, ComingSoon, EmptyState, Sheet, Skeleton, toneFor, useToast } from "./ui";
import { VenuePhoto } from "./VenuePhoto";

// Group info (the v2 design handoff, screen 16), on the B-V6 rules (decided 2026-11-02): the members (the admin
// marked), Open chat / Start a plan, the group's open plan and its past nights, + Add (any member adds one of their
// friends), Make admin (the admin only, from a member's sheet) and Leave group. The admin can't leave while others
// remain, nor can the organizer of one of its open plans: the server says why and the sheet shows it. Leaving
// answers "can't make it" on the group's open plans. SeatAll nudges (mute per person) waits for B-V7: coming soon.

type Props = {
  user: User;
  groupId: string;
  onBack: () => void;
  onOpenChat: (g: MyGroup, prefill?: string) => void;
  onOpenPlan: (p: PlanSummary) => void;
  onOpenFriend: (id: string) => void;
  onLeft: () => void;
};

const live = (p: PlanSummary) => !p.is_past && p.status !== "cancelled";
const when = (p: PlanSummary) => p.start_at
  ? new Date(p.start_at).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: p.timezone })
  : "Time not set";
const STATUS: Record<string, string> = { booked: "Booked", ready_to_book: "Ready to book", planning: "Planning", draft: "Draft" };

export default function GroupInfoScreen({ user, groupId, onBack, onOpenChat, onOpenPlan, onOpenFriend, onLeft }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const [group, setGroup] = useState<MyGroup | null | undefined>(undefined);
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [past, setPast] = useState<PlanSummary[]>([]);
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sheet, setSheet] = useState<null | "add" | "leave" | "rhythm" | { member: MyGroup["members"][number] }>(null);
  const [freq, setFreq] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sheetError, setSheetError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    getGroups(user.user_id).then((gs) => setGroup(gs.find((g) => g.id === groupId) ?? null)).catch((e) => setError(e.message));
    getMyPlans(user.user_id, false, true).then(setPlans).catch(() => {});
    getMyPlans(user.user_id, true).then(setPast).catch(() => {});
  }, [user.user_id, groupId]);
  useFocusEffect(load);

  const open = (next: typeof sheet) => {
    setSheetError(null); setSheet(next);
    if (next === "add" && !friends) getFriends(user.user_id).then(setFriends).catch((e) => setSheetError(e.message));
  };
  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true); setSheetError(null);
    try { await fn(); toast.show(done); setSheet(null); load(); return true; }
    catch (e: any) { setSheetError(e.message); return false; }
    finally { setBusy(false); }
  };

  if (error) return <View style={s.root}><EmptyState icon="alert-circle" title="Couldn't load this group" body={error} action="Try again" onAction={load} /></View>;
  if (group === undefined) return <View style={[s.root, { padding: spacing.lg, gap: spacing.md }]}><Skeleton height={300} /><Skeleton height={52} /></View>;
  if (group === null) {
    return <View style={s.root}><EmptyState icon="users" title="Not one of your groups" body="You left it, or it was never yours." action="Back" onAction={onBack} /></View>;
  }

  const admin = group.members.find((m) => m.role === "admin");
  const openPlans = plans.filter((p) => p.group_id === group.id && live(p));
  const nights = past.filter((p) => p.group_id === group.id);
  const plan = openPlans[0];
  const inGroup = new Set(group.members.map((m) => m.id));
  const addable = (friends ?? []).filter((f) => !inGroup.has(f.id));
  const faces = group.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }));

  return (
    <View style={s.root}>
      <ScrollView showsVerticalScrollIndicator={false} testID="group-info">
        <View style={s.cover}>
          <LinearGradient colors={["#6A3420", "#241F1B"]} style={StyleSheet.absoluteFill} />
          {!!nights[0]?.venue_place_id && <VenuePhoto placeId={nights[0].venue_place_id} width={900} />}
          <LinearGradient colors={["rgba(28,21,18,0.35)", "rgba(28,21,18,0)", "rgba(28,21,18,0.92)"]} locations={[0, 0.35, 1]} style={StyleSheet.absoluteFill} />
          <Pressable onPress={onBack} style={s.glass} accessibilityLabel="Back" testID="group-info-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
          <View style={s.coverFoot}>
            <AvatarStack people={faces} size={36} max={5} ringColor="#241F1B" />
            <Text style={s.name}>{group.name}</Text>
            <Text style={s.sub}>{group.members.length} members{admin ? ` · ${admin.id === user.user_id ? "You're" : `${admin.display_name} is`} admin` : ""}</Text>
          </View>
        </View>

        <View style={s.body}>
          <View style={s.pair}>
            <Pressable onPress={() => onOpenChat(group)} style={({ pressed }) => [s.big, { backgroundColor: colors.brandPrimary }, pressed && { opacity: 0.85 }]} testID="group-info-chat">
              <Text style={[s.bigText, { color: "#FFFFFF" }]}>Open chat</Text>
            </Pressable>
            <Pressable onPress={() => onOpenChat(group, "@SeatAll ")} style={({ pressed }) => [s.big, { backgroundColor: colors.surfaceTertiary }, pressed && { opacity: 0.85 }]} testID="group-info-plan">
              <Text style={[s.bigText, { color: colors.brandDeep }]}>Start a plan</Text>
            </Pressable>
          </View>

          <View style={s.stats}>
            <Pressable onPress={group.is_admin ? () => { setFreq(group.recurring?.frequency ?? null); setDay(group.recurring?.day ?? null); open("rhythm"); } : undefined}
              disabled={!group.is_admin} style={s.stat} testID="group-info-rhythm" accessibilityRole={group.is_admin ? "button" : undefined}>
              <Text style={[s.statValue, { fontSize: 18, lineHeight: 30 }]} numberOfLines={1}>{group.rhythm?.label ? cap(group.rhythm.label.replace(/^about /, "~")) : "—"}</Text>
              <Text style={s.statLabel}>{group.rhythm?.source === "learned" ? "usually (from your outings)" : group.is_admin ? (group.rhythm?.label ? "usually · change" : "set your rhythm") : "usually"}</Text>
            </Pressable>
            <Stat value={String(openPlans.length)} label={openPlans.length === 1 ? "open plan" : "open plans"} />
            <Stat value={String(nights.length)} label="nights out" />
          </View>

          {plan && (
            <Pressable onPress={() => onOpenPlan(plan)} style={s.planCard} testID="group-info-open-plan">
              <VenuePhoto placeId={plan.venue_place_id} width={800} />
              <LinearGradient colors={["rgba(28,21,18,0.1)", "rgba(28,21,18,0.88)"]} locations={[0.25, 1]} style={StyleSheet.absoluteFill} />
              <Text style={s.badge}>{plan.booked ? "Booked" : STATUS[plan.status] ?? "Planning"}</Text>
              <View style={{ padding: 14, gap: 3 }}>
                <Text style={s.planKicker}>Open plan{openPlans.length > 1 ? ` · ${openPlans.length - 1} more` : ""}</Text>
                <Text style={s.planTitle} numberOfLines={2}>{plan.title || plan.venue_name || "A plan"}</Text>
                <Text style={s.planMeta} numberOfLines={1}>{[when(plan), plan.venue_name && plan.title ? plan.venue_name : null, `${plan.accepted} of ${plan.people} in`].filter(Boolean).join(" · ")}</Text>
              </View>
            </Pressable>
          )}

          {nights.length > 0 && (
            <View style={{ gap: spacing.smd }}>
              <Text style={s.kicker}>Past nights</Text>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.smd }}>
                {nights.map((p) => (
                  <Pressable key={p.id} onPress={() => onOpenPlan(p)} style={s.night}>
                    <VenuePhoto placeId={p.venue_place_id} width={400} />
                    <LinearGradient colors={["rgba(0,0,0,0)", "rgba(0,0,0,0.7)"]} locations={[0.3, 1]} style={StyleSheet.absoluteFill} />
                    <Text style={s.nightTitle} numberOfLines={2}>{p.title || p.venue_name || "A plan"}</Text>
                    <Text style={s.nightWhen}>{p.start_at ? new Date(p.start_at).toLocaleDateString([], { month: "short", day: "numeric" }) : ""}</Text>
                  </Pressable>
                ))}
              </ScrollView>
            </View>
          )}

          <View style={{ gap: spacing.smd }}>
            <View style={s.head}>
              <Text style={s.kicker}>Members · {group.members.length}</Text>
              <Pressable onPress={() => open("add")} hitSlop={8} testID="group-info-add"><Text style={s.link}>+ Add</Text></Pressable>
            </View>
            <View style={s.grid}>
              {[...group.members.map((m) => (
                <Pressable key={m.id} style={s.member} testID={`group-member-${m.handle}`}
                  onPress={() => (m.id === user.user_id ? null : group.is_admin ? open({ member: m }) : onOpenFriend(m.id))}>
                  <View>
                    <Avatar name={m.display_name} tone={toneFor(m.display_name)} size={64} />
                    {m.role === "admin" && <View style={s.adminDot} accessibilityLabel="Admin"><Feather name="star" size={11} color="#FFFFFF" /></View>}
                  </View>
                  <Text style={s.memberName} numberOfLines={1}>{m.id === user.user_id ? "You" : m.display_name.split(" ")[0]}</Text>
                </Pressable>
              )),
              <Pressable key="add" onPress={() => open("add")} style={s.member}>
                <View style={s.addTile}><Feather name="plus" size={22} color={colors.muted} /></View>
                <Text style={[s.memberName, { color: colors.muted }]}>Add</Text>
              </Pressable>]}
            </View>
          </View>

          <View style={s.box}>
            <View style={s.boxRow} accessibilityState={{ disabled: true }}>
              <View style={[s.boxIcon, { backgroundColor: colors.brandPrimary }]}><Text style={s.sGlyph}>S</Text></View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.boxTitle}>SeatAll nudges</Text>
                <Text style={s.boxSub}>It speaks up when the plan needs a push</Text>
              </View>
              <ComingSoon inline />
            </View>
            <View style={s.divider} />
            <Pressable onPress={() => open("leave")} style={s.boxRow} testID="group-info-leave">
              <View style={[s.boxIcon, { backgroundColor: "#F6F3F2" }]}><Feather name="log-out" size={18} color={colors.inkSoft} /></View>
              <Text style={[s.boxTitle, { flex: 1, fontFamily: fonts.regular }]}>Leave group</Text>
              <Feather name="chevron-right" size={18} color={colors.faint} />
            </Pressable>
          </View>
          <View style={{ height: spacing.lg }} />
        </View>
      </ScrollView>

      <Sheet visible={sheet === "rhythm"} onClose={() => setSheet(null)} title="We usually meet…" testID="group-rhythm-sheet">
        <View style={{ gap: spacing.md }}>
          <Caption>SeatAll uses this to notice when the group has gone quiet, and for "my {group.name} group" in chat.</Caption>
          <View style={s.chips}>
            {RHYTHMS.map(([key, label]) => (
              <Pressable key={label} onPress={() => setFreq(key)} style={[s.chip, freq === key && s.chipOn]} testID={`group-rhythm-${key ?? "none"}`}>
                <Text style={[s.chipText, freq === key && { color: "#FFFFFF" }]}>{label}</Text>
              </Pressable>
            ))}
          </View>
          {!!freq && (
            <View style={s.chips}>
              {DAYS.map(([key, label]) => (
                <Pressable key={key} onPress={() => setDay(day === key ? null : key)} style={[s.chip, day === key && s.chipOn]} testID={`group-rhythm-day-${key}`}>
                  <Text style={[s.chipText, day === key && { color: "#FFFFFF" }]}>{label}</Text>
                </Pressable>
              ))}
            </View>
          )}
          {!!sheetError && <Text style={s.err}>{sheetError}</Text>}
          <Button title="Save" loading={busy} testID="group-rhythm-save"
            onPress={() => run(() => setGroupRhythm(user.user_id, group.id, { frequency: freq, day: freq ? day : null }), freq ? "Rhythm saved" : "Rhythm cleared")} />
        </View>
      </Sheet>

      <Sheet visible={sheet === "add"} onClose={() => setSheet(null)} title={`Add to ${group.name}`} testID="group-add-sheet">
        <View style={{ gap: spacing.sm }}>
          {!friends && !sheetError ? <Skeleton height={56} /> : addable.map((f) => (
            <Pressable key={f.id} disabled={busy} onPress={() => run(() => addGroupMember(user.user_id, group.id, f.id), `${f.display_name} added`)}
              style={s.addRow} testID={`group-add-${f.handle}`}>
              <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={32} />
              <Text style={[s.boxTitle, { flex: 1 }]}>{f.display_name}</Text>
              <Text style={s.link}>Add</Text>
            </Pressable>
          ))}
          {!!friends && addable.length === 0 && <Body muted>Every friend of yours is already in. Add friends by @username on the Friends tab first.</Body>}
          {!!sheetError && <Text style={s.err}>{sheetError}</Text>}
          <Caption>Everyone in the group sees who added whom.</Caption>
        </View>
      </Sheet>

      <Sheet visible={!!sheet && typeof sheet === "object"} onClose={() => setSheet(null)}
        title={sheet && typeof sheet === "object" ? sheet.member.display_name : undefined} testID="group-member-sheet">
        {sheet && typeof sheet === "object" && (
          <View style={{ gap: spacing.sm }}>
            <Button title="View profile" variant="secondary" onPress={() => { setSheet(null); onOpenFriend(sheet.member.id); }} />
            <Button title={`Make ${sheet.member.display_name.split(" ")[0]} admin`} loading={busy} testID="group-make-admin"
              onPress={() => run(() => makeGroupAdmin(user.user_id, group.id, sheet.member.id), `${sheet.member.display_name} is now admin`)} />
            <Caption>A group has one admin. You stay in the group as a member.</Caption>
            {!!sheetError && <Text style={s.err}>{sheetError}</Text>}
          </View>
        )}
      </Sheet>

      <Sheet visible={sheet === "leave"} onClose={() => setSheet(null)} title={`Leave ${group.name}?`} testID="group-leave-sheet">
        <View style={{ gap: spacing.md }}>
          <Body muted style={{ fontSize: 14 }}>
            {group.is_admin && group.members.length > 1
              ? "You're the admin. Make someone else admin first (tap a member), then you can leave."
              : `You'll stop seeing the group chat.${openPlans.length ? ` On its open ${openPlans.length === 1 ? "plan" : "plans"} you'll be marked "can't make it", and your vote goes.` : ""} Someone in the group can add you back.`}
          </Body>
          {!!sheetError && <Text style={s.err}>{sheetError}</Text>}
          <Button title="Leave group" variant="danger" loading={busy} disabled={group.is_admin && group.members.length > 1} testID="group-leave-confirm"
            onPress={async () => { if (await run(() => leaveGroup(user.user_id, group.id), `You left ${group.name}`)) onLeft(); }} />
          <Button title="Stay" variant="ghost" onPress={() => setSheet(null)} />
        </View>
      </Sheet>
    </View>
  );
}

const RHYTHMS: [string | null, string][] = [["weekly", "Every week"], ["biweekly", "Every other week"], ["monthly", "Once a month"], [null, "No set rhythm"]];
const DAYS: [string, string][] = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

function Stat({ value, label }: { value: string; label: string }) {
  const s = useStyles();
  return <View style={s.stat}><Text style={s.statValue}>{value}</Text><Text style={s.statLabel}>{label}</Text></View>;
}

const CREAM = "#FAF0E0";

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  cover: { height: 300, justifyContent: "flex-end", overflow: "hidden", backgroundColor: colors.surfaceInverse },
  glass: { position: "absolute", top: spacing.lg, left: spacing.lg, width: 40, height: 40, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", alignItems: "center", justifyContent: "center" },
  coverFoot: { paddingHorizontal: 20, paddingBottom: 18, gap: spacing.sm },
  name: { fontFamily: fonts.display, fontSize: 36, lineHeight: 38, color: CREAM },
  sub: { fontFamily: fonts.regular, fontSize: 14, color: "rgba(250,240,224,0.8)" },
  body: { padding: spacing.lg, gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  pair: { flexDirection: "row", gap: spacing.smd },
  big: { flex: 1, flexBasis: 0, height: 52, borderRadius: 14, alignItems: "center", justifyContent: "center" },
  bigText: { fontFamily: fonts.semibold, fontSize: 15 },
  stats: { flexDirection: "row", gap: spacing.smd },
  stat: { flex: 1, flexBasis: 0, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl, padding: spacing.md, gap: 2 },
  statValue: { fontFamily: fonts.display, fontSize: 24, lineHeight: 30, color: colors.onSurface },
  statLabel: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  planCard: { minHeight: 150, borderRadius: radius.lg, overflow: "hidden", justifyContent: "flex-end", backgroundColor: colors.surfaceInverse },
  badge: { position: "absolute", top: 12, left: 12, fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.8, textTransform: "uppercase", color: colors.brandDeep, backgroundColor: colors.surfaceTertiary, paddingHorizontal: 9, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden" },
  planKicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1, textTransform: "uppercase", color: "#F1C6A8" },
  planTitle: { fontFamily: fonts.display, fontSize: 24, lineHeight: 26, color: CREAM },
  planMeta: { fontFamily: fonts.regular, fontSize: 12.5, color: "rgba(250,240,224,0.85)" },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  night: { width: 150, height: 120, borderRadius: 18, overflow: "hidden", justifyContent: "flex-end", padding: spacing.md, backgroundColor: colors.surfaceInverse },
  nightTitle: { fontFamily: fonts.semibold, fontSize: 14, lineHeight: 17, color: "#FFFFFF" },
  nightWhen: { fontFamily: fonts.regular, fontSize: 11.5, color: "rgba(255,255,255,0.8)", marginTop: 2 },
  head: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  link: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary },
  grid: { flexDirection: "row", flexWrap: "wrap", rowGap: spacing.md },
  member: { width: "25%", alignItems: "center", gap: 6 },
  adminDot: { position: "absolute", right: -2, bottom: -2, width: 22, height: 22, borderRadius: 11, backgroundColor: colors.brandPrimary, borderWidth: 2, borderColor: colors.surfaceDetail, alignItems: "center", justifyContent: "center" },
  memberName: { maxWidth: 76, fontFamily: fonts.regular, fontSize: 12.5, color: colors.onSurface },
  addTile: { width: 64, height: 64, borderRadius: 32, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#E0C0B5", backgroundColor: "#F6F3F2", alignItems: "center", justifyContent: "center" },
  box: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.lg, overflow: "hidden" },
  boxRow: { flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 14, paddingHorizontal: spacing.lg },
  boxIcon: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  sGlyph: { fontFamily: fonts.displayItalic, fontSize: 22, color: "#FFFFFF", marginTop: -2 },
  boxTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  boxSub: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  divider: { height: 1, backgroundColor: colors.hairSoft, marginHorizontal: spacing.lg },
  addRow: { flexDirection: "row", alignItems: "center", gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.md, paddingVertical: spacing.smd, paddingHorizontal: spacing.md },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  chip: { height: 36, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  chipOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  chipText: { fontFamily: fonts.medium, fontSize: 13.5, color: colors.inkSoft },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
}));
