import React, { useEffect, useState } from "react";
import { SafeAreaView, StyleSheet } from "react-native";

import UserSelectScreen from "./src/components/UserSelectScreen";
import ChatScreen from "./src/components/ChatScreen";

import { API_BASE_URL } from "./src/constants/api";
import { COLORS } from "./src/constants/colors";
import { User } from "./src/types";

export default function App() {
  const [users, setUsers] = useState<User[]>([]);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);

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
        onSelectUser={(user) => setSelectedUser(user)}
      />
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <ChatScreen selectedUser={selectedUser} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.bg,
    padding: 24,
  },
});