import React from "react";
import { View, Text, Pressable, StyleSheet } from "react-native";
import { COLORS } from "../constants/colors";

type Props = {
  onStartChat: (starterText?: string) => void;
};

export default function HomeScreen({ onStartChat }: Props) {
  const categories = ["Fine Dining", "Casual Eats", "Brunch", "Late Night Bites"];

  return (
    <View style={styles.homePanel}>
      <Text style={styles.kicker}>WELCOME BACK</Text>

      <Text style={styles.homeTitle}>What kind of outing?</Text>

      <Text style={styles.homeText}>
        Choose a category or jump into chat to plan with friends.
      </Text>

      <View style={styles.chips}>
        <View style={styles.activeChip}>
          <Text style={styles.activeChipText}>Dining</Text>
        </View>

        <View style={styles.chip}>
          <Text style={styles.chipText}>Nightlife</Text>
        </View>

        <View style={styles.chip}>
          <Text style={styles.chipText}>Events</Text>
        </View>
      </View>

      <View style={styles.categoryGrid}>
        {categories.map((item) => (
          <Pressable
            key={item}
            style={styles.categoryCard}
            onPress={() => onStartChat(`Find ${item.toLowerCase()} in Chicago`)}
          >
            <Text style={styles.categoryIcon}>🍽️</Text>
            <Text style={styles.categoryText}>{item}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  homePanel: {
    backgroundColor: "#FFF9F2",
    borderRadius: 28,
    padding: 22,
    flex: 1,
    borderWidth: 1,
    borderColor: COLORS.border,
    marginBottom: 72,
  },
  kicker: {
    fontSize: 11,
    fontWeight: "800",
    color: COLORS.primary,
    letterSpacing: 1.2,
    marginBottom: 12,
  },
  homeTitle: {
    fontSize: 34,
    color: COLORS.text,
    fontFamily: "Georgia",
    marginBottom: 10,
  },
  homeText: {
    fontSize: 16,
    lineHeight: 24,
    color: COLORS.muted,
    marginBottom: 18,
  },
  chips: {
    flexDirection: "row",
    gap: 10,
    marginBottom: 22,
  },
  chip: {
    backgroundColor: COLORS.cream,
    paddingHorizontal: 18,
    paddingVertical: 10,
    borderRadius: 22,
  },
  activeChip: {
    backgroundColor: COLORS.primary,
    paddingHorizontal: 18,
    paddingVertical: 10,
    borderRadius: 22,
  },
  chipText: {
    color: COLORS.muted,
    fontWeight: "600",
  },
  activeChipText: {
    color: "#fff",
    fontWeight: "700",
  },
  categoryGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 14,
  },
  categoryCard: {
    width: "47%",
    backgroundColor: "#fff",
    borderRadius: 18,
    padding: 18,
    minHeight: 120,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  categoryIcon: {
    fontSize: 24,
    marginBottom: 16,
  },
  categoryText: {
    fontWeight: "800",
    fontSize: 16,
    color: COLORS.text,
  },
});