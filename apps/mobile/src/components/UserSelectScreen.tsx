import React from "react";
import {
  SafeAreaView,
  View,
  Text,
  ScrollView,
  Pressable,
  StyleSheet,
} from "react-native";

import { COLORS } from "../constants/colors";
import { User } from "../types";

type Props = {
  users: User[];
  onSelectUser: (user: User) => void;
};

export default function UserSelectScreen({
  users,
  onSelectUser,
}: Props) {
  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.hero}>
        <Text style={styles.logo}>SeatAll</Text>

        <Text style={styles.heroTitle}>
          A platform where you can{"\n"}
          <Text style={styles.italic}>do it all</Text> and{"\n"}
          <Text style={styles.boldTitle}>SeatAll.</Text>
        </Text>

        <Text style={styles.heroText}>
          Choose a mock member profile to start planning with saved preferences.
        </Text>
      </View>

      <Text style={styles.sectionTitle}>Continue as</Text>

      <ScrollView showsVerticalScrollIndicator={false}>
        {users.map((user) => (
          <Pressable
            key={user.user_id}
            style={styles.userCard}
            onPress={() => onSelectUser(user)}
          >
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>
                {user.name.charAt(0)}
              </Text>
            </View>

            <View style={{ flex: 1 }}>
              <Text style={styles.userName}>{[user.name, user.last_name].filter(Boolean).join(" ")}</Text>

              <Text style={styles.userType}>
                {user.account_label || "SeatAll member"}
              </Text>

              <Text style={styles.userMeta}>
                {user.preferences?.cuisines?.join(", ") ||
                  "Guest user"}
              </Text>
            </View>

            <Text style={styles.arrow}>→</Text>
          </Pressable>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.bg,
    padding: 24,
  },

  hero: {
    marginTop: 24,
    marginBottom: 26,
  },

  logo: {
    fontSize: 28,
    color: COLORS.primary,
    fontStyle: "italic",
    textAlign: "center",
    marginBottom: 24,
  },

  heroTitle: {
    fontSize: 42,
    lineHeight: 52,
    color: COLORS.text,
    textAlign: "center",
    fontFamily: "Georgia",
  },

  italic: {
    color: COLORS.primary,
    fontStyle: "italic",
  },

  boldTitle: {
    fontWeight: "900",
  },

  heroText: {
    marginTop: 24,
    fontSize: 17,
    lineHeight: 26,
    color: COLORS.muted,
    textAlign: "center",
  },

  sectionTitle: {
    fontSize: 15,
    color: COLORS.muted,
    marginBottom: 12,
    fontWeight: "700",
    textTransform: "uppercase",
    letterSpacing: 1,
  },

  userCard: {
    backgroundColor: COLORS.card,
    borderRadius: 22,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: COLORS.border,
    flexDirection: "row",
    alignItems: "center",
    shadowColor: "#000",
    shadowOpacity: 0.06,
    shadowRadius: 10,
  },

  avatar: {
    width: 46,
    height: 46,
    borderRadius: 23,
    backgroundColor: COLORS.primary,
    justifyContent: "center",
    alignItems: "center",
    marginRight: 14,
  },

  avatarText: {
    color: "#fff",
    fontWeight: "800",
    fontSize: 18,
  },

  userName: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.text,
  },

  userType: {
    color: COLORS.primary,
    fontSize: 12,
    textTransform: "uppercase",
    marginTop: 2,
  },

  userMeta: {
    color: COLORS.muted,
    marginTop: 4,
  },

  arrow: {
    fontSize: 24,
    color: COLORS.primary,
  },
});