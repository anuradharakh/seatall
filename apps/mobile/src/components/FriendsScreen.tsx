import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "../services/calendarApi";
import { getFriends, getGroups } from "../services/chatApi";
import { FriendPerson, MyGroup, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Caption, Card, EmptyState, Header, IconButton, SectionLabel, Skeleton, toneFor } from "./ui";

// The Friends tab (the prototype's look) on our rules: friends are one-sided adds plus everyone you share a group
// with; anyone becomes a friend by @handle or exact email; a group is made from your friends and you're its admin.
// Tapping a friend opens your private SeatAll chat with a plan for the two of you ready to send (nothing is sent).
// Nobody's preferences are shown here: dietary needs are never tied to a name.

type Props = {
  user: User;
  onOpenGroup: (group: MyGroup) => void;
  onAddFriend: () => void;
  onNewGroup: () => void;
  onMessages: () => void;
  onPlanWith: (friend: FriendPerson) => void;
};

export default function FriendsScreen({ user, onOpenGroup, onAddFriend, onNewGroup, onMessages, onPlanWith }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [groups, setGroups] = useState<MyGroup[] | null>(null);
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calNote, setCalNote] = useState<string | null>(null);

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

  return (
    <View style={s.root} testID="friends-screen">
      <Header title="Friends" subtitle={friends && groups ? `${friends.length} people · ${groups.length} groups` : undefined}
        right={<IconButton icon="user-plus" onPress={onAddFriend} testID="friends-add-button" />} />
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View style={{ gap: spacing.sm }}>
          <Promo icon="user-plus" title="Find friends by @handle" sub="Adding is one-sided: no requests to wait on" onPress={onAddFriend} />
          <Promo icon="message-circle" title="Messages" sub="Group chats, plan chats and your private SeatAll chats" onPress={onMessages} />
          {!!cal?.configured && !cal.connected && (
            <Promo icon="calendar" title="Connect calendar" sub="So SeatAll suggests times when everyone is free"
              onPress={async () => setCalNote(await startCalendarConnect(user.user_id))} />
          )}
          {!!calNote && <Caption style={{ color: colors.error }}>{calNote}</Caption>}
        </View>

        {error ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={load} />
          </Card>
        ) : (
          <>
            <View>
              <SectionLabel action="Create" onAction={onNewGroup}>Groups</SectionLabel>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.md, paddingRight: spacing.sm }}>
                <Pressable onPress={onNewGroup} style={[s.group, s.newGroup]} testID="friends-create-group-card">
                  <View style={s.plus}><Feather name="plus" size={20} color={colors.brandPrimary} /></View>
                  <Text style={s.groupName}>Create group</Text>
                </Pressable>
                {loading && [1, 2].map((i) => <Skeleton key={i} height={120} style={{ width: 160 }} />)}
                {(groups ?? []).map((g) => (
                  <Pressable key={g.id} onPress={() => onOpenGroup(g)} style={s.group} testID={`group-card-${g.id}`}>
                    <AvatarStack people={g.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={30} max={3} />
                    <View>
                      <Text style={s.groupName} numberOfLines={1}>{g.name}</Text>
                      <Caption>{g.members.length} members{g.is_admin ? " · admin" : ""}</Caption>
                    </View>
                  </Pressable>
                ))}
              </ScrollView>
            </View>

            <View style={{ gap: spacing.sm }}>
              <SectionLabel>Friends</SectionLabel>
              {loading && [1, 2, 3].map((i) => <Skeleton key={i} height={68} />)}
              {(friends ?? []).map((f) => (
                <Card key={f.id} onPress={() => onPlanWith(f)} style={s.friend} testID={`friend-row-${f.id}`}>
                  <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={44} />
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={s.friendName}>{f.display_name}</Text>
                    <Caption numberOfLines={1}>@{f.handle}{f.via === "group" ? " · from your groups" : ""}</Caption>
                  </View>
                  <View style={s.planPill} accessibilityLabel={`Plan something with ${f.display_name}`}>
                    <Feather name="coffee" size={14} color={colors.brandPrimary} />
                  </View>
                </Card>
              ))}
              {friends?.length === 0 && (
                <EmptyState icon="users" title="No friends yet" body="Add someone by @handle or email to start planning together."
                  action="Find friends" onAction={onAddFriend} />
              )}
            </View>
          </>
        )}
      </ScrollView>
    </View>
  );
}

function Promo({ icon, title, sub, onPress }: { icon: React.ComponentProps<typeof Feather>["name"]; title: string; sub: string; onPress: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [s.promo, pressed && { opacity: 0.85 }]} accessibilityRole="button">
      <View style={s.promoIcon}><Feather name={icon} size={18} color={colors.brandPrimary} /></View>
      <View style={{ flex: 1 }}><Text style={s.promoTitle}>{title}</Text><Caption>{sub}</Caption></View>
      <Feather name="chevron-right" size={18} color={colors.faint} />
    </Pressable>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xl, maxWidth: 760, width: "100%", alignSelf: "center" },
  promo: { flexDirection: "row", alignItems: "center", gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, borderWidth: 1, borderColor: colors.hairSoft, padding: spacing.md },
  promoIcon: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  promoTitle: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  group: { width: 160, height: 120, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.md, justifyContent: "space-between" },
  newGroup: { alignItems: "center", justifyContent: "center", borderStyle: "dashed" },
  groupName: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  plus: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", marginBottom: spacing.sm },
  friend: { padding: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.md },
  friendName: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  planPill: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
}));
