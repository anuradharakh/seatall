import React from "react";
import { View, Text, StyleSheet } from "react-native";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { SeatallGlyph } from "./Icons";

type Props = {
  size?: number;
};

// Clay tile glyph + "Seatall" wordmark (Instrument Serif italic, clay "all").
export default function Wordmark({ size = 1 }: Props) {
  return (
    <View style={styles.row}>
      <View
        style={[
          styles.tile,
          {
            width: 22 * size,
            height: 22 * size,
            borderRadius: 7 * size,
          },
        ]}
      >
        <SeatallGlyph size={13 * size} />
      </View>
      <Text style={[styles.word, { fontSize: 20 * size }]}>
        Seat<Text style={{ color: COLORS.primary }}>all</Text>
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  tile: {
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  word: {
    fontFamily: FONT.displayItalic,
    color: COLORS.text,
    letterSpacing: -0.3,
  },
});
