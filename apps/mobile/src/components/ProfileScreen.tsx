import React from "react";
import { View, Text, ScrollView, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import { PrimaryButton, GhostButton } from "./Buttons";

type Props = {
  user: User;
  onSwitchAccount: () => void;
  onLogout: () => void;
};

function PrefSection({
  label,
  values,
  variant = "solid",
}: {
  label: string;
  values?: (string | number)[];
  variant?: "solid" | "outline";
}) {
  if (!values || values.length === 0) return null;
  return (
    <View style={styles.prefBlock}>
      <Text style={styles.prefLabel}>{label}</Text>
      <View style={styles.prefChips}>
        {values.map((v) => (
          <Chip key={String(v)} variant={variant} size="sm">
            {String(v)}
          </Chip>
        ))}
      </View>
    </View>
  );
}

export default function ProfileScreen({ user, onSwitchAccount, onLogout }: Props) {
  const p = user.preferences;
  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      <View style={styles.head}>
        <Avatar name={user.name} size={72} tone="clay" />
        <Text style={styles.name}>{user.name}</Text>
        <Text style={styles.memberType}>{user.member_type.replace(/_/g, " ")}</Text>
        {!!user.email && <Text style={styles.email}>{user.email}</Text>}
      </View>

      {p && (
        <View style={styles.card}>
          <Text style={styles.cardLabel}>Your preferences</Text>
          <PrefSection label="Cuisines" values={p.cuisines} />
          <PrefSection label="Dietary" values={p.dietary} />
          <PrefSection label="Vibe" values={p.vibe} />
          <PrefSection label="Avoid" values={p.avoid} variant="outline" />
          {p.budget_per_person != null && (
            <PrefSection label="Budget" values={[`$${p.budget_per_person} / person`]} variant="outline" />
          )}
          {p.max_distance_miles != null && (
            <PrefSection label="Max distance" values={[`${p.max_distance_miles} mi`]} variant="outline" />
          )}
        </View>
      )}

      <View style={styles.actions}>
        <PrimaryButton onPress={onSwitchAccount}>Switch account</PrimaryButton>
        <GhostButton onPress={onLogout} style={styles.logout}>
          Log out
        </GhostButton>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 18, paddingBottom: 96 },

  head: { alignItems: "center", marginBottom: 18 },
  name: {
    fontFamily: FONT.display,
    fontSize: 28,
    color: COLORS.text,
    letterSpacing: -0.4,
    marginTop: 12,
  },
  memberType: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginTop: 4,
  },
  email: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted, marginTop: 6 },

  card: {
    backgroundColor: COLORS.card,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: COLORS.border,
    padding: 18,
  },
  cardLabel: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.muted,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginBottom: 6,
  },
  prefBlock: { marginTop: 12 },
  prefLabel: {
    fontFamily: FONT.medium,
    fontSize: 12.5,
    color: COLORS.inkSoft,
    marginBottom: 6,
  },
  prefChips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },

  actions: { marginTop: 22, gap: 10 },
  logout: { borderColor: COLORS.border },
});
