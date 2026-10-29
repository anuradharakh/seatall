import React, { useCallback, useEffect, useState } from "react";
import { SafeAreaView, StyleSheet, View, Pressable, Text } from "react-native";
import { StatusBar } from "expo-status-bar";

import UserSelectScreen from "./src/components/UserSelectScreen";
import ChatScreen from "./src/components/ChatScreen";
import HomeScreen from "./src/components/HomeScreen";
import FriendsScreen from "./src/components/FriendsScreen";
import GroupChatScreen from "./src/components/GroupChatScreen";
import PlanDetailScreen from "./src/components/PlanDetailScreen";
import MessagesScreen from "./src/components/MessagesScreen";
import ProfileScreen from "./src/components/ProfileScreen";
import BottomTabs, { Tab } from "./src/components/BottomTabs";
import Wordmark from "./src/components/Wordmark";
import { BellIcon, ChevronLeftIcon } from "./src/components/Icons";
import MyPlansScreen from "./src/components/MyPlansScreen";
import ReconnectBanner from "./src/components/ReconnectBanner";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "./src/services/calendarApi";

import { API_BASE_URL } from "./src/constants/api";
import { COLORS } from "./src/constants/colors";
import { FONT, useFontsReady } from "./src/constants/typography";
import NotificationsPanel from "./src/components/NotificationsPanel";
import { getGroups, getMyPlans, getNotifications, getPrivateChat, markNotificationsRead } from "./src/services/chatApi";
import { AppNotification, ConversationItem, MyGroup, PlanSummary, PrivateChat, User } from "./src/types";

export default function App() {
  const fontsReady = useFontsReady();

  const [users, setUsers] = useState<User[]>([]);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("home");
  const [starterText, setStarterText] = useState<string>("");
  const [openGroup, setOpenGroup] = useState<MyGroup | null>(null);
  // A plan's own shared chat (plans made outside a group chat, once two people are in them).
  const [planChat, setPlanChat] = useState<{ conversationId: string; title: string } | null>(null);
  // The plan detail screen (time, place, guests, booking, actions), opened from Home.
  const [planDetail, setPlanDetail] = useState<PlanSummary | null>(null);
  const [pastPlan, setPastPlan] = useState<PlanSummary | null>(null);   // a past plan opened from the Profile
  // The Messages hub: a group / plan chat opened from it, and a past 1:1 chat being reopened in the Plans tab.
  const [hubChat, setHubChat] = useState<{ conversationId: string; title: string } | null>(null);
  const [resumeChat, setResumeChat] = useState<PrivateChat | null>(null);
  // The Plans tab: "My Plans" (the list), the private SeatAll chat ("Start a plan"), or a plan opened from the list.
  const [plansView, setPlansView] = useState<"list" | "chat">("list");
  const [plansPlan, setPlansPlan] = useState<PlanSummary | null>(null);
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null);
  const [bell, setBell] = useState<{ unread: number; items: AppNotification[] }>({ unread: 0, items: [] });
  const [bellOpen, setBellOpen] = useState(false);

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

  // The bell: check for new alerts every few seconds while signed in (and right after opening it).
  const refreshBell = useCallback(() => {
    if (!selectedUser) return;
    getNotifications(selectedUser.user_id)
      .then((r) => setBell({ unread: r.unread, items: r.notifications }))
      .catch(() => {});
  }, [selectedUser]);

  useEffect(() => {
    setBell({ unread: 0, items: [] });
    setBellOpen(false);
    if (!selectedUser) return;
    refreshBell();
    const id = setInterval(refreshBell, 8000);
    return () => clearInterval(id);
  }, [selectedUser, refreshBell]);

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
    setPlansPlan(null);
    setPlansView("chat");
    setActiveTab("plans");
  };
  // Tapping Plans while already in it goes back to the list (QA P-13).
  const changeTab = (tab: Tab) => {
    if (tab === "plans" && activeTab === "plans") { setPlansView("list"); setPlansPlan(null); }
    setActiveTab(tab);
  };

  const openPlanChat = (plan: PlanSummary) => {
    setPlanChat({ conversationId: plan.plan_chat_id as string, title: plan.title || plan.venue_name || "Plan chat" });
    setActiveTab("home");
  };

  // Tapping a plan on Home opens its detail screen; "Open chat" there goes to where the plan is discussed.
  const openPlan = (plan: PlanSummary) => setPlanDetail(plan);
  const openFromHub = async (c: ConversationItem) => {
    if (c.kind === "private" && c.plan_id) {
      const chat = await getPrivateChat(selectedUser.user_id, c.plan_id).catch(() => null);
      if (chat) {
        setResumeChat(chat);
        setPlansPlan(null);
        setPlansView("chat");
        setActiveTab("plans");
      }
      return;
    }
    if (c.conversation_id) setHubChat({ conversationId: c.conversation_id, title: c.title });
  };

  // A plan lives in a group chat (open that chat), in its own shared plan chat, or in the person's own SeatAll chat.
  const openPlanConversation = async (plan: PlanSummary) => {
    setPlanDetail(null);
    const group = plan.group_id
      ? (await getGroups(selectedUser.user_id).catch(() => [] as MyGroup[])).find((g) => g.id === plan.group_id)
      : undefined;
    if (group?.conversation_id) {
      setOpenGroup(group);
      setActiveTab("friends");
    } else if (plan.plan_chat_id) {
      openPlanChat(plan);
    } else {
      goToPlan();
    }
  };

  const openNotification = async (n: AppNotification) => {
    setBellOpen(false);
    if (!n.read_at) {
      markNotificationsRead(selectedUser.user_id, [n.id]).then(refreshBell).catch(() => {});
    }
    const group = n.group_id
      ? (await getGroups(selectedUser.user_id).catch(() => [] as MyGroup[])).find((g) => g.id === n.group_id)
      : undefined;
    if (group?.conversation_id) {
      setOpenGroup(group);
      setActiveTab("friends");
      return;
    }
    if (n.plan_id) {      // e.g. "Sam invited you to ...": open that plan's shared chat
      const plan = (await getMyPlans(selectedUser.user_id).catch(() => [] as PlanSummary[])).find((p) => p.id === n.plan_id);
      if (plan?.plan_chat_id) openPlanChat(plan);
    }
  };

  const signOut = () => {
    setSelectedUser(null);
    setOpenGroup(null);
    setPlanChat(null);
    setPlanDetail(null);
    setHubChat(null);
    setResumeChat(null);
    setPlansView("list");
    setPlansPlan(null);
    setActiveTab("home");
  };

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar style="dark" />

      {/* App header */}
      <View style={styles.header}>
        <Wordmark />
        <Pressable style={styles.bell} accessibilityLabel="Notifications" onPress={() => { setBellOpen((o) => !o); refreshBell(); }}>
          <BellIcon color={COLORS.inkSoft} size={20} />
          {bell.unread > 0 && (
            <View style={styles.bellBadge}><Text style={styles.bellBadgeText}>{bell.unread > 9 ? "9+" : bell.unread}</Text></View>
          )}
        </Pressable>
      </View>

      {!!calendar?.needs_reconnect && (
        <ReconnectBanner onReconnect={() => startCalendarConnect(selectedUser.user_id)} />
      )}

      <View style={styles.body}>
        {activeTab === "home" &&
          (planChat ? (
            <GroupChatScreen
              key={planChat.conversationId}
              user={selectedUser}
              conversationId={planChat.conversationId}
              title={planChat.title}
              onBack={() => setPlanChat(null)}
            />
          ) : planDetail ? (
            <PlanDetailScreen
              key={planDetail.id}
              user={selectedUser}
              summary={planDetail}
              onBack={() => setPlanDetail(null)}
              onOpenChat={openPlanConversation}
            />
          ) : (
            <HomeScreen
              userId={selectedUser.user_id}
              userName={selectedUser.name}
              onStartChat={goToPlan}
              onOpenPlan={openPlan}
              onViewAll={() => { setPlansView("list"); setPlansPlan(null); setActiveTab("plans"); }}
            />
          ))}

        {activeTab === "plans" && plansView === "list" && (plansPlan ? (
          <PlanDetailScreen
            key={plansPlan.id}
            user={selectedUser}
            summary={plansPlan}
            onBack={() => setPlansPlan(null)}
            onOpenChat={openPlanConversation}
          />
        ) : (
          <MyPlansScreen user={selectedUser} onOpenPlan={setPlansPlan} onStartPlan={() => goToPlan()} />
        ))}

        {/* The private chat stays mounted so the conversation survives tab switches;
            we just hide it when another tab (or My Plans) is showing. */}
        <View style={[styles.fill, (activeTab !== "plans" || plansView !== "chat") && styles.hidden]}>
          <Pressable onPress={() => setPlansView("list")} style={styles.backToPlans} accessibilityLabel="Back to My Plans">
            <ChevronLeftIcon color={COLORS.primary} size={14} />
            <Text style={styles.backToPlansText}>My Plans</Text>
          </Pressable>
          <ChatScreen
            selectedUser={selectedUser}
            starterText={starterText}
            onStarterTextConsumed={() => setStarterText("")}
            onOpenSharedChat={(conversationId, title) => {
              setPlanChat({ conversationId, title });
              setActiveTab("home");
            }}
            resume={resumeChat}
            onResumeConsumed={() => setResumeChat(null)}
          />
        </View>

        {activeTab === "chats" &&
          (hubChat ? (
            <GroupChatScreen
              key={hubChat.conversationId}
              user={selectedUser}
              conversationId={hubChat.conversationId}
              title={hubChat.title}
              onBack={() => setHubChat(null)}
            />
          ) : (
            <MessagesScreen user={selectedUser} onOpen={openFromHub} onNewChat={() => goToPlan()} />
          ))}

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

        {activeTab === "profile" && (pastPlan ? (
          <PlanDetailScreen
            key={pastPlan.id}
            user={selectedUser}
            summary={pastPlan}
            onBack={() => setPastPlan(null)}
            onOpenChat={openPlanConversation}
          />
        ) : (
          <ProfileScreen
            user={selectedUser}
            onSwitchAccount={signOut}
            onLogout={signOut}
            onOpenPlan={setPastPlan}
          />
        ))}
      </View>

      {bellOpen && (
        <NotificationsPanel
          items={bell.items}
          unread={bell.unread}
          onOpen={openNotification}
          onMarkAllRead={() => markNotificationsRead(selectedUser.user_id).then(refreshBell).catch(() => {})}
          onClose={() => setBellOpen(false)}
        />
      )}

      <BottomTabs activeTab={activeTab} onChangeTab={changeTab} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  backToPlans: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 16, paddingVertical: 8 },
  backToPlansText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary },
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
  bellBadge: {
    position: "absolute", top: -3, right: -3, minWidth: 16, height: 16, borderRadius: 8, paddingHorizontal: 3,
    backgroundColor: COLORS.primary, borderWidth: 1.5, borderColor: COLORS.bg, alignItems: "center", justifyContent: "center",
  },
  bellBadgeText: { color: "#fff", fontSize: 9.5, fontWeight: "700" },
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
