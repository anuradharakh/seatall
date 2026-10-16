import React from "react";
import { View, Text, Pressable, ScrollView, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { AppNotification } from "../types";

function ago(iso: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" });
}

/** The bell's list. Tapping an alert opens the chat it is about. */
export default function NotificationsPanel({ items, unread, onOpen, onMarkAllRead, onClose }: {
  items: AppNotification[]; unread: number;
  onOpen: (n: AppNotification) => void; onMarkAllRead: () => void; onClose: () => void;
}) {
  return (
    <View style={styles.backdrop}>
      <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel="Close notifications" />
      <View style={styles.panel}>
        <View style={styles.head}>
          <Text style={styles.title}>Notifications</Text>
          {unread > 0 && (
            <Pressable onPress={onMarkAllRead}><Text style={styles.link}>Mark all read</Text></Pressable>
          )}
        </View>
        {items.length === 0 ? (
          <Text style={styles.empty}>Nothing yet. Bookings, cancellations and plan changes show up here.</Text>
        ) : (
          <ScrollView style={{ maxHeight: 420 }}>
            {items.map((n) => (
              <Pressable key={n.id} onPress={() => onOpen(n)} style={[styles.row, !n.read_at && styles.rowUnread]}>
                {!n.read_at && <View style={styles.dot} />}
                <View style={{ flex: 1 }}>
                  <Text style={styles.body}>{n.body}</Text>
                  <Text style={styles.when}>{ago(n.created_at)}</Text>
                </View>
              </Pressable>
            ))}
          </ScrollView>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0, zIndex: 20 },
  panel: {
    position: "absolute", top: 56, right: 12, width: 340, maxWidth: "94%", backgroundColor: COLORS.card,
    borderRadius: 18, borderWidth: 1, borderColor: COLORS.border, padding: 12,
    shadowColor: "#000", shadowOpacity: 0.12, shadowRadius: 16,
  },
  head: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingBottom: 8 },
  title: { fontFamily: FONT.display, fontSize: 18, color: COLORS.text },
  link: { fontFamily: FONT.semibold, fontSize: 12.5, color: COLORS.primary },
  empty: { fontFamily: FONT.regular, fontSize: 13.5, lineHeight: 19, color: COLORS.muted, paddingVertical: 12 },
  row: { flexDirection: "row", gap: 8, paddingVertical: 10, paddingHorizontal: 8, borderRadius: 12 },
  rowUnread: { backgroundColor: COLORS.paperDeep },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: COLORS.primary, marginTop: 6 },
  body: { fontFamily: FONT.regular, fontSize: 13.5, lineHeight: 19, color: COLORS.text },
  when: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.faint, marginTop: 2 },
});
