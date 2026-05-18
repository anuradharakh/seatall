import React from "react";
import { View, Text, Pressable, StyleSheet } from "react-native";
import { COLORS } from "../constants/colors";

type Tab = "home" | "chat";

type Props = {
  activeTab: Tab;
  onChangeTab: (tab: Tab) => void;
};

export default function BottomTabs({ activeTab, onChangeTab }: Props) {
  return (
    <View style={styles.bottomTabs}>
      <Pressable style={styles.tab} onPress={() => onChangeTab("home")}>
        <Text style={[styles.tabIcon, activeTab === "home" && styles.activeTab]}>
          ⌂
        </Text>
        <Text style={[styles.tabText, activeTab === "home" && styles.activeTab]}>
          Home
        </Text>
      </Pressable>

      <Pressable style={styles.tab} onPress={() => onChangeTab("chat")}>
        <Text style={[styles.tabIcon, activeTab === "chat" && styles.activeTab]}>
          💬
        </Text>
        <Text style={[styles.tabText, activeTab === "chat" && styles.activeTab]}>
          Friends Chat
        </Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  bottomTabs: {
    position: "absolute",
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: "#FFF9F2",
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
    flexDirection: "row",
    justifyContent: "space-around",
    paddingVertical: 10,
  },
  tab: {
    alignItems: "center",
  },
  tabIcon: {
    fontSize: 20,
    color: "#B8A99B",
  },
  tabText: {
    fontSize: 12,
    color: "#B8A99B",
    marginTop: 2,
  },
  activeTab: {
    color: COLORS.primary,
    fontWeight: "800",
  },
});