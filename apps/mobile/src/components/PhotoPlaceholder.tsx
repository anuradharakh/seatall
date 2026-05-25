// Striped stand-in for venue photos, mirroring the design's repeating diagonal
// gradient. Swap for a real <Image> once venue photos are wired up.

import React, { ReactNode } from "react";
import { View, Text, StyleSheet, ViewStyle } from "react-native";
import Svg, { Defs, Pattern, Rect, G } from "react-native-svg";

type Tone = "warm" | "dim" | "sage" | "rose" | "night" | "clay";

type Props = {
  label?: string;
  tone?: Tone;
  radius?: number;
  style?: ViewStyle;
  children?: ReactNode;
};

const PALETTES: Record<Tone, [string, string]> = {
  warm: ["#E8D5B7", "#D6BC95"],
  dim: ["#3D2A1F", "#2A1A12"],
  sage: ["#C8D2B8", "#A6B594"],
  rose: ["#E8C8B6", "#D2A892"],
  night: ["#221710", "#13090B"],
  clay: ["#D6987B", "#B97558"],
};

export default function PhotoPlaceholder({
  label = "photo",
  tone = "warm",
  radius = 14,
  style,
  children,
}: Props) {
  const [a, b] = PALETTES[tone];
  const isDark = tone === "dim" || tone === "night";
  const patternId = `stripes-${tone}`;

  return (
    <View style={[styles.wrap, { borderRadius: radius }, style]}>
      <Svg width="100%" height="100%" style={StyleSheet.absoluteFill}>
        <Defs>
          <Pattern
            id={patternId}
            patternUnits="userSpaceOnUse"
            width={28}
            height={28}
            patternTransform="rotate(45)"
          >
            <Rect width={28} height={28} fill={a} />
            <Rect width={14} height={28} fill={b} />
          </Pattern>
        </Defs>
        <G>
          <Rect width="100%" height="100%" fill={`url(#${patternId})`} />
        </G>
      </Svg>

      <View style={styles.center} pointerEvents="box-none">
        <Text
          style={[
            styles.label,
            { color: isDark ? "rgba(255,255,255,0.55)" : "rgba(0,0,0,0.35)" },
          ]}
        >
          {label}
        </Text>
      </View>

      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    overflow: "hidden",
    position: "relative",
  },
  center: {
    ...StyleSheet.absoluteFillObject,
    alignItems: "center",
    justifyContent: "center",
  },
  label: {
    fontFamily: "Courier",
    fontSize: 10.5,
    letterSpacing: 0.5,
  },
});
