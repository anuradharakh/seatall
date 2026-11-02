import React from "react";
import { View, Text, StyleSheet } from "react-native";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";

type Props = {
  size?: number;
};

// The v2 header mark: a rust tile with an italic serif "S", then "Seatall" (Instrument Serif italic, rust "all").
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
        <Text style={[styles.mark, { fontSize: 15 * size, lineHeight: 18 * size }]}>S</Text>
      </View>
      <Text style={[styles.word, { fontSize: 21 * size }]}>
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
  mark: { fontFamily: FONT.displayItalic, color: "#FFFFFF" },
  word: {
    fontFamily: FONT.displayItalic,
    color: COLORS.text,
    letterSpacing: -0.3,
  },
});
