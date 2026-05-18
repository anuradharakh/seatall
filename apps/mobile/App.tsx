import React, { useEffect, useState } from "react";
import { SafeAreaView, StyleSheet, View, Text, Pressable } from "react-native";

import UserSelectScreen from "./src/components/UserSelectScreen";
import ChatScreen from "./src/components/ChatScreen";
import HomeScreen from "./src/components/HomeScreen";
import BottomTabs from "./src/components/BottomTabs";

import { API_BASE_URL } from "./src/constants/api";
import { COLORS } from "./src/constants/colors";
import { User } from "./src/types";
import ProfileMenu from "./src/components/ProfileMenu";

type Tab = "home" | "chat";

export default function App() {
  const [users, setUsers] = useState<User[]>([]);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("home");
  const [starterText, setStarterText] = useState<string>("");
  const [showProfileMenu, setShowProfileMenu] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE_URL}/users`)
      .then((res) => res.json())
      .then(setUsers)
      .catch(() => console.log("Could not load users"));
  }, []);

  if (!selectedUser) {
    return (
      <UserSelectScreen
        users={users}
        onSelectUser={(user) => {
          setSelectedUser(user);
          setActiveTab("home");
        }}
      />
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.appHeader}>
        <Text style={styles.menuIcon}>☰</Text>

        <Text style={styles.brand}>SeatAll</Text>

        <Pressable
          onPress={() => setShowProfileMenu((prev) => !prev)}
          style={styles.profileDot}
        >
          <Text style={styles.profileText}>
            {selectedUser.name.charAt(0)}
          </Text>
        </Pressable>
      </View>

      {selectedUser && (
        <ProfileMenu
          user={selectedUser}
          visible={showProfileMenu}
          onSwitchAccount={() => {
            setShowProfileMenu(false);
            setSelectedUser(null);
          }}
          onLogout={() => {
            setShowProfileMenu(false);
            setSelectedUser(null);
          }}
        />
      )}

      {activeTab === "home" ? (
        <HomeScreen
          onStartChat={(text) => {
            setStarterText(text || "");
            setActiveTab("chat");
          }}
        />
      ) : (
        <ChatScreen
          selectedUser={selectedUser}
          starterText={starterText}
          onStarterTextConsumed={() => setStarterText("")}
        />
      )}

      <BottomTabs activeTab={activeTab} onChangeTab={setActiveTab} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.bg,
    padding: 24,
  },
  appHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 18,
  },
  menuIcon: {
    color: COLORS.primary,
    fontSize: 24,
    marginRight: 14,
  },
  brand: {
    flex: 1,
    color: COLORS.primary,
    fontSize: 24,
    fontWeight: "800",
    fontFamily: "Georgia",
  },
  profileDot: {
    width: 42,
    height: 42,
    borderRadius: 21,
    backgroundColor: COLORS.text,
    alignItems: "center",
    justifyContent: "center",
  },
  profileText: {
    color: "#fff",
    fontWeight: "800",
  },
});