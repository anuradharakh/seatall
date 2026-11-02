// "Who's this plan with?" (the v2 design handoff, screen 5): every "Start a plan" opens this one sheet, mounted once
// in the app layout. A group opens its chat (tag @SeatAll there); "Just me for now" opens the private SeatAll chat;
// "Pick friends" lists your friends and opens the private chat with "Let's plan something with @a and @b" ready to
// send: SeatAll confirms the invites and the plan gets its own shared chat, no new group (decided 2026-11-02, B-V6).
// Whoever starts organizes.

import Feather from "@react-native-vector-icons/feather";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";

import { Avatar, AvatarStack, Body, Button, Caption, Sheet, Skeleton, toneFor } from "./components/ui";
import { fonts, makeStyles, radius, spacing, useTheme } from "./constants/theme";
import { useNav } from "./navigation";
import { getFriends, getGroups } from "./services/chatApi";
import { useSession } from "./session";
import { FriendPerson, MyGroup } from "./types";

const StartPlanCtx = createContext<{ open: () => void }>({ open: () => {} });
export const useStartPlan = () => useContext(StartPlanCtx);

export function StartPlanProvider({ children }: { children: React.ReactNode }) {
  const [visible, setVisible] = useState(false);
  const open = useCallback(() => setVisible(true), []);
  const value = useMemo(() => ({ open }), [open]);
  return (
    <StartPlanCtx.Provider value={value}>
      {children}
      <StartPlanSheet visible={visible} onClose={() => setVisible(false)} />
    </StartPlanCtx.Provider>
  );
}

function StartPlanSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const { user } = useSession();
  const nav = useNav();
  const [groups, setGroups] = useState<MyGroup[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [picked, setPicked] = useState<FriendPerson[]>([]);

  useEffect(() => {
    if (!visible || !user) return;
    setError(null); setPicking(false); setPicked([]);
    getGroups(user.user_id).then(setGroups).catch((e) => setError(e.message));
  }, [visible, user?.user_id]);
  const startPicking = () => {
    setPicking(true);
    if (user && !friends) getFriends(user.user_id).then(setFriends).catch((e) => setError(e.message));
  };
  const toggle = (f: FriendPerson) => setPicked((p) => (p.some((x) => x.id === f.id) ? p.filter((x) => x.id !== f.id) : [...p, f]));
  const handles = picked.map((f) => `@${f.handle}`);
  const ask = `Let's plan something with ${handles.length < 2 ? handles.join("") : `${handles.slice(0, -1).join(", ")} and ${handles[handles.length - 1]}`}`;

  const go = (fn: () => void) => { onClose(); fn(); };

  if (picking) {
    return (
      <Sheet visible={visible} onClose={onClose} title="Pick friends" testID="start-plan-sheet">
        <View style={{ gap: spacing.sm }}>
          {error ? <Body muted>{error}</Body> : !friends ? <Skeleton height={64} /> : friends.map((f) => {
            const on = picked.some((x) => x.id === f.id);
            return (
              <Pressable key={f.id} onPress={() => toggle(f)} style={[s.row, on && { borderColor: colors.brandPrimary }]}
                accessibilityRole="checkbox" accessibilityState={{ checked: on }} testID={`start-plan-friend-${f.handle}`}>
                <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={34} />
                <View style={{ flex: 1 }}>
                  <Text style={s.name} numberOfLines={1}>{f.display_name}</Text>
                  <Caption numberOfLines={1}>@{f.handle}</Caption>
                </View>
                <View style={[s.check, on && { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary }]}>
                  {on && <Feather name="check" size={13} color={colors.onBrandPrimary} />}
                </View>
              </Pressable>
            );
          })}
          {friends?.length === 0 && <Caption>No friends yet: add someone on the Friends tab.</Caption>}
          <Button title={picked.length ? `Plan with ${picked.length === 1 ? picked[0].display_name : `${picked.length} friends`}` : "Pick at least one"}
            disabled={!picked.length} onPress={() => go(() => nav.goToPlan(ask))} testID="start-plan-with-picked" />
          <Pressable onPress={() => setPicking(false)} style={{ alignSelf: "center", padding: spacing.sm }}><Text style={s.back}>Back</Text></Pressable>
          <Caption style={{ textAlign: "center" }}>SeatAll checks who's invited before anyone is added. Nothing is sent until you press send.</Caption>
        </View>
      </Sheet>
    );
  }

  return (
    <Sheet visible={visible} onClose={onClose} title="Who's this plan with?" testID="start-plan-sheet">
      <View style={{ gap: spacing.sm }}>
        {error ? <Body muted>{error}</Body> : !groups ? <Skeleton height={64} /> : groups.filter((g) => g.conversation_id).map((g) => (
          <Pressable key={g.id} onPress={() => go(() => nav.openGroup(g))} style={({ pressed }) => [s.row, pressed && { opacity: 0.85 }]} testID={`start-plan-group-${g.id}`}>
            <AvatarStack people={g.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={30} max={3} />
            <View style={{ flex: 1 }}>
              <Text style={s.name} numberOfLines={1}>{g.name}</Text>
              <Caption numberOfLines={1}>{g.members.map((m) => m.display_name).join(", ")}</Caption>
            </View>
            <Feather name="chevron-right" size={18} color={colors.faint} />
          </Pressable>
        ))}
        {groups?.length === 0 && <Caption>No groups yet: make one on the Friends tab.</Caption>}
        <View style={s.pair}>
          <Pressable onPress={startPicking} style={[s.half, s.pick]} testID="start-plan-pick-friends">
            <Text style={[s.halfText, { color: colors.clayInk }]}>Pick friends</Text>
          </Pressable>
          <Pressable onPress={() => go(() => nav.goToPlan())} style={[s.half, s.justMe]} testID="start-plan-just-me">
            <Text style={[s.halfText, { color: colors.inkSoft }]}>Just me for now</Text>
          </Pressable>
        </View>
        <Caption style={{ textAlign: "center" }}>In a group chat, tag @SeatAll to start. Whoever starts organizes.</Caption>
      </View>
    </Sheet>
  );
}

const useStyles = makeStyles((colors) => ({
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl, paddingVertical: spacing.md, paddingHorizontal: spacing.mdl },
  name: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  pair: { flexDirection: "row", gap: spacing.sm },
  half: { flex: 1, minHeight: 50, borderRadius: radius.mdl - 2, alignItems: "center", justifyContent: "center", gap: 4, paddingVertical: 6 },
  pick: { backgroundColor: colors.surfaceTertiary },
  justMe: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border },
  halfText: { fontFamily: fonts.semibold, fontSize: 14 },
  check: { width: 24, height: 24, borderRadius: 12, borderWidth: 2, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  back: { fontFamily: fonts.medium, fontSize: 14, color: colors.muted },
}));
