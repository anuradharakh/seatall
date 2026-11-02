// The shared UI kit (type, buttons, chips, avatars, cards, header, sheet, toast), on our theme.
import Feather from "@react-native-vector-icons/feather";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Animated, Modal, Pressable, ScrollView, StyleProp, Text, TextProps, TextStyle, View, ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { fonts, makeStyles, radius, spacing, useTheme, ThemeColors } from "../../constants/theme";

export type FeatherName = React.ComponentProps<typeof Feather>["name"];

// ---------------------------------------------------------------- typography
export function Kicker({ children, style, ...p }: TextProps & { style?: StyleProp<TextStyle> }) {
  const s = useStyles();
  return <Text {...p} style={[s.kicker, style]}>{children}</Text>;
}
export function Display({ children, style, italic, ...p }: TextProps & { italic?: boolean; style?: StyleProp<TextStyle> }) {
  const s = useStyles();
  return <Text {...p} style={[s.display, italic && s.displayItalic, style]}>{children}</Text>;
}
export function Title({ children, style, ...p }: TextProps & { style?: StyleProp<TextStyle> }) {
  const s = useStyles();
  return <Text {...p} style={[s.title, style]}>{children}</Text>;
}
export function Body({ children, style, muted, weight, ...p }: TextProps & { muted?: boolean; weight?: "regular" | "medium" | "semibold" | "bold"; style?: StyleProp<TextStyle> }) {
  const s = useStyles();
  return <Text {...p} style={[s.body, muted && s.muted, weight ? { fontFamily: fonts[weight] } : null, style]}>{children}</Text>;
}
export function Caption({ children, style, ...p }: TextProps & { style?: StyleProp<TextStyle> }) {
  const s = useStyles();
  return <Text {...p} style={[s.caption, style]}>{children}</Text>;
}

// ---------------------------------------------------------------- button
type BtnVariant = "primary" | "secondary" | "ghost" | "dark" | "outline" | "danger";
export function Button({ title, onPress, variant = "primary", icon, loading, disabled, small, style, testID }: {
  title: string; onPress?: () => void; variant?: BtnVariant; icon?: FeatherName; loading?: boolean; disabled?: boolean; small?: boolean; style?: StyleProp<ViewStyle>; testID?: string;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const bg: Record<BtnVariant, string> = { primary: colors.brandPrimary, secondary: colors.surfaceTertiary, ghost: "transparent", dark: colors.surfaceInverse, outline: "transparent", danger: colors.surfaceTertiary };
  const fg: Record<BtnVariant, string> = { primary: colors.onBrandPrimary, secondary: colors.clayInk, ghost: colors.brandPrimary, dark: colors.onSurfaceInverse, outline: colors.onSurface, danger: colors.brandSecondary };
  return (
    <Pressable
      testID={testID}
      onPress={onPress}
      disabled={disabled || loading}
      hitSlop={small ? 6 : undefined}
      style={({ pressed }) => [s.btn, small && s.btnSmall, { backgroundColor: pressed && variant === "primary" ? colors.brandSecondary : bg[variant], opacity: disabled ? 0.45 : pressed && variant !== "primary" ? 0.85 : 1 }, variant === "outline" && { borderWidth: 1, borderColor: colors.border }, style]}
    >
      {loading ? <ActivityIndicator color={fg[variant]} /> : (
        <>
          {icon ? <Feather name={icon} size={small ? 14 : 17} color={fg[variant]} /> : null}
          <Text style={[s.btnText, small && s.btnTextSmall, { color: fg[variant] }]}>{title}</Text>
        </>
      )}
    </Pressable>
  );
}

export function IconButton({ icon, onPress, testID, color, bg, size = 40 }: { icon: FeatherName; onPress?: () => void; testID?: string; color?: string; bg?: string; size?: number }) {
  const { colors } = useTheme();
  return (
    <Pressable testID={testID} onPress={onPress} hitSlop={8} style={({ pressed }) => ({ width: size, height: size, borderRadius: size / 2, alignItems: "center", justifyContent: "center", backgroundColor: bg ?? colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, opacity: pressed ? 0.7 : 1 })}>
      <Feather name={icon} size={18} color={color ?? colors.onSurface} />
    </Pressable>
  );
}

// ---------------------------------------------------------------- chip
export function Chip({ label, selected, onPress, icon, testID, tone = "peach" }: { label: string; selected?: boolean; onPress?: () => void; icon?: FeatherName; testID?: string; tone?: "peach" | "sand" | "white" }) {
  const s = useStyles();
  const { colors } = useTheme();
  const base = tone === "sand" ? colors.brandTertiary : tone === "white" ? colors.surfaceSecondary : colors.surfaceTertiary;
  return (
    <Pressable testID={testID} onPress={onPress} disabled={!onPress} style={({ pressed }) => [s.chip, { backgroundColor: selected ? colors.brandPrimary : base, borderColor: selected ? colors.brandPrimary : colors.border, opacity: pressed ? 0.8 : 1 }]}>
      {icon ? <Feather name={icon} size={13} color={selected ? colors.onBrandPrimary : colors.clayInk} /> : null}
      <Text style={[s.chipText, { color: selected ? colors.onBrandPrimary : colors.clayInk }]}>{label}</Text>
    </Pressable>
  );
}

// ---------------------------------------------------------------- avatar
export function toneColors(colors: ThemeColors, tone?: string) {
  const t = (tone && (colors as any)[`avatar_${tone}`] ? tone : "clay") as string;
  return { bg: (colors as any)[`avatar_${t}`] as string, fg: (colors as any)[`avatar_${t}_fg`] as string };
}
// A stable tone per name, so the same person looks the same on every screen.
const TONES = ["clay", "peach", "sand", "olive", "sky", "rose"] as const;
export function toneFor(name?: string | null) {
  let h = 0;
  for (const ch of name || "") h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return TONES[h % TONES.length];
}
export function initials(name?: string) {
  return (name || "?").split(" ").filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
}
export function Avatar({ name, tone, size = 40, ring, ringColor, testID }: { name?: string; tone?: string; size?: number; ring?: boolean; ringColor?: string; testID?: string }) {
  const { colors } = useTheme();
  const c = toneColors(colors, tone);
  return (
    <View testID={testID} style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: c.bg, alignItems: "center", justifyContent: "center", borderWidth: ring ? 2 : 0, borderColor: ringColor ?? colors.surfaceSecondary }}>
      <Text style={{ fontFamily: fonts.semibold, color: c.fg, fontSize: size * 0.38 }}>{initials(name)}</Text>
    </View>
  );
}
export function AgentAvatar({ size = 36 }: { size?: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
      <Text style={{ fontFamily: fonts.displayItalic, color: colors.onBrandPrimary, fontSize: size * 0.6, marginTop: -2 }}>S</Text>
    </View>
  );
}
export function AvatarStack({ people, size = 28, max = 4, ringColor }: { people: { name: string; avatar_tone?: string }[]; size?: number; max?: number; ringColor?: string }) {
  const { colors } = useTheme();
  const shown = people.slice(0, max);
  const extra = people.length - shown.length;
  return (
    <View style={{ flexDirection: "row" }}>
      {shown.map((p, i) => (
        <View key={i} style={{ marginLeft: i === 0 ? 0 : -size * 0.3 }}>
          <Avatar name={p.name} tone={p.avatar_tone} size={size} ring ringColor={ringColor} />
        </View>
      ))}
      {extra > 0 ? (
        <View style={{ marginLeft: -size * 0.3, width: size, height: size, borderRadius: size / 2, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center", borderWidth: 2, borderColor: ringColor ?? colors.surfaceSecondary }}>
          <Text style={{ fontFamily: fonts.semibold, fontSize: size * 0.36, color: colors.onBrandTertiary }}>+{extra}</Text>
        </View>
      ) : null}
    </View>
  );
}

// ---------------------------------------------------------------- card / header
export function Card({ children, style, onPress, testID }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; testID?: string }) {
  const s = useStyles();
  if (onPress) {
    return <Pressable testID={testID} onPress={onPress} style={({ pressed }) => [s.card, style, pressed && { opacity: 0.92 }]}>{children}</Pressable>;
  }
  return <View testID={testID} style={[s.card, style]}>{children}</View>;
}

// onBack: shows a back arrow (the caller decides where back goes).
export function Header({ title, subtitle, onBack, right, testID }: { title?: string; subtitle?: string; onBack?: () => void; right?: React.ReactNode; testID?: string }) {
  const s = useStyles();
  const insets = useSafeAreaInsets();
  return (
    <View testID={testID} style={[s.header, { paddingTop: insets.top + spacing.sm }]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.md }}>
        {onBack ? <IconButton testID="header-back-button" icon="arrow-left" onPress={onBack} /> : null}
        <View style={{ flex: 1 }}>
          {title ? <Text style={s.headerTitle} numberOfLines={1}>{title}</Text> : null}
          {subtitle ? <Caption numberOfLines={1}>{subtitle}</Caption> : null}
        </View>
        {right}
      </View>
    </View>
  );
}

export function SectionLabel({ children, action, onAction, testID }: { children: string; action?: string; onAction?: () => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: spacing.md }}>
      <Kicker>{children}</Kicker>
      {action ? (
        <Pressable testID={testID} onPress={onAction} hitSlop={8}>
          <Text style={{ fontFamily: fonts.medium, fontSize: 12, color: colors.brandPrimary }}>{action}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function EmptyState({ icon, title, body, action, onAction, testID }: { icon: FeatherName; title: string; body?: string; action?: string; onAction?: () => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View testID={testID} style={{ alignItems: "center", paddingVertical: spacing["2xl"], paddingHorizontal: spacing.xl, gap: spacing.sm }}>
      <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", marginBottom: spacing.sm }}>
        <Feather name={icon} size={26} color={colors.brandPrimary} />
      </View>
      <Display style={{ fontSize: 26, textAlign: "center" }}>{title}</Display>
      {body ? <Body muted style={{ textAlign: "center" }}>{body}</Body> : null}
      {action ? <Button title={action} onPress={onAction} style={{ marginTop: spacing.md }} testID={testID ? `${testID}-action` : undefined} /> : null}
    </View>
  );
}

export function Skeleton({ height = 80, style }: { height?: number; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  const anim = useRef(new Animated.Value(0.5)).current;
  useEffect(() => {
    const loop = Animated.loop(Animated.sequence([Animated.timing(anim, { toValue: 1, duration: 700, useNativeDriver: true }), Animated.timing(anim, { toValue: 0.5, duration: 700, useNativeDriver: true })]));
    loop.start();
    return () => loop.stop();
  }, [anim]);
  return <Animated.View style={[{ height, borderRadius: radius.md, backgroundColor: colors.brandTertiary, opacity: anim }, style]} />;
}

export function Badge({ label, tone = "peach", testID }: { label: string; tone?: "peach" | "green" | "amber" | "dark" | "sand"; testID?: string }) {
  const { colors } = useTheme();
  const map = {
    peach: { bg: colors.surfaceTertiary, fg: colors.clayInk },
    green: { bg: colors.successSoft, fg: colors.success },
    amber: { bg: colors.warningSoft, fg: colors.warning },
    dark: { bg: colors.surfaceInverse, fg: colors.onSurfaceInverse },
    sand: { bg: colors.brandTertiary, fg: colors.inkSoft },
  }[tone];
  return (
    <View testID={testID} style={{ backgroundColor: map.bg, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, alignSelf: "flex-start" }}>
      <Text style={{ fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: map.fg }}>{label}</Text>
    </View>
  );
}

// ---------------------------------------------------------------- coming soon (UX v2, decision D3)
// For something the design shows but the app can't do yet: always visible, never pretending to work.
export function ComingSoon({ onDark, inline, testID }: { onDark?: boolean; inline?: boolean; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View testID={testID} style={{ flexDirection: "row", alignItems: "center", gap: 4, alignSelf: inline ? "center" : "flex-start", paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill,
      backgroundColor: onDark ? "rgba(250,240,224,0.12)" : colors.soft, borderWidth: 1, borderColor: onDark ? "rgba(250,240,224,0.2)" : colors.borderCool }}>
      <Feather name="clock" size={11} color={onDark ? "#F1C6A8" : colors.mutedCool} />
      <Text style={{ fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.6, textTransform: "uppercase", color: onDark ? "#F1C6A8" : colors.mutedCool }}>Coming soon</Text>
    </View>
  );
}

// ---------------------------------------------------------------- sheet (modal bottom sheet)
export function Sheet({ visible, onClose, title, children, testID }: { visible: boolean; onClose: () => void; title?: string; children: React.ReactNode; testID?: string }) {
  const s = useStyles();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={s.sheetBackdrop} onPress={onClose} testID={testID ? `${testID}-backdrop` : undefined} />
      <View testID={testID} style={[s.sheet, { paddingBottom: insets.bottom + spacing.lg, maxHeight: "92%" }]}>
        <View style={s.grabber} />
        <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled" bounces={false}>
          {title ? <Display style={{ fontSize: 26, marginBottom: spacing.md }}>{title}</Display> : null}
          {children}
        </ScrollView>
      </View>
    </Modal>
  );
}

// ---------------------------------------------------------------- toast
type Toast = { id: number; text: string; tone: "ok" | "err" };
const ToastCtx = createContext<{ show: (text: string, tone?: "ok" | "err") => void }>({ show: () => {} });
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null);
  const insets = useSafeAreaInsets();
  const { colors } = useTheme();
  const show = useCallback((text: string, tone: "ok" | "err" = "ok") => {
    const id = Date.now();
    setToast({ id, text, tone });
    setTimeout(() => setToast((t) => (t?.id === id ? null : t)), 2800);
  }, []);
  const value = useMemo(() => ({ show }), [show]);
  return (
    <ToastCtx.Provider value={value}>
      {children}
      {toast ? (
        <View pointerEvents="none" style={{ position: "absolute", left: spacing.lg, right: spacing.lg, top: insets.top + spacing.sm, alignItems: "center" }}>
          <View testID="toast" style={{ backgroundColor: toast.tone === "err" ? colors.brandSecondary : colors.surfaceInverse, paddingHorizontal: spacing.lg, paddingVertical: spacing.md, borderRadius: radius.pill, flexDirection: "row", gap: spacing.sm, alignItems: "center" }}>
            <Feather name={toast.tone === "err" ? "alert-circle" : "check-circle"} size={15} color={colors.onSurfaceInverse} />
            <Text style={{ fontFamily: fonts.medium, color: colors.onSurfaceInverse, fontSize: 14 }}>{toast.text}</Text>
          </View>
        </View>
      ) : null}
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

export function fmtWhen(iso?: string | null) {
  if (!iso) return "Time TBD";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) + " · " + d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}
export function timeAgo(iso?: string) {
  if (!iso) return "";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

const useStyles = makeStyles((colors) => ({
  kicker: { fontFamily: fonts.bold, fontSize: 11, lineHeight: 14, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  display: { fontFamily: fonts.display, fontSize: 32, lineHeight: 36, letterSpacing: -0.4, color: colors.onSurface },
  displayItalic: { fontFamily: fonts.displayItalic },
  title: { fontFamily: fonts.semibold, fontSize: 18, lineHeight: 23, letterSpacing: -0.2, color: colors.onSurface },
  body: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, letterSpacing: -0.1, color: colors.onSurface },
  muted: { color: colors.muted },
  caption: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 16, color: colors.muted },
  btn: { minHeight: 50, borderRadius: radius.md, paddingHorizontal: spacing.xl, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  btnSmall: { minHeight: 38, paddingHorizontal: spacing.lg, borderRadius: radius.sm },
  btnText: { fontFamily: fonts.semibold, fontSize: 15, letterSpacing: -0.1 },
  btnTextSmall: { fontSize: 13 },
  chip: { height: 36, paddingHorizontal: spacing.lg, borderRadius: radius.pill, borderWidth: 1, flexDirection: "row", alignItems: "center", gap: 6, flexShrink: 0 },
  chipText: { fontFamily: fonts.medium, fontSize: 13 },
  card: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.hairSoft, padding: spacing.lg },
  header: { paddingHorizontal: spacing.lg, paddingBottom: spacing.md, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.hairSoft },
  headerTitle: { fontFamily: fonts.display, fontSize: 26, lineHeight: 30, color: colors.onSurface },
  sheetBackdrop: { flex: 1, backgroundColor: colors.overlay },
  sheet: { backgroundColor: colors.paperDeep, borderTopLeftRadius: 24, borderTopRightRadius: 24, padding: spacing.xl, paddingTop: spacing.md },
  grabber: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: spacing.lg },
}));
