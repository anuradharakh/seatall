import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";

import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { User } from "../types";
import { Avatar, AvatarStack, Badge, Caption, ComingSoon, Sheet, toneFor } from "./ui";

// The landing screen (the v2 design handoff, screen 1). The warm "photo" is drawn: soft glows over a dark gradient,
// as in the design. Until S12 there is no sign-up: "Continue with Google" is coming soon
// (decision D3), and "Sign in" opens the list of test people. The design's "See which friends are here" (contacts
// sync) was dropped (docs/READINESS_PLAN.md C3): friends are added by @username or email once you're in.

type Props = {
  users: User[];
  onSelectUser: (user: User) => void;
};

const CREAM = "#FAF0E0", PEACH = "#F1C6A8";
// (x %, y %, radius %, colour, opacity) of the glows, from the design
const GLOWS: [number, number, number, string, number][] = [
  [22, 28, 18, "#FFC478", 0.55], [70, 22, 16, "#FFAA5A", 0.45], [48, 46, 14, "#FFDCAA", 0.35],
  [82, 52, 20, "#FF9650", 0.35], [15, 60, 22, "#F08C46", 0.3],
];

function WarmBackground() {
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      <LinearGradient colors={["#4a2e1f", "#2a1b14", "#1C1512"]} locations={[0, 0.45, 1]} style={StyleSheet.absoluteFill} />
      <Svg width="100%" height="100%" style={StyleSheet.absoluteFill} preserveAspectRatio="none" viewBox="0 0 100 100">
        <Defs>
          {GLOWS.map(([, , , c, o], i) => (
            <RadialGradient key={i} id={`glow${i}`} cx="50%" cy="50%" r="50%">
              <Stop offset="0" stopColor={c} stopOpacity={o} />
              <Stop offset="1" stopColor={c} stopOpacity={0} />
            </RadialGradient>
          ))}
        </Defs>
        {GLOWS.map(([x, y, r], i) => <Rect key={i} x={x - r} y={y - r} width={r * 2} height={r * 2} fill={`url(#glow${i})`} />)}
      </Svg>
      <LinearGradient colors={["rgba(28,21,18,0)", "rgba(28,21,18,0.85)", "#1C1512"]} locations={[0.35, 0.62, 0.78]} style={StyleSheet.absoluteFill} />
    </View>
  );
}

export default function UserSelectScreen({ users, onSelectUser }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [picking, setPicking] = useState(false);
  // "N seated this month" (readiness plan C1): people at booked tables this month, one total, no names
  const [seated, setSeated] = useState<number | null>(null);
  useEffect(() => {
    fetch(`${API_BASE_URL}/api/stats/seated`).then((r) => r.json()).then((d) => setSeated(d.people)).catch(() => setSeated(null));
  }, []);
  const faces = users.slice(0, 4).map((u) => ({ name: u.name, avatar_tone: toneFor(u.name) }));

  return (
    <View style={s.root} testID="landing-screen">
      <WarmBackground />
      <View style={s.brand}>
        <View style={s.mark}><Text style={s.markText}>S</Text></View>
        <Text style={s.wordmark}>Seat<Text style={{ color: PEACH }}>all</Text></Text>
      </View>

      <View style={s.body}>
        <View style={{ gap: spacing.md }}>
          <Text style={s.title}>A platform where you can do it all and <Text style={s.titleEm}>SeatAll.</Text></Text>
          <Text style={s.lead}>Dinners, bowling, a night in: say it in your group chat and SeatAll sorts the rest.</Text>
        </View>

        <View style={s.row}>
          <AvatarStack people={faces} size={30} ringColor="#1C1512" />
          <Text style={s.count} testID="landing-seated">
            {seated == null ? "Seated this month" : seated === 0 ? "Be the first seated this month" : `${seated.toLocaleString()} seated this month`}
          </Text>
        </View>

        <View style={{ gap: spacing.smd }}>
          <View style={[s.primary, s.primaryOff]} accessibilityState={{ disabled: true }} accessibilityLabel="Continue with Google, coming soon">
            <Text style={[s.primaryText, s.textOff]}>Continue with Google</Text>
            <ComingSoon onDark inline />
          </View>
          <Pressable onPress={() => setPicking(true)} hitSlop={8} style={{ alignSelf: "center", paddingVertical: 6 }} testID="landing-sign-in">
            <Text style={s.signIn}>Already have an account? <Text style={{ color: PEACH, fontFamily: fonts.bold }}>Sign in</Text></Text>
          </Pressable>
        </View>
      </View>

      <Sheet visible={picking} onClose={() => setPicking(false)} title="Sign in" testID="landing-people">
        <Caption style={{ marginBottom: spacing.md }}>Until real sign-in arrives, pick a test person.</Caption>
        <ScrollView style={{ maxHeight: 440 }} contentContainerStyle={{ gap: spacing.sm }}>
          {users.map((u) => {
            const full = [u.name, u.last_name].filter(Boolean).join(" ");
            const guest = u.account_label === "Guest";
            return (
              <Pressable key={u.user_id} onPress={() => { setPicking(false); onSelectUser(u); }} testID={`landing-user-${u.user_id}`}
                style={({ pressed }) => [s.person, pressed && { opacity: 0.85 }]} accessibilityRole="button" accessibilityLabel={`Continue as ${full}`}>
                <Avatar name={full} tone={toneFor(u.name)} size={44} />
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
        </ScrollView>
      </Sheet>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: "#1C1512", overflow: "hidden" },
  brand: { position: "absolute", top: 48, left: spacing.xl, flexDirection: "row", alignItems: "center", gap: 7 },
  mark: { width: 26, height: 26, borderRadius: 8, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  markText: { fontFamily: fonts.displayItalic, fontSize: 17, color: "#FFFFFF" },
  wordmark: { fontFamily: fonts.displayItalic, fontSize: 24, color: CREAM },
  body: { flex: 1, justifyContent: "flex-end", paddingHorizontal: spacing.xl, paddingBottom: 28, gap: 22, maxWidth: 520, width: "100%", alignSelf: "center" },
  title: { fontFamily: fonts.display, fontSize: 42, lineHeight: 43, letterSpacing: -0.6, color: CREAM },
  titleEm: { fontFamily: fonts.displayItalic, color: PEACH },
  lead: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, color: "rgba(250,240,224,0.75)", maxWidth: 300 },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.smd, flexWrap: "wrap" },
  count: { fontFamily: fonts.regular, fontSize: 13, color: CREAM },
  primary: { height: 52, borderRadius: radius.mdl - 2, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  primaryText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  outline: { height: 48, borderRadius: radius.mdl - 2, borderWidth: 1, borderColor: "rgba(250,240,224,0.22)", flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  outlineText: { fontFamily: fonts.medium, fontSize: 14, color: CREAM },
  // disabled at 45%, on the colour only, so the "Coming soon" tag stays readable
  primaryOff: { backgroundColor: "rgba(179,52,5,0.45)" },
  outlineOff: { borderColor: "rgba(250,240,224,0.12)" },
  textOff: { opacity: 0.55 },
  signIn: { fontFamily: fonts.regular, fontSize: 12, color: "rgba(250,240,224,0.7)" },
  person: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md, borderRadius: radius.mdl, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  name: { fontFamily: fonts.semibold, fontSize: 16, color: colors.onSurface, flexShrink: 1 },
}));
