import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "../services/calendarApi";
import { getFriends, getGroups } from "../services/chatApi";
import { FriendPerson, MyGroup, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Caption, Card, ComingSoon, EmptyState, Skeleton, toneFor } from "./ui";

// The Friends tab (the v2 design handoff, screen 13) on our rules: friends are one-sided adds plus everyone you share
// a group with; anyone becomes a friend by @handle or exact email; a group is made from your friends and you're its
// admin. Two dismissible cards on top: Sync Contacts (coming soon, S16c) and Connect Calendar (only when it isn't
// connected). Groups as a bento with a Create group tile; friends as cards. Select picks friends and "Start a group
// chat" opens Create group with them already picked. Tapping a friend opens their profile (V14); the Plan pill opens
// your private SeatAll chat with a plan for the two of you ready to send (nothing is sent). The design's "rhythm" pill and
// online dot have no data behind them, so they're left out. Nobody's preferences are shown here.

type Props = {
  user: User;
  onOpenGroup: (group: MyGroup) => void;
  onAddFriend: () => void;
  onNewGroup: (withIds?: string[]) => void;
  onMessages: () => void;
  onPlanWith: (friend: FriendPerson) => void;
  onOpenFriend: (friend: FriendPerson) => void;
};

const GROUPS_SHOWN = 3;      // with the Create group tile, two rows of the bento; See all shows the rest
const DISMISS = (uid: string, card: string) => `seatall.friends.${card}.dismissed.${uid}`;
const store = typeof localStorage !== "undefined" ? localStorage : null;

export default function FriendsScreen({ user, onOpenGroup, onAddFriend, onNewGroup, onPlanWith, onOpenFriend }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [groups, setGroups] = useState<MyGroup[] | null>(null);
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calNote, setCalNote] = useState<string | null>(null);
  const [hidden, setHidden] = useState<{ sync: boolean; cal: boolean }>({ sync: true, cal: true });
  const [allGroups, setAllGroups] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);

  useEffect(() => {
    setHidden({ sync: !!store?.getItem(DISMISS(user.user_id, "sync")), cal: !!store?.getItem(DISMISS(user.user_id, "calendar")) });
  }, [user.user_id]);
  const dismiss = (card: "sync" | "cal") => {
    store?.setItem(DISMISS(user.user_id, card === "cal" ? "calendar" : card), "1");
    setHidden((h) => ({ ...h, [card]: true }));
  };

  // also on coming back from Add friend / Create group
  const load = useCallback(() => {
    setError(null);
    Promise.all([getGroups(user.user_id), getFriends(user.user_id)])
      .then(([g, f]) => { setGroups(g); setFriends(f); })
      .catch((e) => setError(e.message || "Couldn't load your friends."));
    getCalendarStatus(user.user_id).then(setCal).catch(() => setCal(null));
  }, [user.user_id]);
  useFocusEffect(load);

  const loading = !error && (!groups || !friends);
  const showCal = !!cal?.configured && !cal.connected && !hidden.cal;
  const shownGroups = allGroups ? groups ?? [] : (groups ?? []).slice(0, GROUPS_SHOWN);
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const stopSelecting = () => { setSelecting(false); setPicked([]); };

  return (
    <View style={s.root} testID="friends-screen">
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        {(!hidden.sync || showCal) && (
          <View style={{ gap: spacing.md }}>
            {!hidden.sync && (
              <Prompt icon="users" tint={colors.peachAlt} title="Sync Contacts" sub="Find friends instantly" soon
                onDismiss={() => dismiss("sync")} testID="friends-sync-card" />
            )}
            {showCal && (
              <Prompt icon="calendar" tint={colors.surfaceTertiary} title="Connect Calendar" sub="Avoid schedule conflicts"
                onPress={async () => setCalNote(await startCalendarConnect(user.user_id))} onDismiss={() => dismiss("cal")} testID="friends-calendar-card" />
            )}
            {!!calNote && <Caption style={{ color: colors.error }}>{calNote}</Caption>}
          </View>
        )}

        {error ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={load} />
          </Card>
        ) : (
          <>
            <View style={{ gap: 14 }}>
              <View style={s.sectionHead}>
                <Text style={s.sectionTitle}>Groups</Text>
                {(groups?.length ?? 0) > GROUPS_SHOWN && (
                  <Pressable onPress={() => setAllGroups((a) => !a)} hitSlop={8} testID="friends-groups-all">
                    <Text style={s.link}>{allGroups ? "Show less" : "See All"}</Text>
                  </Pressable>
                )}
              </View>
              <View style={{ gap: 14 }}>
                {pairs([
                  <Pressable key="new" onPress={() => onNewGroup()} style={[s.tile, s.createTile]} testID="friends-create-group-card">
                    <View style={s.plus}><Feather name="plus" size={22} color={colors.brandPrimary} /></View>
                    <Text style={s.tileName}>Create group</Text>
                  </Pressable>,
                  ...(loading ? [1, 2].map((i) => <View key={`sk${i}`} style={{ flex: 1 }}><Skeleton height={170} /></View>) : []),
                  ...shownGroups.map((g) => (
                    <Pressable key={g.id} onPress={() => onOpenGroup(g)} style={s.tile} testID={`group-card-${g.id}`}>
                      <AvatarStack people={g.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))}
                        size={40} max={3} ringColor="#F6F3F2" />
                      <View>
                        <Text style={s.tileName} numberOfLines={2}>{g.name}</Text>
                        <Text style={s.tileSub}>{g.members.length} members{g.is_admin ? " · admin" : ""}</Text>
                      </View>
                    </Pressable>
                  )),
                ]).map((row, i) => <View key={i} style={s.bentoRow}>{row}{row.length === 1 && <View style={{ flex: 1, flexBasis: 0, paddingHorizontal: 21 }} />}</View>)}
              </View>
            </View>

            <View style={{ gap: 14 }}>
              <View style={s.sectionHead}>
                <Text style={s.sectionTitle}>Friends</Text>
                <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
                  {!!friends?.length && (
                    <Pressable onPress={() => (selecting ? stopSelecting() : setSelecting(true))} hitSlop={8} testID="friends-select">
                      <Text style={s.link}>{selecting ? "Cancel" : "Select"}</Text>
                    </Pressable>
                  )}
                  {!!friends && <View style={s.total}><Text style={s.totalText}>{friends.length} Total</Text></View>}
                </View>
              </View>
              {loading && [1, 2, 3].map((i) => <Skeleton key={i} height={88} />)}
              {(friends ?? []).map((f) => {
                const on = picked.includes(f.id);
                return (
                  <View key={f.id} style={[s.friend, on && s.friendOn]}>
                    <Pressable onPress={() => (selecting ? toggle(f.id) : onOpenFriend(f))}
                      style={({ pressed }) => [s.friendMain, pressed && { opacity: 0.85 }]} testID={`friend-row-${f.id}`}
                      accessibilityRole={selecting ? "checkbox" : "button"} accessibilityState={selecting ? { checked: on } : undefined}>
                      {selecting && (
                        <View style={[s.box, on && s.boxOn]}>{on && <Feather name="check" size={14} color={colors.onBrandPrimary} />}</View>
                      )}
                      <View style={s.face}>
                        <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={56} />
                        {!!f.photo_url && <Image source={{ uri: f.photo_url }} style={s.photo} contentFit="cover" />}
                      </View>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Text style={s.friendName} numberOfLines={1}>{f.display_name}</Text>
                        <Text style={s.handle} numberOfLines={1}>@{f.handle}{f.via === "group" ? " · from your groups" : ""}</Text>
                      </View>
                    </Pressable>
                    {!selecting && (
                      <Pressable onPress={() => onPlanWith(f)} hitSlop={6} style={s.planPill} accessibilityRole="button"
                        accessibilityLabel={`Plan something with ${f.display_name}`} testID={`friend-plan-${f.id}`}>
                        <Feather name="coffee" size={13} color={colors.brandPrimary} />
                        <Text style={s.planText}>Plan</Text>
                      </Pressable>
                    )}
                  </View>
                );
              })}
              {friends?.length === 0 && (
                <EmptyState icon="users" title="No friends yet" body="Add someone by @handle or email to start planning together."
                  action="Find friends" onAction={onAddFriend} />
              )}
            </View>
          </>
        )}
      </ScrollView>

      {selecting ? (
        <View style={s.selectBar} testID="friends-select-bar">
          <Text style={s.selectCount}>{picked.length} selected</Text>
          <Pressable disabled={!picked.length} onPress={() => { const ids = picked; stopSelecting(); onNewGroup(ids); }}
            style={[s.selectBtn, !picked.length && { opacity: 0.45 }]} testID="friends-start-group-chat">
            <Text style={s.selectBtnText}>Start a group chat</Text>
          </Pressable>
        </View>
      ) : (
        <Pressable onPress={onAddFriend} style={({ pressed }) => [s.fab, pressed && { backgroundColor: colors.brandSecondary }]}
          accessibilityRole="button" accessibilityLabel="Add friend" testID="friends-add-button">
          <Feather name="user-plus" size={24} color={colors.onBrandPrimary} />
        </Pressable>
      )}
    </View>
  );
}

/** The bento's rows: two tiles each (an odd last tile keeps half the width). */
const pairs = (tiles: React.ReactElement[]) => tiles.reduce<React.ReactElement[][]>((rows, tile, i) => {
  if (i % 2 === 0) rows.push([tile]); else rows[rows.length - 1].push(tile);
  return rows;
}, []);

function Prompt({ icon, tint, title, sub, soon, onPress, onDismiss, testID }: {
  icon: React.ComponentProps<typeof Feather>["name"]; tint: string; title: string; sub: string; soon?: boolean;
  onPress?: () => void; onDismiss: () => void; testID?: string;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <View style={s.prompt} testID={testID}>
      <View style={[s.promptIcon, { backgroundColor: tint }]}><Feather name={icon} size={24} color={colors.brandPrimary} /></View>
      <Pressable onPress={onPress} disabled={!onPress} style={{ flex: 1, gap: 2 }} accessibilityRole={onPress ? "button" : undefined}
        accessibilityState={soon ? { disabled: true } : undefined}>
        <Text style={[s.promptTitle, soon && { opacity: 0.6 }]}>{title}</Text>
        <Text style={s.promptSub}>{sub}</Text>
        {soon && <View style={{ alignSelf: "flex-start", marginTop: 4 }}><ComingSoon inline /></View>}
      </Pressable>
      <Pressable onPress={onDismiss} hitSlop={8} style={s.dismiss} accessibilityLabel={`Dismiss ${title}`}>
        <Feather name="x" size={18} color={colors.faint} />
      </Pressable>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingTop: 14, paddingBottom: 120, gap: 26, maxWidth: 760, width: "100%", alignSelf: "center" },
  prompt: { flexDirection: "row", alignItems: "center", gap: 14, backgroundColor: colors.surfaceSecondary, borderRadius: radius.mdl, borderWidth: 1, borderColor: colors.hairSoft, paddingVertical: 14, paddingLeft: spacing.lg, paddingRight: 40 },
  promptIcon: { width: 56, height: 56, borderRadius: 14, alignItems: "center", justifyContent: "center" },
  promptTitle: { fontFamily: fonts.medium, fontSize: 17, color: colors.onSurface },
  promptSub: { fontFamily: fonts.regular, fontSize: 15, color: colors.muted },
  dismiss: { position: "absolute", top: 8, right: 8, width: 32, height: 32, alignItems: "center", justifyContent: "center" },
  sectionHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: spacing.sm },
  sectionTitle: { fontFamily: fonts.display, fontSize: 24, color: colors.onSurface },
  link: { fontFamily: fonts.semibold, fontSize: 15, color: colors.brandPrimary },
  bentoRow: { flexDirection: "row", gap: 14 },
  tile: { flex: 1, flexBasis: 0, minWidth: 0, minHeight: 170, borderRadius: radius.xl, backgroundColor: "#F6F3F2", borderWidth: 1, borderColor: "rgba(224,192,181,0.3)", padding: 20, justifyContent: "space-between", gap: spacing.lg },
  createTile: { alignItems: "center", justifyContent: "center", gap: spacing.md },
  plus: { width: 52, height: 52, borderRadius: 26, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  tileName: { fontFamily: fonts.medium, fontSize: 17, lineHeight: 22, color: colors.onSurface },
  tileSub: { fontFamily: fonts.regular, fontSize: 15, color: colors.muted },
  total: { height: 36, paddingHorizontal: 14, borderRadius: radius.pill, backgroundColor: "#EAE7E7", justifyContent: "center" },
  totalText: { fontFamily: fonts.regular, fontSize: 15, color: colors.inkSoft },
  friend: { flexDirection: "row", alignItems: "center", gap: 14, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.hairSoft, padding: spacing.lg },
  friendMain: { flex: 1, minWidth: 0, flexDirection: "row", alignItems: "center", gap: 14 },
  friendOn: { backgroundColor: colors.surfaceTertiary, borderColor: colors.peachDeep },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  boxOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  face: { width: 56, height: 56, borderRadius: 28, overflow: "hidden" },
  photo: { position: "absolute", top: 0, left: 0, width: 56, height: 56 },
  friendName: { fontFamily: fonts.medium, fontSize: 17, lineHeight: 22, color: colors.onSurface },
  handle: { fontFamily: fonts.regular, fontSize: 15, color: colors.muted },
  planPill: { height: 36, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, borderWidth: 1, borderColor: colors.peachDeep, flexDirection: "row", alignItems: "center", gap: 6 },
  planText: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.brandDeep },
  selectBar: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingTop: spacing.smd, paddingBottom: 14, paddingHorizontal: spacing.lg, borderTopWidth: 1, borderTopColor: colors.hairSoft, backgroundColor: colors.surfaceDetail },
  selectCount: { flex: 1, fontFamily: fonts.regular, fontSize: 13, color: colors.inkSoft },
  selectBtn: { height: 44, paddingHorizontal: spacing.lg, borderRadius: radius.md, backgroundColor: colors.brandPrimary, justifyContent: "center" },
  selectBtnText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.onBrandPrimary },
  fab: { position: "absolute", right: spacing.lg, bottom: 24, width: 60, height: 60, borderRadius: 30, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", shadowColor: colors.brandPrimary, shadowOpacity: 0.35, shadowRadius: 20, shadowOffset: { width: 0, height: 8 } },
}));
