import Feather from "@react-native-vector-icons/feather";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getGroups } from "../services/chatApi";
import { MyGroup } from "../types";
import { AvatarStack, Card, EmptyState, Header, Skeleton, toneFor } from "./ui";

// M4 of the mood board redesign: "Find places with this mood" asks who it is for before it types the request. Nothing
// is sent from here: each choice opens a chat with the request typed in, and the person presses send. The mood itself
// stays private; only the request text goes into the chat.

/** "Who's coming?": just me (the private SeatAll chat), one of your groups, or a new group with friends. */
export function MoodWhoScreen({ userId, onBack, onJustMe, onGroup, onNewGroup }: {
  userId: string; onBack: () => void; onJustMe: () => void; onGroup: (g: MyGroup) => void; onNewGroup: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [groups, setGroups] = useState<MyGroup[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => { setError(null); getGroups(userId).then((g) => setGroups(g.filter((x) => x.conversation_id))).catch((e) => setError(e.message)); };
  useEffect(load, [userId]);

  return (
    <View style={s.root} testID="mood-who-screen">
      <Header title="Who's coming?" onBack={onBack} />
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <Text style={s.intro}>Pick who this is for. The request opens in their chat; nothing is sent until you press send.</Text>

        <Card onPress={onJustMe} testID="mood-who-me" style={s.row}>
          <View style={s.icon}><Feather name="user" size={20} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1 }}>
            <Text style={s.rowTitle}>Just me</Text>
            <Text style={s.rowSub}>Your private SeatAll chat</Text>
          </View>
          <Feather name="chevron-right" size={20} color={colors.faint} />
        </Card>

        <Text style={s.kicker}>Your groups</Text>
        {error ? (
          <EmptyState icon="alert-circle" title="Couldn't load your groups" body={error} action="Try again" onAction={load} />
        ) : !groups ? (
          <Skeleton height={72} />
        ) : groups.length === 0 ? (
          <Text style={s.none}>You aren't in a group yet. Make one below.</Text>
        ) : groups.map((g) => (
          <Card key={g.id} onPress={() => onGroup(g)} testID={`mood-who-${g.id}`} style={s.row}>
            <AvatarStack people={g.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={32} />
            <View style={{ flex: 1 }}>
              <Text style={s.rowTitle} numberOfLines={1}>{g.name}</Text>
              <Text style={s.rowSub}>{g.members.length} {g.members.length === 1 ? "person" : "people"}</Text>
            </View>
            <Feather name="chevron-right" size={20} color={colors.faint} />
          </Card>
        ))}

        <Pressable onPress={onNewGroup} style={s.newGroup} testID="mood-who-new-group" accessibilityRole="button">
          <Feather name="plus-circle" size={20} color={colors.brandDeep} />
          <Text style={s.newGroupText}>New group with friends</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.md, maxWidth: 760, width: "100%", alignSelf: "center" },
  intro: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.muted },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted, marginTop: spacing.sm },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  icon: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  rowTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  rowSub: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted, marginTop: 2 },
  none: { fontFamily: fonts.regular, fontSize: 14, color: colors.muted },
  newGroup: { height: 64, borderRadius: radius.xl, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#E3B9AE", flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  newGroupText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.brandDeep },
}));
