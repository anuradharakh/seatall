import React from "react";
import {
  View,
  Text,
  Pressable,
  StyleSheet,
} from "react-native";

import { COLORS } from "../constants/colors";
import { User } from "../types";

type Props = {
  user: User;
  visible: boolean;
  onLogout: () => void;
  onSwitchAccount: () => void;
};

export default function ProfileMenu({
  user,
  visible,
  onLogout,
  onSwitchAccount,
}: Props) {
  if (!visible) return null;

  return (
    <View style={styles.menu}>
      <View style={styles.avatarLarge}>
        <Text style={styles.avatarText}>
          {user.name.charAt(0)}
        </Text>
      </View>

      <Text style={styles.name}>{user.name}</Text>

      <Text style={styles.memberType}>
        {user.member_type}
      </Text>

      <View style={styles.divider} />

      <Pressable
        style={styles.menuButton}
        onPress={onSwitchAccount}
      >
        <Text style={styles.menuButtonText}>
          Switch Account
        </Text>
      </Pressable>

      <Pressable
        style={[styles.menuButton, styles.logoutButton]}
        onPress={onLogout}
      >
        <Text style={styles.logoutText}>Logout</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  menu: {
    position: "absolute",
    top: 70,
    right: 0,
    width: 220,
    backgroundColor: "#fff",
    borderRadius: 22,
    padding: 18,
    borderWidth: 1,
    borderColor: COLORS.border,
    shadowColor: "#000",
    shadowOpacity: 0.12,
    shadowRadius: 14,
    zIndex: 100,
  },

  avatarLarge: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    alignSelf: "center",
    marginBottom: 12,
  },

  avatarText: {
    color: "#fff",
    fontWeight: "800",
    fontSize: 22,
  },

  name: {
    textAlign: "center",
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.text,
  },

  memberType: {
    textAlign: "center",
    marginTop: 4,
    color: COLORS.primary,
    textTransform: "uppercase",
    fontSize: 12,
    fontWeight: "700",
  },

  divider: {
    height: 1,
    backgroundColor: COLORS.border,
    marginVertical: 16,
  },

  menuButton: {
    paddingVertical: 12,
    borderRadius: 12,
    paddingHorizontal: 12,
  },

  menuButtonText: {
    color: COLORS.text,
    fontWeight: "700",
  },

  logoutButton: {
    backgroundColor: "#FFF4F4",
    marginTop: 6,
  },

  logoutText: {
    color: "#C0392B",
    fontWeight: "800",
  },
});