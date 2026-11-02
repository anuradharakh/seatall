// "Who's this plan with?" (the v2 design handoff, screen 5): every "Start a plan" opens this one sheet, mounted once
// in the app layout. A group opens its chat (tag @SeatAll there); "Just me for now" opens the private SeatAll chat;
// "Pick friends" is coming soon until a chat can be made from a friend selection (B-V6). Whoever starts organizes.

import Feather from "@react-native-vector-icons/feather";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";

import { AvatarStack, Body, Caption, ComingSoon, Sheet, Skeleton, toneFor } from "./components/ui";
import { fonts, makeStyles, radius, spacing, useTheme } from "./constants/theme";
import { useNav } from "./navigation";
import { getGroups } from "./services/chatApi";
import { useSession } from "./session";
import { MyGroup } from "./types";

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

  useEffect(() => {
    if (!visible || !user) return;
    setError(null);
    getGroups(user.user_id).then(setGroups).catch((e) => setError(e.message));
  }, [visible, user?.user_id]);

  const go = (fn: () => void) => { onClose(); fn(); };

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
          <View style={[s.half, s.pick]} accessibilityState={{ disabled: true }} accessibilityLabel="Pick friends, coming soon">
            <Text style={[s.halfText, { color: colors.clayInk, opacity: 0.55 }]}>Pick friends</Text>
            <ComingSoon inline />
          </View>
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
}));
