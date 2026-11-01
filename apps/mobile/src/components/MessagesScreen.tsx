import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getConversations } from "../services/chatApi";
import { ConversationItem, User } from "../types";
import { AgentAvatar, Badge, Body, Button, Caption, Card, EmptyState, Header, Skeleton } from "./ui";

// The Messages hub (the "Messages & Groups Hub" mock): every chat in one list, newest first.
// Group chats, plans' shared chats and past 1:1 chats with SeatAll. Read-only: tapping opens the chat.
// The list reloads whenever it opens or you come back to it; unread chats show a count (B1). It is a plain ScrollView with every row rendered, like Home: a FlatList
// renders ~10 rows and adds more only when the list itself scrolls, but on the web the page scrolls instead, so
// the last chats never appeared.

type Props = {
  user: User;
  onOpen: (c: ConversationItem) => void;
  onNewChat: () => void;
  onBack?: () => void;
};

const KIND: Record<ConversationItem["kind"], string> = { group: "Group", plan: "Plan", private: "SeatAll" };

// A one-line preview: SeatAll writes Markdown (**bold**, bullets), which the list shows as plain text.
const plain = (t: string) => t.replace(/\*\*|__|`/g, "").replace(/^\s*[*•-]\s+/gm, "").replace(/\s+/g, " ").trim();

function ago(iso: string | null): string {
  if (!iso) return "";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h ago`;
  if (mins < 60 * 24 * 2) return "Yesterday";
  return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" });
}

export default function MessagesScreen({ user, onOpen, onNewChat, onBack }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [items, setItems] = useState<ConversationItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    return getConversations(user.user_id).then((c) => { setItems(c); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <View style={s.screen}>
      <Header title="Messages" subtitle="Your groups, plans and private SeatAll chats" onBack={onBack} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={s.list} showsVerticalScrollIndicator={false}>
        <Pressable onPress={onNewChat} style={[s.row, s.concierge]} accessibilityRole="button" accessibilityLabel="New chat with SeatAll">
          <AgentAvatar size={44} />
          <View style={s.flex}>
            <Text style={s.name}>New chat with SeatAll</Text>
            <Caption numberOfLines={1}>Private · tell it who, when and the mood</Caption>
          </View>
          <Feather name="chevron-right" size={18} color={colors.brandPrimary} />
        </Pressable>

        {!items && !error && [1, 2, 3].map((i) => <Skeleton key={i} height={76} />)}
        {!!error && (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={load} />
          </Card>
        )}
        {items?.length === 0 && (
          <EmptyState icon="message-circle" title="No conversations yet" body="Start a chat with SeatAll, or open a group and type @SeatAll." />
        )}

        {items?.map((item) => (
          <Pressable key={`${item.kind}-${item.conversation_id ?? item.plan_id}`} onPress={() => onOpen(item)}
            style={({ pressed }) => [s.row, pressed && { opacity: 0.85 }]} accessibilityRole="button">
            {item.kind === "private" ? <AgentAvatar size={44} /> : (
              <View style={s.icon}>
                <Feather name={item.kind === "group" ? "users" : "calendar"} size={18} color={colors.brandPrimary} />
              </View>
            )}
            <View style={s.flex}>
              <View style={s.top}>
                <Text style={[s.name, !!item.unread && s.bold]} numberOfLines={1}>{item.title}</Text>
                <Badge label={KIND[item.kind]} tone="sand" />
                <Text style={[s.time, !!item.unread && { color: colors.brandPrimary }]}>{ago(item.last_at)}</Text>
              </View>
              <View style={s.top}>
              <Text style={[s.preview, s.flex, !!item.unread && { color: colors.onSurface }]} numberOfLines={2}>
                {item.last_text
                  ? <>{!!item.last_sender && <Text style={s.sender}>{item.last_sender}: </Text>}{plain(item.last_text)}</>
                  : <Text style={{ color: colors.faint }}>No messages yet</Text>}
              </Text>
              {!!item.unread && (
                <View style={s.count} accessibilityLabel={`${item.unread} unread`}>
                  <Text style={s.countText}>{item.unread > 99 ? "99+" : item.unread}</Text>
                </View>
              )}
              </View>
              {item.plan_status === "booked" && <View style={{ marginTop: 6 }}><Badge label="Booked ✓" tone="green" /></View>}
            </View>
          </Pressable>
        ))}
        {!!items?.length && <Caption style={s.footer}>Private chats with SeatAll are only visible to you.</Caption>}
      </ScrollView>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surface },
  list: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.sm, maxWidth: 760, width: "100%", alignSelf: "center" },
  row: {
    flexDirection: "row", alignItems: "center", gap: spacing.md, backgroundColor: colors.surfaceSecondary,
    borderRadius: radius.lg, borderWidth: 1, borderColor: colors.hairSoft, padding: spacing.md,
  },
  concierge: { backgroundColor: colors.surfaceTertiary, borderColor: colors.peachDeep, marginBottom: spacing.sm },
  icon: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1, minWidth: 0 },
  top: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  name: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface, flexShrink: 1 },
  time: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted, marginLeft: "auto" },
  preview: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft, marginTop: 4, lineHeight: 19 },
  sender: { fontFamily: fonts.semibold, color: colors.brandPrimary },
  bold: { fontFamily: fonts.bold },
  count: { minWidth: 22, height: 22, borderRadius: 11, paddingHorizontal: 6, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", marginTop: 4 },
  countText: { fontFamily: fonts.bold, fontSize: 11.5, color: colors.onBrandPrimary },
  footer: { textAlign: "center", paddingVertical: spacing.sm, color: colors.faint },
}));
