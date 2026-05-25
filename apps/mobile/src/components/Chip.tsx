import React, { ReactNode } from "react";
import { View, Text, StyleSheet, ViewStyle } from "react-native";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";

type Variant = "outline" | "solid" | "clay" | "ghost" | "good" | "amber" | "ink";
type Size = "sm" | "md";

type Props = {
  children: ReactNode;
  variant?: Variant;
  size?: Size;
  icon?: ReactNode;
  style?: ViewStyle;
};

const VARIANTS: Record<Variant, { bg: string; fg: string; border: string }> = {
  outline: { bg: "transparent", fg: COLORS.inkSoft, border: COLORS.border },
  solid: { bg: COLORS.peach, fg: COLORS.clayInk, border: "transparent" },
  clay: { bg: COLORS.primary, fg: "#fff", border: "transparent" },
  ghost: { bg: COLORS.card, fg: COLORS.inkSoft, border: COLORS.hairSoft },
  good: { bg: COLORS.goodSoft, fg: COLORS.good, border: "transparent" },
  amber: { bg: COLORS.amberSoft, fg: COLORS.amber, border: "transparent" },
  ink: { bg: COLORS.text, fg: "#FAF0E0", border: "transparent" },
};

export default function Chip({
  children,
  variant = "outline",
  size = "md",
  icon,
  style,
}: Props) {
  const v = VARIANTS[variant];
  const sz =
    size === "sm"
      ? { px: 9, py: 4, fs: 11.5, gap: 4 }
      : { px: 11, py: 6, fs: 12.5, gap: 5 };

  return (
    <View
      style={[
        styles.chip,
        {
          backgroundColor: v.bg,
          borderColor: v.border,
          paddingHorizontal: sz.px,
          paddingVertical: sz.py,
          gap: sz.gap,
        },
        style,
      ]}
    >
      {icon}
      <Text
        style={{
          fontFamily: FONT.medium,
          fontSize: sz.fs,
          color: v.fg,
          lineHeight: sz.fs + 2,
          letterSpacing: -0.1,
        }}
      >
        {children}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    flexDirection: "row",
    alignItems: "center",
    borderRadius: 999,
    borderWidth: 1,
    alignSelf: "flex-start",
  },
});
