import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable, Linking, StyleSheet } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { getSuggestions, resolveSuggestion } from "../services/chatApi";
import { Suggestion, User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import { PrimaryButton, GhostButton } from "./Buttons";
import { CalendarIcon } from "./Icons";

type CalendarStatus = {
  connected: boolean;
  email?: string | null;
  provider?: string | null;
  configured?: boolean;
};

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

// "Save to profile?" — things you said in chat that SeatAll isn't sure should become permanent.
function SuggestionsBlock({ userId }: { userId: string }) {
  const [items, setItems] = useState<Suggestion[]>([]);
  const load = () => getSuggestions(userId).then(setItems).catch(() => {});
  useEffect(() => { load(); }, [userId]);
  if (items.length === 0) return null;

  const answer = async (id: string, accept: boolean) => {
    await resolveSuggestion(userId, id, accept).catch(() => {});
    load();
  };

  return (
    <View style={sugStyles.card}>
      <Text style={sugStyles.title}>Save to profile?</Text>
      {items.map((s) => (
        <View key={s.id} style={sugStyles.row}>
          <Text style={sugStyles.quote}>“{s.quote}”</Text>
          <Text style={sugStyles.what}>{s.field.replace(/_/g, " ")}: {s.value}</Text>
          <View style={sugStyles.buttons}>
            <Pressable style={sugStyles.save} onPress={() => answer(s.id, true)}><Text style={sugStyles.saveText}>Save</Text></Pressable>
            <Pressable style={sugStyles.skip} onPress={() => answer(s.id, false)}><Text style={sugStyles.skipText}>Not now</Text></Pressable>
          </View>
        </View>
      ))}
    </View>
  );
}

const sugStyles = StyleSheet.create({
  card: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14, marginBottom: 14 },
  title: { fontFamily: FONT.display, fontSize: 18, color: COLORS.text, marginBottom: 6 },
  row: { paddingVertical: 8, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: COLORS.hairSoft },
  quote: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.inkSoft },
  what: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.text, marginTop: 2 },
  buttons: { flexDirection: "row", gap: 8, marginTop: 8 },
  save: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, backgroundColor: COLORS.primary },
  saveText: { fontFamily: FONT.bold, fontSize: 12, color: "#fff" },
  skip: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  skipText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.muted },
});

export default function ProfileScreen({ user, onSwitchAccount, onLogout }: Props) {
  const p = user.preferences;

  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calError, setCalError] = useState<string>("");

  const fetchStatus = () => {
    fetch(`${API_BASE_URL}/users/${user.user_id}/calendar/status`)
      .then((r) => r.json())
      .then(setCal)
      .catch(() => {});
  };

  useEffect(fetchStatus, [user.user_id]);

  const connect = async () => {
    setCalError("");
    try {
      const res = await fetch(
        `${API_BASE_URL}/calendar/google/connect?user_id=${user.user_id}`
      );
      const data = await res.json();
      if (data.auth_url) {
        Linking.openURL(data.auth_url);
      } else {
        setCalError(data.error || "Calendar sync isn't configured on the server.");
      }
    } catch {
      setCalError("Couldn't reach the server.");
    }
  };

  const disconnect = async () => {
    try {
      await fetch(`${API_BASE_URL}/users/${user.user_id}/calendar/disconnect`, {
        method: "POST",
      });
    } catch {}
    fetchStatus();
  };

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

      <SuggestionsBlock userId={user.user_id} />

      {/* Google Calendar */}
      <View style={styles.calCard}>
        <View style={styles.calHead}>
          <CalendarIcon color={COLORS.primary} size={18} />
          <Text style={styles.calTitle}>Google Calendar</Text>
        </View>

        {cal?.connected ? (
          <>
            <Text style={styles.calConnected}>
              Connected{cal.email ? ` · ${cal.email}` : ""}
            </Text>
            <Text style={styles.calSub}>
              SeatAll checks your real free/busy when planning.
            </Text>
            <GhostButton onPress={disconnect} style={styles.calBtn}>
              Disconnect
            </GhostButton>
          </>
        ) : (
          <>
            <Text style={styles.calSub}>
              {cal?.configured === false
                ? "Calendar sync isn't configured on the server yet."
                : "Connect your calendar so SeatAll can find times that actually work — for you or your whole group."}
            </Text>
            <PrimaryButton
              onPress={connect}
              disabled={cal?.configured === false}
              style={styles.calBtn}
            >
              Connect Google Calendar
            </PrimaryButton>
            <Pressable onPress={fetchStatus} hitSlop={8}>
              <Text style={styles.calRefresh}>I've connected — refresh</Text>
            </Pressable>
          </>
        )}

        {!!calError && <Text style={styles.calErr}>{calError}</Text>}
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

  // Google Calendar
  calCard: {
    backgroundColor: COLORS.card,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: COLORS.border,
    padding: 18,
    marginTop: 14,
  },
  calHead: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 8 },
  calTitle: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.text },
  calConnected: {
    fontFamily: FONT.semibold,
    fontSize: 13,
    color: COLORS.good,
    marginBottom: 2,
  },
  calSub: {
    fontFamily: FONT.regular,
    fontSize: 13,
    lineHeight: 19,
    color: COLORS.muted,
    marginBottom: 12,
  },
  calBtn: { marginTop: 2 },
  calRefresh: {
    fontFamily: FONT.medium,
    fontSize: 12.5,
    color: COLORS.primary,
    textAlign: "center",
    marginTop: 10,
  },
  calErr: {
    fontFamily: FONT.regular,
    fontSize: 12.5,
    color: COLORS.primary,
    marginTop: 10,
  },
});
