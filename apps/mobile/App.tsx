import React, { useEffect, useState } from "react";
import { SafeAreaView, StyleSheet, View, Pressable } from "react-native";
import { StatusBar } from "expo-status-bar";

import UserSelectScreen from "./src/components/UserSelectScreen";
import ChatScreen from "./src/components/ChatScreen";
import HomeScreen from "./src/components/HomeScreen";
import FriendsScreen from "./src/components/FriendsScreen";
import GroupChatScreen from "./src/components/GroupChatScreen";
import ProfileScreen from "./src/components/ProfileScreen";
import BottomTabs, { Tab } from "./src/components/BottomTabs";
import Wordmark from "./src/components/Wordmark";
import { BellIcon } from "./src/components/Icons";
import ReconnectBanner from "./src/components/ReconnectBanner";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "./src/services/calendarApi";

import { API_BASE_URL } from "./src/constants/api";
import { COLORS } from "./src/constants/colors";
import { useFontsReady } from "./src/constants/typography";
import { getGroups } from "./src/services/chatApi";
import { MyGroup, PlanSummary, User } from "./src/types";

export default function App() {
  const fontsReady = useFontsReady();

  const [users, setUsers] = useState<User[]>([]);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("home");
  const [starterText, setStarterText] = useState<string>("");
  const [openGroup, setOpenGroup] = useState<MyGroup | null>(null);
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null);

  useEffect(() => {
    fetch(`${API_BASE_URL}/users`)
      .then((res) => res.json())
      .then(setUsers)
      .catch(() => console.log("Could not load users"));
  }, []);

  // Re-check the calendar connection when someone signs in and whenever they change tab.
  useEffect(() => {
    if (!selectedUser) return;
    getCalendarStatus(selectedUser.user_id).then(setCalendar).catch(() => setCalendar(null));
  }, [selectedUser, activeTab]);

  if (!fontsReady) {
    return <View style={styles.splash} />;
  }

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

  const goToPlan = (text?: string) => {
    setStarterText(text || "");
    setActiveTab("plans");
  };

  // A plan lives in a group chat (open that chat) or in the person's own SeatAll chat.
  const openPlan = async (plan: PlanSummary) => {
    const group = plan.group_id
      ? (await getGroups(selectedUser.user_id).catch(() => [] as MyGroup[])).find((g) => g.id === plan.group_id)
      : undefined;
    if (group?.conversation_id) {
      setOpenGroup(group);
      setActiveTab("friends");
    } else {
      goToPlan();
    }
  };

  const signOut = () => {
    setSelectedUser(null);
    setOpenGroup(null);
    setActiveTab("home");
  };

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar style="dark" />

      {/* App header */}
      <View style={styles.header}>
        <Wordmark />
        <Pressable style={styles.bell}>
          <BellIcon color={COLORS.inkSoft} size={20} />
        </Pressable>
      </View>

      {!!calendar?.needs_reconnect && (
        <ReconnectBanner onReconnect={() => startCalendarConnect(selectedUser.user_id)} />
      )}

      <View style={styles.body}>
        {activeTab === "home" && (
          <HomeScreen
            userId={selectedUser.user_id}
            userName={selectedUser.name}
            onStartChat={goToPlan}
            onOpenPlan={openPlan}
          />
        )}

        {/* Chat stays mounted so the conversation survives tab switches;
            we just hide it when another tab is active. */}
        <View style={[styles.fill, activeTab !== "plans" && styles.hidden]}>
          <ChatScreen
            selectedUser={selectedUser}
            starterText={starterText}
            onStarterTextConsumed={() => setStarterText("")}
          />
        </View>

        {activeTab === "friends" &&
          (openGroup && openGroup.conversation_id ? (
            <GroupChatScreen
              key={openGroup.conversation_id}
              user={selectedUser}
              conversationId={openGroup.conversation_id}
              title={openGroup.name}
              group={openGroup}
              onBack={() => setOpenGroup(null)}
            />
          ) : (
            <FriendsScreen user={selectedUser} onOpenGroup={setOpenGroup} />
          ))}

        {activeTab === "profile" && (
          <ProfileScreen
            user={selectedUser}
            onSwitchAccount={signOut}
            onLogout={signOut}
          />
        )}
      </View>

      <BottomTabs activeTab={activeTab} onChangeTab={setActiveTab} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  splash: { flex: 1, backgroundColor: COLORS.bg },
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 18,
    paddingTop: 6,
    paddingBottom: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: COLORS.hairSoft,
  },
  bell: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: COLORS.paperDeep,
    alignItems: "center",
    justifyContent: "center",
  },
  bellDot: {
    position: "absolute",
    top: 6,
    right: 7,
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: COLORS.primary,
    borderWidth: 1.5,
    borderColor: COLORS.bg,
  },
  body: { flex: 1 },
  fill: { flex: 1 },
  hidden: { display: "none" },
});
