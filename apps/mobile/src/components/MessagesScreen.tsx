import React, { useCallback, useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, StyleSheet, ActivityIndicator } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { getConversations } from "../services/chatApi";
import { ConversationItem, User } from "../types";
import { ChatIcon, FriendsIcon, SparkleIcon } from "./Icons";

// The Messages hub (the "Messages & Groups Hub" mock): every chat in one list, newest first.
// Group chats, plans' shared chats and past 1:1 chats with SeatAll. Read-only: tapping opens the chat.
// The list reloads whenever the tab opens. It is a plain ScrollView with every row rendered, like Home: a FlatList
// renders ~10 rows and adds more only when the list itself scrolls, but on the web the page scrolls instead, so
// the last chats never appeared and the end of the list sat behind the tab bar.

type Props = {
  user: User;
  onOpen: (c: ConversationItem) => void;
  onNewChat: () => void;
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

export default function MessagesScreen({ user, onOpen, onNewChat }: Props) {
  const [items, setItems] = useState<ConversationItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    return getConversations(user.user_id).then((c) => { setItems(c); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id]);
  useEffect(() => { load(); }, [load]);

  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Text style={styles.title}>Messages</Text>
        <Pressable onPress={onNewChat} style={styles.newChat} accessibilityRole="button">
          <SparkleIcon color={COLORS.card} size={13} />
          <Text style={styles.newChatText}>New chat with SeatAll</Text>
        </Pressable>
      </View>
      {!items && !error && <ActivityIndicator color={COLORS.primary} style={{ marginTop: 30 }} />}
      {!!error && <Text style={styles.err}>{error}</Text>}
      {!!items && (
        <ScrollView style={styles.scroll} contentContainerStyle={styles.list} showsVerticalScrollIndicator={false}>
          {items.length === 0 && <Text style={styles.empty}>No conversations yet. Start a chat with SeatAll.</Text>}
          {items.map((item) => (
            <Pressable key={`${item.kind}-${item.conversation_id ?? item.plan_id}`} onPress={() => onOpen(item)}
              style={styles.row} accessibilityRole="button">
              <View style={[styles.icon, item.kind === "private" && styles.iconSeatall]}>
                {item.kind === "group" ? <FriendsIcon color={COLORS.primary} size={18} />
                  : item.kind === "plan" ? <ChatIcon color={COLORS.primary} size={18} />
                  : <SparkleIcon color={COLORS.card} size={16} />}
              </View>
              <View style={styles.flex}>
                <View style={styles.top}>
                  <Text style={styles.name} numberOfLines={1}>{item.title}</Text>
                  <View style={styles.chip}><Text style={styles.chipText}>{KIND[item.kind]}</Text></View>
                  <Text style={styles.time}>{ago(item.last_at)}</Text>
                </View>
                <Text style={styles.preview} numberOfLines={2}>
                  {item.last_text
                    ? <>{!!item.last_sender && <Text style={styles.sender}>{item.last_sender}: </Text>}{plain(item.last_text)}</>
                    : <Text style={styles.faint}>No messages yet</Text>}
                </Text>
                {item.plan_status === "booked" && <Text style={styles.booked}>Booked ✓</Text>}
              </View>
            </Pressable>
          ))}
          <Text style={styles.footer}>Private chats with SeatAll are only visible to you.</Text>
        </ScrollView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.bg },
  header: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 20,
    paddingTop: 18, paddingBottom: 8, maxWidth: 760, width: "100%", alignSelf: "center" },
  title: { fontFamily: FONT.bold, fontSize: 28, color: COLORS.text },
  newChat: { flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: COLORS.primary, borderRadius: 999,
    paddingVertical: 9, paddingHorizontal: 14 },
  newChatText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.card },
  scroll: { flex: 1 },                    // fill the space above the tab bar and scroll inside it
  list: { padding: 16, paddingBottom: 96, gap: 10, maxWidth: 760, width: "100%", alignSelf: "center" },   // 96: clear of the tab bar, like Home
  row: { flexDirection: "row", gap: 12, backgroundColor: COLORS.card, borderRadius: 16, padding: 14,
    borderWidth: 1, borderColor: COLORS.hairSoft },
  icon: { width: 44, height: 44, borderRadius: 22, backgroundColor: COLORS.peach, alignItems: "center", justifyContent: "center" },
  iconSeatall: { backgroundColor: COLORS.primary },
  flex: { flex: 1, minWidth: 0 },
  top: { flexDirection: "row", alignItems: "center", gap: 8 },
  name: { fontFamily: FONT.bold, fontSize: 16, color: COLORS.text, flexShrink: 1 },
  chip: { backgroundColor: COLORS.sand, borderRadius: 999, paddingVertical: 2, paddingHorizontal: 8 },
  chipText: { fontFamily: FONT.semibold, fontSize: 11, color: COLORS.inkSoft },
  time: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.primary, marginLeft: "auto" },
  preview: { fontFamily: FONT.regular, fontSize: 14, color: COLORS.inkSoft, marginTop: 4, lineHeight: 19 },
  sender: { fontFamily: FONT.semibold, color: COLORS.primary },
  faint: { color: COLORS.faint },
  booked: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.good, marginTop: 4 },
  empty: { fontFamily: FONT.regular, fontSize: 14, color: COLORS.muted, textAlign: "center", marginTop: 30 },
  footer: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.faint, textAlign: "center", paddingVertical: 10 },
  err: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.primaryDark, padding: 20 },
});
