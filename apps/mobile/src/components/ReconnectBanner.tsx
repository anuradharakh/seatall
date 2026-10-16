import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";

// Shown on every screen when the Google Calendar connection stopped working (S16a).
export default function ReconnectBanner({ onReconnect }: { onReconnect: () => void }) {
  return (
    <View style={styles.bar}>
      <Text style={styles.text}>Your Google Calendar connection expired, so SeatAll can't see when you're free.</Text>
      <Pressable onPress={onReconnect} style={styles.btn}>
        <Text style={styles.btnText}>Reconnect</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: COLORS.amberSoft, paddingHorizontal: 18, paddingVertical: 10 },
  text: { flex: 1, fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.inkSoft },
  btn: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, backgroundColor: COLORS.primary },
  btnText: { fontFamily: FONT.bold, fontSize: 12, color: "#fff" },
});
