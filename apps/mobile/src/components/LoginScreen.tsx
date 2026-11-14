import Feather from "@react-native-vector-icons/feather";
import { LinearGradient } from "expo-linear-gradient";
import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";

import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { AvatarStack, toneFor } from "./ui";

// The landing screen (the v2 design handoff, screen 1) with sign-in: email and password, nothing else (S12; no Google sign-in and no sign-up,
// the team is let in with an email and one shared password). The warm "photo" is drawn: soft glows over a dark gradient, as in the design.
// The design's "See which friends are here" (contacts sync) was dropped (docs/READINESS_PLAN.md C3).

type Props = {
  /** Resolves to the server's message when the sign-in failed, or null when it worked. */
  onSignIn: (email: string, password: string) => Promise<string | null>;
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

export default function LoginScreen({ onSignIn }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const passwordRef = useRef<React.ComponentRef<typeof TextInput>>(null);
  // "N seated this month" (readiness plan C1): people at booked tables this month, one total, no names
  const [seated, setSeated] = useState<number | null>(null);
  useEffect(() => {
    fetch(`${API_BASE_URL}/api/stats/seated`).then((r) => r.json()).then((d) => setSeated(d.people)).catch(() => setSeated(null));
  }, []);
  // Before anyone signs in the app knows nobody, so these faces are only decoration.
  const faces = ["Ana", "Ben", "Cleo", "Dev"].map((name) => ({ name, avatar_tone: toneFor(name) }));

  const ready = email.trim().length > 0 && password.length > 0 && !busy;
  const submit = async () => {
    if (!ready) return;
    setBusy(true);
    setError(null);
    const message = await onSignIn(email.trim(), password);
    if (message) { setError(message); setPassword(""); passwordRef.current?.focus(); }
    setBusy(false);
  };

  return (
    <KeyboardAvoidingView style={s.root} behavior={Platform.OS === "ios" ? "padding" : undefined} testID="landing-screen">
      <WarmBackground />
      <View style={s.brand}>
        <View style={s.mark}><Text style={s.markText}>S</Text></View>
        <Text style={s.wordmark}>Seat<Text style={{ color: PEACH }}>all</Text></Text>
      </View>

      <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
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
            <TextInput
              value={email} onChangeText={(t) => { setEmail(t); setError(null); }}
              placeholder="Email" placeholderTextColor="rgba(250,240,224,0.45)"
              autoCapitalize="none" autoCorrect={false} autoComplete="email" keyboardType="email-address" textContentType="emailAddress"
              returnKeyType="next" onSubmitEditing={() => passwordRef.current?.focus()} blurOnSubmit={false}
              style={s.input} accessibilityLabel="Email" testID="login-email" editable={!busy}
            />
            <View>
              <TextInput
                ref={passwordRef} value={password} onChangeText={(t) => { setPassword(t); setError(null); }}
                placeholder="Password" placeholderTextColor="rgba(250,240,224,0.45)"
                secureTextEntry={!showPassword} autoCapitalize="none" autoCorrect={false} autoComplete="current-password" textContentType="password"
                returnKeyType="go" onSubmitEditing={submit}
                style={[s.input, { paddingRight: 52 }]} accessibilityLabel="Password" testID="login-password" editable={!busy}
              />
              <Pressable onPress={() => setShowPassword((v) => !v)} hitSlop={10} style={s.eye} testID="login-show-password"
                accessibilityRole="button" accessibilityLabel={showPassword ? "Hide password" : "Show password"}>
                <Feather name={showPassword ? "eye-off" : "eye"} size={18} color="rgba(250,240,224,0.65)" />
              </Pressable>
            </View>

            {error ? <Text style={s.error} accessibilityRole="alert" testID="login-error">{error}</Text> : null}

            <Pressable onPress={submit} disabled={!ready} style={({ pressed }) => [s.primary, !ready && s.primaryOff, pressed && ready && { opacity: 0.9 }]}
              accessibilityRole="button" accessibilityState={{ disabled: !ready }} accessibilityLabel="Sign in" testID="login-submit">
              {busy ? <ActivityIndicator color="#FFFFFF" /> : <Text style={s.primaryText}>Sign in</Text>}
            </Pressable>
            <Text style={s.note}>SeatAll is invite-only for now. Use the email and password the team gave you.</Text>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: "#1C1512", overflow: "hidden" },
  brand: { position: "absolute", top: 48, left: spacing.xl, flexDirection: "row", alignItems: "center", gap: 7, zIndex: 2 },
  mark: { width: 26, height: 26, borderRadius: 8, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  markText: { fontFamily: fonts.displayItalic, fontSize: 17, color: "#FFFFFF" },
  wordmark: { fontFamily: fonts.displayItalic, fontSize: 24, color: CREAM },
  scroll: { flexGrow: 1, justifyContent: "flex-end" },
  body: { justifyContent: "flex-end", paddingTop: 120, paddingHorizontal: spacing.xl, paddingBottom: 28, gap: 22, maxWidth: 520, width: "100%", alignSelf: "center" },
  title: { fontFamily: fonts.display, fontSize: 42, lineHeight: 43, letterSpacing: -0.6, color: CREAM },
  titleEm: { fontFamily: fonts.displayItalic, color: PEACH },
  lead: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, color: "rgba(250,240,224,0.75)", maxWidth: 300 },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.smd, flexWrap: "wrap" },
  count: { fontFamily: fonts.regular, fontSize: 13, color: CREAM },
  input: {
    height: 52, borderRadius: radius.mdl - 2, paddingHorizontal: spacing.lg, fontFamily: fonts.regular, fontSize: 15, color: CREAM,
    backgroundColor: "rgba(250,240,224,0.08)", borderWidth: 1, borderColor: "rgba(250,240,224,0.22)",
    ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
  },
  eye: { position: "absolute", right: 0, top: 0, bottom: 0, width: 52, alignItems: "center", justifyContent: "center" },
  error: { fontFamily: fonts.medium, fontSize: 13, lineHeight: 18, color: "#FFB59A" },
  primary: { height: 52, borderRadius: radius.mdl - 2, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  primaryText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  // disabled at 45%, on the colour only, as the design does
  primaryOff: { backgroundColor: "rgba(179,52,5,0.45)" },
  note: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: "rgba(250,240,224,0.6)", textAlign: "center" },
}));
