import React, { useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, StyleSheet } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { AvatarTone } from "../constants/colors";
import { Group, User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import { ArrowRightIcon } from "./Icons";

type Props = {
  user: User;
  onStartChat: (starterText?: string) => void;
};

const TONES: AvatarTone[] = ["clay", "peach", "sand", "olive", "sky", "rose"];

// Stable tone per name so the same person looks the same everywhere.
function toneFor(name: string): AvatarTone {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
  return TONES[h % TONES.length];
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <Text style={styles.sectionLabel}>{children}</Text>;
}

export default function FriendsScreen({ user, onStartChat }: Props) {
  const [groups, setGroups] = useState<Group[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setFailed(false);
    fetch(`${API_BASE_URL}/users/${user.user_id}/groups`)
      .then((res) => res.json())
      .then((data: Group[]) => {
        if (alive) setGroups(Array.isArray(data) ? data : []);
      })
      .catch(() => alive && setFailed(true))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [user.user_id]);

  // Everyone across your groups (minus you), with which groups you share.
  const peopleMap = new Map<string, { name: string; groups: string[] }>();
  groups.forEach((g) => {
    g.members.forEach((m) => {
      if (m.user_id === user.user_id) return;
      const entry = peopleMap.get(m.user_id) || { name: m.name, groups: [] };
      entry.groups.push(g.name);
      peopleMap.set(m.user_id, entry);
    });
  });
  const people = Array.from(peopleMap.values());

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      <Text style={styles.kicker}>YOUR PEOPLE</Text>
      <Text style={styles.title}>Groups &amp; friends</Text>

      {loading && <Text style={styles.note}>Loading your groups…</Text>}
      {failed && (
        <Text style={styles.note}>Couldn't reach the server to load your groups.</Text>
      )}

      {/* Groups */}
      {!loading && groups.length > 0 && (
        <View style={styles.section}>
          <SectionLabel>Your groups</SectionLabel>
          {groups.map((g) => (
            <Pressable
              key={g.group_id}
              style={styles.groupCard}
              onPress={() => onStartChat(`Plan a dinner with ${g.name}`)}
            >
              <View style={styles.groupTop}>
                <View style={styles.avatarStack}>
                  {g.members.slice(0, 4).map((m, i) => (
                    <Avatar
                      key={m.user_id}
                      name={m.name}
                      size={30}
                      tone={toneFor(m.name)}
                      ring
                      ringColor={COLORS.card}
                      style={{ marginLeft: i > 0 ? -10 : 0 }}
                    />
                  ))}
                </View>
                <ArrowRightIcon color={COLORS.primary} size={18} />
              </View>
              <Text style={styles.groupName}>{g.name}</Text>
              <Text style={styles.groupMeta}>
                {g.members.map((m) => m.name).join(", ")}
              </Text>
              <View style={styles.groupFooter}>
                <Chip variant="solid" size="sm">
                  {g.member_count} members
                </Chip>
                <Text style={styles.planHint}>Tap to plan →</Text>
              </View>
            </Pressable>
          ))}
        </View>
      )}

      {/* People */}
      {!loading && people.length > 0 && (
        <View style={styles.section}>
          <SectionLabel>People</SectionLabel>
          {people.map((p) => (
            <View key={p.name} style={styles.personRow}>
              <Avatar name={p.name} size={44} tone={toneFor(p.name)} />
              <View style={styles.personBody}>
                <Text style={styles.personName}>{p.name}</Text>
                <Text style={styles.personMeta} numberOfLines={1}>
                  {p.groups.join(" · ")}
                </Text>
              </View>
            </View>
          ))}
        </View>
      )}

      {!loading && !failed && groups.length === 0 && (
        <Text style={styles.note}>You're not part of any groups yet.</Text>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 18, paddingBottom: 96 },
  kicker: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 1.4,
  },
  title: {
    fontFamily: FONT.display,
    fontSize: 32,
    color: COLORS.text,
    letterSpacing: -0.4,
    marginTop: 6,
    marginBottom: 4,
  },
  note: {
    fontFamily: FONT.regular,
    fontSize: 14,
    color: COLORS.muted,
    marginTop: 12,
  },

  section: { marginTop: 18 },
  sectionLabel: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.muted,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginBottom: 10,
  },

  // Group card
  groupCard: {
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 22,
    padding: 16,
    marginBottom: 12,
  },
  groupTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  avatarStack: { flexDirection: "row", alignItems: "center" },
  groupName: {
    fontFamily: FONT.display,
    fontSize: 22,
    color: COLORS.text,
    letterSpacing: -0.3,
    marginTop: 12,
  },
  groupMeta: {
    fontFamily: FONT.regular,
    fontSize: 13,
    color: COLORS.muted,
    marginTop: 2,
  },
  groupFooter: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: 12,
  },
  planHint: { fontFamily: FONT.medium, fontSize: 12, color: COLORS.primary },

  // Person row
  personRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 18,
    padding: 12,
    marginBottom: 10,
  },
  personBody: { flex: 1, minWidth: 0 },
  personName: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.text },
  personMeta: {
    fontFamily: FONT.regular,
    fontSize: 12,
    color: COLORS.muted,
    marginTop: 2,
  },
});
