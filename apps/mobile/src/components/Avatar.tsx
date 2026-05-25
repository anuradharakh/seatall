import React from "react";
import { View, Text, StyleSheet, ViewStyle } from "react-native";
import { COLORS, AvatarTone } from "../constants/colors";
import { FONT } from "../constants/typography";

type Props = {
  name?: string;
  size?: number;
  tone?: AvatarTone;
  /** Draws a 2px separating border (defaults to the paper background color). */
  ring?: boolean;
  /** Override the ring/border color — useful when stacked on a dark surface. */
  ringColor?: string;
  style?: ViewStyle;
};

const TONE_MAP = {
  clay: COLORS.avatarClay,
  peach: COLORS.avatarPeach,
  sand: COLORS.avatarSand,
  olive: COLORS.avatarOlive,
  sky: COLORS.avatarSky,
  rose: COLORS.avatarRose,
};

export default function Avatar({
  name = "",
  size = 32,
  tone = "clay",
  ring = false,
  ringColor,
  style,
}: Props) {
  const initial = name.trim()[0]?.toUpperCase() || "?";
  const t = TONE_MAP[tone];

  return (
    <View
      style={[
        styles.base,
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: t.bg,
          borderWidth: ring ? 2 : 0,
          borderColor: ring ? ringColor ?? COLORS.bg : "transparent",
        },
        style,
      ]}
    >
      <Text
        style={{
          fontFamily: FONT.semibold,
          fontSize: size * 0.42,
          color: t.fg,
          letterSpacing: -0.3,
        }}
      >
        {initial}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  base: {
    alignItems: "center",
    justifyContent: "center",
  },
});
