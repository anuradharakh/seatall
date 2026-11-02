import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";

import { fonts, makeStyles, radius, spacing } from "../constants/theme";
import { ComingSoon } from "./ui";

// Find friends (the v2 design handoff, screen 2), optional, before sign-in. Contacts sync isn't built (S16c), so only
// the first state is shown, with "Find my friends" coming soon (decision D3): no fake "Looking through 212 contacts"
// and no made-up "4 friends are already here". Back and Not now always return to the landing screen.

const CREAM = "#FAF0E0", PEACH = "#F1C6A8", NIGHT = "#1C1512";
const FACES = [["#E5D3B5", "#5A4220"], ["#F6CBB1", "#5A1A04"], ["#C9D9E5", "#22394A"], ["#D6DCC2", "#3F4A2A"]];

export default function FindFriendsScreen({ onBack }: { onBack: () => void }) {
  const s = useStyles();
  return (
    <View style={s.root} testID="find-friends-screen">
      <View style={StyleSheet.absoluteFill} pointerEvents="none">
        <LinearGradient colors={["#3a2419", NIGHT]} locations={[0, 0.6]} style={StyleSheet.absoluteFill} />
        <Svg width="100%" height="100%" style={StyleSheet.absoluteFill} preserveAspectRatio="none" viewBox="0 0 100 100">
          <Defs>
            <RadialGradient id="glow" cx="50%" cy="50%" r="50%">
              <Stop offset="0" stopColor="#FFAA5A" stopOpacity={0.35} />
              <Stop offset="1" stopColor="#FFAA5A" stopOpacity={0} />
            </RadialGradient>
          </Defs>
          <Rect x={51} y={-6} width={48} height={48} fill="url(#glow)" />
        </Svg>
      </View>

      <View style={s.top}>
        <Pressable onPress={onBack} style={s.back} accessibilityLabel="Back" testID="find-friends-back">
          <Feather name="arrow-left" size={18} color={CREAM} />
        </Pressable>
        <Pressable onPress={onBack} hitSlop={8} style={{ height: 44, justifyContent: "center", paddingHorizontal: 6 }} testID="find-friends-not-now">
          <Text style={s.notNow}>Not now</Text>
        </Pressable>
      </View>

      <View style={s.body}>
        <View style={{ flexDirection: "row", paddingLeft: 12 }}>
          {FACES.map(([bg, fg], i) => (
            <View key={i} style={[s.face, { backgroundColor: bg }]}><Text style={[s.faceText, { color: fg }]}>?</Text></View>
          ))}
        </View>
        <Text style={s.title}>Some of your friends are probably <Text style={{ color: PEACH }}>already here.</Text></Text>
        <Text style={s.lead}>Let SeatAll look at your contacts once to find them. Nothing is sent to anyone.</Text>
      </View>

      <View style={s.footer}>
        <View style={[s.primary, s.primaryOff]} accessibilityState={{ disabled: true }} accessibilityLabel="Find my friends, coming soon">
          <Text style={[s.primaryText, { opacity: 0.55 }]}>Find my friends</Text>
          <ComingSoon onDark inline />
        </View>
        <Text style={s.note}>Contacts stay on your phone. We never invite anyone for you.</Text>
        <Text style={s.note}>For now, add friends by @handle once you're in.</Text>
      </View>
    </View>
  );
}

const useStyles = makeStyles(() => ({
  root: { flex: 1, backgroundColor: NIGHT, overflow: "hidden" },
  top: { paddingTop: 48, paddingHorizontal: spacing.xlg, flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  back: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, borderColor: "rgba(250,240,224,0.22)", alignItems: "center", justifyContent: "center" },
  notNow: { fontFamily: fonts.semibold, fontSize: 14, color: "rgba(250,240,224,0.7)" },
  body: { flex: 1, justifyContent: "center", paddingHorizontal: spacing.xl, gap: 22, maxWidth: 520, width: "100%", alignSelf: "center" },
  face: { width: 56, height: 56, borderRadius: 28, alignItems: "center", justifyContent: "center", borderWidth: 3, borderColor: NIGHT, marginLeft: -12 },
  faceText: { fontFamily: fonts.semibold, fontSize: 16 },
  title: { fontFamily: fonts.display, fontSize: 40, lineHeight: 41, letterSpacing: -0.6, color: CREAM },
  lead: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, color: "rgba(250,240,224,0.75)" },
  footer: { paddingHorizontal: spacing.xl, paddingBottom: 28, gap: spacing.smd, maxWidth: 520, width: "100%", alignSelf: "center" },
  primary: { height: 52, borderRadius: radius.mdl - 2, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  primaryOff: { backgroundColor: "rgba(179,52,5,0.45)" },
  primaryText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  note: { fontFamily: fonts.regular, fontSize: 12, color: "rgba(250,240,224,0.5)", textAlign: "center" },
}));
