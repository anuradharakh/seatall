import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { User } from "../types";
import { Avatar, Badge, Body, Caption, Display, Kicker, toneFor } from "./ui";

// The landing screen (the prototype's look): pick who you are. It stands in for sign-in until S12, so there is
// no "create your account" and no member count: just the people in this demo, the demo people first.

type Props = {
  users: User[];
  onSelectUser: (user: User) => void;
};

export default function UserSelectScreen({ users, onSelectUser }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <ScrollView style={s.root} contentContainerStyle={{ paddingBottom: spacing["3xl"] }} testID="landing-screen">
      <LinearGradient colors={[colors.brandPrimary, colors.brandSecondary]} style={s.hero}>
        <Text style={s.wordmark}>SeatAll</Text>
      </LinearGradient>
      <View style={s.body}>
        <Kicker style={{ color: colors.brandPrimary }}>Welcome to intentional socializing</Kicker>
        <Display style={s.title}>
          A platform where you can do it all and <Display italic style={[s.title, { color: colors.brandPrimary }]}>SeatAll.</Display>
        </Display>
        <Body muted style={{ fontSize: 16 }}>Plan outings in Chicago with your friends: SeatAll finds the place, the group votes, the organizer books.</Body>

        <View style={{ gap: spacing.sm, marginTop: spacing.lg }}>
          <Kicker>Continue as</Kicker>
          <Caption>Sign-in comes later; for now, pick a test person.</Caption>
          {users.map((u) => {
            const full = [u.name, u.last_name].filter(Boolean).join(" ");
            const guest = u.account_label === "Guest";
            return (
              <Pressable key={u.user_id} onPress={() => onSelectUser(u)} testID={`landing-user-${u.user_id}`}
                style={({ pressed }) => [s.row, pressed && { opacity: 0.85 }]} accessibilityRole="button" accessibilityLabel={`Continue as ${full}`}>
                <Avatar name={full} tone={toneFor(u.name)} size={46} />
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
                    <Text style={s.name} numberOfLines={1}>{full}</Text>
                    <Badge label={u.account_label || "SeatAll member"} tone={guest ? "sand" : "peach"} />
                  </View>
                  <Caption numberOfLines={1}>{u.preferences?.cuisines?.join(", ") || (guest ? "Hasn't set anything up yet" : " ")}</Caption>
                </View>
                <Feather name="arrow-right" size={18} color={colors.brandPrimary} />
              </Pressable>
            );
          })}
        </View>
      </View>
    </ScrollView>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  hero: { height: 180, justifyContent: "flex-end", padding: spacing.xl },
  wordmark: { fontFamily: fonts.displayItalic, fontSize: 34, color: colors.onBrandPrimary },
  body: { padding: spacing.xl, gap: spacing.md, maxWidth: 640, width: "100%", alignSelf: "center" },
  title: { fontSize: 44, lineHeight: 48 },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  name: { fontFamily: fonts.semibold, fontSize: 16, color: colors.onSurface, flexShrink: 1 },
}));
