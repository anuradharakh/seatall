import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getFriends, getGroups, getMyPlans, getTogether } from "../services/chatApi";
import { FriendPerson, MyGroup, PlanSummary, Together, User } from "../types";
import { AvatarStack, Body, EmptyState, Skeleton, toneFor } from "./ui";

// A friend's profile (the v2 design handoff, screen 14): their name and @username over a warm cover (their photo
// when they have one), Start a plan (your private SeatAll chat with a plan for the two of you ready to send), the
// groups you share with how many open plans each has. "Plan with {name}" replaces the design's Message (1:1 chats were
// dropped, docs/READINESS_PLAN.md C10); "nights out", "rhythm" and the "Together" strip come from the past outings you
// were both in (C11: booked or done, neither of you declined; /api/me/friends/{id}/together).
// Nobody's preferences are shown here: dietary needs are never tied to a name.

type Props = {
  user: User;
  friendId: string;
  onBack: () => void;
  onPlanWith: (f: FriendPerson) => void;
  onOpenGroup: (g: MyGroup) => void;
  onOpenPlan?: (planId: string) => void;
};

const live = (p: PlanSummary) => !p.is_past && p.status !== "cancelled";

export default function FriendProfileScreen({ user, friendId, onBack, onPlanWith, onOpenGroup, onOpenPlan }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [friend, setFriend] = useState<FriendPerson | null | undefined>(undefined);
  const [groups, setGroups] = useState<MyGroup[] | null>(null);
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [together, setTogether] = useState<Together | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    Promise.all([getFriends(user.user_id), getGroups(user.user_id)])
      .then(([fs, gs]) => { setFriend(fs.find((f) => f.id === friendId) ?? null); setGroups(gs); })
      .catch((e) => setError(e.message));
    getMyPlans(user.user_id, false, true).then(setPlans).catch(() => {});
    getTogether(user.user_id, friendId).then(setTogether).catch(() => setTogether(null));
  }, [user.user_id, friendId]);
  useFocusEffect(load);

  if (error) return <View style={s.root}><EmptyState icon="alert-circle" title="Couldn't load this friend" body={error} action="Try again" onAction={load} /></View>;
  if (friend === undefined) return <View style={[s.root, { padding: spacing.lg, gap: spacing.md }]}><Skeleton height={300} /><Skeleton height={52} /></View>;
  if (friend === null) {
    return (
      <View style={s.root}>
        <EmptyState icon="user-x" title="Not in your friends" body="Add them by @username on the Friends tab to plan together." action="Back" onAction={onBack} />
      </View>
    );
  }

  const shared = (groups ?? []).filter((g) => g.members.some((m) => m.id === friend.id));
  const first = friend.display_name.split(" ")[0];

  return (
    <ScrollView style={s.root} showsVerticalScrollIndicator={false} testID="friend-profile">
      <View style={s.cover}>
        <LinearGradient colors={["#5A2A18", "#241F1B"]} style={StyleSheet.absoluteFill} />
        {friend.photo_url ? <Image source={{ uri: friend.photo_url }} style={StyleSheet.absoluteFill} contentFit="cover" contentPosition="top" />
          : <Text style={s.coverInitial}>{first.charAt(0).toUpperCase()}</Text>}
        <LinearGradient colors={["rgba(28,21,18,0.3)", "rgba(28,21,18,0)", "rgba(28,21,18,0.9)"]} locations={[0, 0.35, 1]} style={StyleSheet.absoluteFill} />
        <Pressable onPress={onBack} style={s.glass} accessibilityLabel="Back" testID="friend-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
        <View style={s.coverFoot}>
          <Text style={s.name}>{friend.display_name}</Text>
          <Text style={s.handle}>@{friend.handle}{friend.via === "group" ? " · from your groups" : ""}</Text>
        </View>
      </View>

      <View style={s.body}>
        <View style={s.actions}>
          <Pressable onPress={() => onPlanWith(friend)} style={({ pressed }) => [s.action, { backgroundColor: colors.brandPrimary }, pressed && { opacity: 0.85 }]} testID="friend-plan">
            <Text style={[s.actionText, { color: "#FFFFFF" }]}>Plan with {first}</Text>
          </Pressable>
        </View>

        <View style={s.stats}>
          <Stat value={groups ? String(shared.length) : "…"} label={shared.length === 1 ? "group" : "groups"} />
          <Stat value={together ? String(together.nights_out) : "…"} label={together?.nights_out === 1 ? "night out" : "nights out"} />
          <Stat value={together?.rhythm.label ? together.rhythm.label.replace(/^about /, "~") : "—"} label="rhythm" />
        </View>

        <View style={{ gap: spacing.smd }}>
          <Text style={s.kicker}>Together</Text>
          {!together ? <Skeleton height={100} /> : together.outings.length === 0 ? (
            <Body muted style={{ fontSize: 13.5 }}>No nights out together yet. The ones you go to will show here.</Body>
          ) : (
            <>
              {together.rhythm.label && together.rhythm.days_since != null && (
                <Body muted style={{ fontSize: 13.5 }}>
                  You go out {together.rhythm.label}; the last time was {together.rhythm.days_since < 14 ? `${together.rhythm.days_since} days` : `${Math.round(together.rhythm.days_since / 7)} weeks`} ago.
                </Body>
              )}
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.smd }}>
                {together.outings.map((o) => (
                  <Pressable key={o.plan_id} onPress={() => onOpenPlan?.(o.plan_id)} style={s.night} testID={`friend-together-${o.plan_id}`}>
                    <Feather name="star" size={16} color="#F1C6A8" />
                    <Text style={s.nightTitle} numberOfLines={2}>{o.title}</Text>
                    <Text style={s.nightWhen}>{new Date(o.start_at).toLocaleDateString([], { month: "short", day: "numeric" })}</Text>
                  </Pressable>
                ))}
              </ScrollView>
            </>
          )}
        </View>

        <View style={{ gap: spacing.smd }}>
          <Text style={s.kicker}>Groups you share</Text>
          {!groups ? <Skeleton height={76} /> : shared.length === 0 ? (
            <Body muted style={{ fontSize: 13.5 }}>None yet. Make one on the Friends tab, or start a plan for the two of you.</Body>
          ) : shared.map((g) => {
            const open = plans.filter((p) => p.group_id === g.id && live(p)).length;
            return (
              <Pressable key={g.id} onPress={() => onOpenGroup(g)} style={({ pressed }) => [s.group, pressed && { opacity: 0.9 }]} testID={`friend-group-${g.id}`}>
                <AvatarStack people={g.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={40} max={3} ringColor="#F6F3F2" />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text style={s.groupName} numberOfLines={1}>{g.name}</Text>
                  <Text style={s.groupSub}>{open ? `${open} ${open === 1 ? "plan" : "plans"} open` : `${g.members.length} members`}</Text>
                </View>
                <Feather name="chevron-right" size={18} color={colors.faint} />
              </Pressable>
            );
          })}
        </View>
        <View style={{ height: spacing.lg }} />
      </View>
    </ScrollView>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  const s = useStyles();
  return (
    <View style={s.stat}>
      <Text style={s.statValue} numberOfLines={1}>{value}</Text>
      <Text style={s.statLabel}>{label}</Text>
    </View>
  );
}

const CREAM = "#FAF0E0";

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  cover: { height: 300, justifyContent: "flex-end", overflow: "hidden", backgroundColor: colors.surfaceInverse },
  coverInitial: { position: "absolute", alignSelf: "center", top: 60, fontFamily: fonts.display, fontSize: 140, color: "rgba(250,240,224,0.18)" },
  glass: { position: "absolute", top: spacing.lg, left: spacing.lg, width: 40, height: 40, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", alignItems: "center", justifyContent: "center" },
  coverFoot: { paddingHorizontal: 20, paddingBottom: 18, gap: 4 },
  name: { fontFamily: fonts.display, fontSize: 34, lineHeight: 36, color: CREAM },
  handle: { fontFamily: fonts.regular, fontSize: 14, color: "rgba(250,240,224,0.8)" },
  body: { padding: spacing.lg, gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  actions: { flexDirection: "row", gap: spacing.smd },
  action: { flex: 1, flexBasis: 0, height: 52, borderRadius: 14, alignItems: "center", justifyContent: "center" },
  soon: { fontFamily: fonts.bold, fontSize: 9.5, letterSpacing: 0.8, textTransform: "uppercase", color: colors.faint, marginTop: 2 },
  actionText: { fontFamily: fonts.semibold, fontSize: 15 },
  stats: { flexDirection: "row", gap: spacing.smd },
  stat: { flex: 1, flexBasis: 0, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl, padding: spacing.md, gap: 2 },
  statValue: { fontFamily: fonts.display, fontSize: 24, lineHeight: 30, color: colors.onSurface },
  statLabel: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  night: { width: 140, height: 104, borderRadius: radius.mdl, padding: spacing.md, justifyContent: "space-between", backgroundColor: colors.surfaceInverse },
  nightTitle: { fontFamily: fonts.semibold, fontSize: 14, lineHeight: 17, color: "#FFFFFF" },
  nightWhen: { fontFamily: fonts.regular, fontSize: 11.5, color: "rgba(255,255,255,0.75)" },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  group: { flexDirection: "row", alignItems: "center", gap: 14, backgroundColor: "#F6F3F2", borderRadius: radius.lg, borderWidth: 1, borderColor: "rgba(224,192,181,0.3)", padding: spacing.lg },
  groupName: { fontFamily: fonts.regular, fontSize: 17, color: colors.onSurface },
  groupSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.muted },
}));
