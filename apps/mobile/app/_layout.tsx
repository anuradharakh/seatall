// The app shell: fonts, error boundary, toasts, the signed-in person, and what every signed-in
// screen shares (header with Messages and the bell, calendar reconnect banner, notifications).
// The private SeatAll chat stays mounted under the screens so the conversation survives
// navigation; it is shown on /concierge.

import Feather from "@react-native-vector-icons/feather";
import { Stack, usePathname, useRouter } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";

import ChatScreen from "../src/components/ChatScreen";
import { BellIcon } from "../src/components/Icons";
import NotificationsPanel from "../src/components/NotificationsPanel";
import ReconnectBanner from "../src/components/ReconnectBanner";
import { ErrorBoundary } from "../src/components/ui/ErrorBoundary";
import { ToastProvider } from "../src/components/ui";
import Wordmark from "../src/components/Wordmark";
import { COLORS } from "../src/constants/colors";
import { useFontsReady } from "../src/constants/typography";
import { useNav } from "../src/navigation";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "../src/services/calendarApi";
import { getMe, getNotifications, markNotificationsRead } from "../src/services/chatApi";
import { SessionProvider, useSession } from "../src/session";
import { StartPlanProvider } from "../src/startPlan";
import { AppNotification } from "../src/types";
import { markRead, useUnreadTotal } from "../src/unread";

export default function RootLayout() {
  const fontsReady = useFontsReady();
  if (!fontsReady) return <View style={styles.splash} />;
  return (
    <SafeAreaProvider>
      <ErrorBoundary>
        <ToastProvider>
          <SessionProvider>
            <StatusBar style="dark" />
            <StartPlanProvider>
              <Shell />
            </StartPlanProvider>
          </SessionProvider>
        </ToastProvider>
      </ErrorBoundary>
    </SafeAreaProvider>
  );
}

function Shell() {
  const { user, ready } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  // the only screen that works before sign-in: the landing screen
  const onLanding = pathname === "/";

  // Only those work without someone signed in.
  useEffect(() => {
    if (ready && !user && !onLanding) router.replace("/");
  }, [ready, user, onLanding, router]);

  return (
    <SafeAreaView style={styles.container} edges={["top", "left", "right"]}>
      {user && !onLanding && pathname !== "/onboarding" ? <SignedInChrome pathname={pathname} /> : null}
      <View style={styles.body}>
        {!ready ? <View style={[StyleSheet.absoluteFill, styles.splash, { zIndex: 1 }]} /> : null}
        <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: COLORS.bg } }} />
        {user ? <PrivateChat key={user.user_id} visible={pathname === "/concierge"} /> : null}
      </View>
    </SafeAreaView>
  );
}

function SignedInChrome({ pathname }: { pathname: string }) {
  const { user } = useSession();
  const nav = useNav();
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null);
  const [bell, setBell] = useState<{ unread: number; items: AppNotification[] }>({ unread: 0, items: [] });
  const [bellOpen, setBellOpen] = useState(false);
  const uid = user!.user_id;
  const unread = useUnreadTotal(uid, pathname);

  // Re-check the calendar connection when someone signs in and whenever they move around.
  useEffect(() => {
    getCalendarStatus(uid).then(setCalendar).catch(() => setCalendar(null));
  }, [uid, pathname]);

  // The bell: check for new alerts every few seconds while signed in (and right after opening it).
  const refreshBell = useCallback(() => {
    getNotifications(uid).then((r) => setBell({ unread: r.unread, items: r.notifications })).catch(() => {});
  }, [uid]);
  useEffect(() => {
    setBell({ unread: 0, items: [] });
    setBellOpen(false);
    refreshBell();
    const id = setInterval(refreshBell, 8000);
    return () => clearInterval(id);
  }, [refreshBell]);

  return (
    <>
      <View style={styles.header}>
        <Wordmark />
        <View style={styles.headerRight}>
          <Pressable style={styles.iconBtn} accessibilityLabel="Messages" onPress={() => nav.openMessages()}>
            <Feather name="message-circle" size={18} color={COLORS.inkSoft} />
            {unread > 0 && (
              <View style={styles.badge}><Text style={styles.badgeText}>{unread > 9 ? "9+" : unread}</Text></View>
            )}
          </Pressable>
          <Pressable style={styles.iconBtn} accessibilityLabel="Notifications" onPress={() => { setBellOpen((o) => !o); refreshBell(); }}>
            <BellIcon color={COLORS.inkSoft} size={20} />
            {/* v2: the bell shows a dot; the panel says how many */}
            {bell.unread > 0 && <View style={styles.dot} accessibilityLabel={`${bell.unread} unread`} />}
          </Pressable>
        </View>
      </View>
      {!!calendar?.needs_reconnect && <ReconnectBanner onReconnect={() => startCalendarConnect(uid)} />}
      {bellOpen && (
        <NotificationsPanel
          items={bell.items}
          unread={bell.unread}
          onOpen={(n) => { setBellOpen(false); nav.openNotification(n, refreshBell); }}
          onMarkAllRead={() => markNotificationsRead(uid).then(refreshBell).catch(() => {})}
          onClose={() => setBellOpen(false)}
        />
      )}
    </>
  );
}

// The 1:1 chat with SeatAll ("Start a plan"). Mounted once per person, hidden when not on /concierge.
function PrivateChat({ visible }: { visible: boolean }) {
  const { user, starterText, setStarterText, starterMoodId, resume, setResume, again, setAgain } = useSession();
  const nav = useNav();
  // Unread counts: while it's showing, SeatAll's replies here are read (one marker for every private chat).
  useEffect(() => {
    if (!visible) return;
    let conv: string | null = null;
    const mark = () => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (conv) markRead(user!.user_id, conv);
      else getMe(user!.user_id).then((me) => { conv = me.assistant_conversation_id; if (conv) markRead(user!.user_id, conv); }).catch(() => {});
    };
    mark();
    const id = setInterval(mark, 5000);
    return () => clearInterval(id);
  }, [visible, user]);
  return (
    <View style={[StyleSheet.absoluteFill, styles.chat, !visible && styles.hidden]}>
      <ChatScreen
        onBack={() => nav.back("/plans")}
        selectedUser={user!}
        starterText={starterText}
        starterMoodId={starterMoodId}
        onStarterTextConsumed={() => setStarterText("")}
        onOpenSharedChat={(conversationId, title) => nav.openChat(conversationId, title)}
        resume={resume}
        onResumeConsumed={() => setResume(null)}
        again={again}
        onAgainConsumed={() => setAgain(null)}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  splash: { flex: 1, backgroundColor: COLORS.bg },
  container: { flex: 1, backgroundColor: COLORS.bg },
  body: { flex: 1 },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingHorizontal: 18, paddingTop: 6, paddingBottom: 12,
    borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: COLORS.hairSoft,
  },
  headerRight: { flexDirection: "row", gap: 8 },
  iconBtn: { width: 40, height: 40, borderRadius: 20, backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, alignItems: "center", justifyContent: "center" },
  dot: { position: "absolute", top: 8, right: 9, width: 8, height: 8, borderRadius: 4, backgroundColor: COLORS.primary, borderWidth: 2, borderColor: COLORS.card },
  badge: {
    position: "absolute", top: -2, right: -2, minWidth: 18, height: 18, borderRadius: 9, paddingHorizontal: 5,
    backgroundColor: COLORS.primary, borderWidth: 2, borderColor: COLORS.bg, alignItems: "center", justifyContent: "center",
  },
  badgeText: { color: "#fff", fontSize: 10, fontWeight: "700" },
  chat: { backgroundColor: COLORS.bg },
  hidden: { display: "none" },
});
