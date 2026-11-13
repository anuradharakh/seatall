// Every jump between screens, in one place (these used to be state flips in App.tsx).

import { useRouter } from "expo-router";
import { useCallback, useMemo } from "react";

import { getGroups, getMyPlans, getPrivateChat, markNotificationsRead, planAgain } from "./services/chatApi";
import { useSession } from "./session";
import { AppNotification, ConversationItem, CuratedEvent, CuratedSection, MyGroup, PlanSummary } from "./types";

export function useNav() {
  const router = useRouter();
  const { user, setStarterText, setStarterMoodId, setResume, setAgain, rememberPlan } = useSession();
  const uid = user?.user_id ?? "";

  // Back, or to a safe place when the screen was opened by URL.
  const back = useCallback((fallback: "/home" | "/plans" | "/friends" | "/moods" = "/home") => {
    if (router.canGoBack()) router.back(); else router.replace(fallback);
  }, [router]);

  // The private SeatAll chat, optionally with text ready to send.
  const goToPlan = useCallback((text?: string, moodId?: string) => {
    setStarterText(text || "");
    setStarterMoodId(moodId || null);
    router.push("/concierge");
  }, [router, setStarterText, setStarterMoodId]);

  const openMessages = useCallback(() => router.push("/messages"), [router]);
  const openOnboarding = useCallback(() => router.push("/onboarding"), [router]);
  // Mood boards (B5): a new one, one to look at (new: its pictures and words; saved: its id), and back to the tab.
  // With a picture (the Moods tab's Quick add): Create mood opens with it already picked.
  const openMoodCreate = useCallback((picture?: string) => router.push(picture
    ? { pathname: "/mood/create", params: { picture } } : "/mood/create"), [router]);
  const openMood = useCallback((m: { id?: string; pictures?: string[]; context?: string; vibes?: string[] }, replace = false) => {
    const params = m.id ? { id: m.id }
      : { pictures: (m.pictures ?? []).join(","), context: m.context ?? "", vibes: (m.vibes ?? []).join(",") };
    (replace ? router.replace : router.push)({ pathname: "/mood/result", params });
  }, [router]);
  const openMoodEdit = useCallback((id: string) => router.push({ pathname: "/mood/create", params: { edit: id } }), [router]);
  const toMoods = useCallback(() => router.dismissTo("/moods"), [router]);     // back to the tab, not a second copy

  const openPlan = useCallback((plan: PlanSummary) => {
    rememberPlan(plan);
    router.push({ pathname: "/plan/[id]", params: { id: plan.id } });
  }, [router, rememberPlan]);

  // A plan by id (from a chat's plan banner); the plan screen looks its summary up.
  const openPlanId = useCallback((id: string) => {
    router.push({ pathname: "/plan/[id]", params: { id } });
  }, [router]);

  // A plan's own sub-screens: suggest a change, or pick a time / place (time?mode=move: the organizer moves it).
  const openPlanStep = useCallback((id: string, step: "change" | "time" | "place", params: Record<string, string> = {}) => {
    router.push({ pathname: `/plan/[id]/${step}`, params: { id, ...params } });
  }, [router]);

  // After a suggestion is sent: back to the plan itself, past the change menu.
  const backToPlan = useCallback((id: string) => {
    router.dismissTo({ pathname: "/plan/[id]", params: { id } });
  }, [router]);

  const openChat = useCallback((conversationId: string, title: string, groupId?: string) => {
    router.push({ pathname: "/chat/[id]", params: { id: conversationId, title, ...(groupId ? { groupId } : {}) } });
  }, [router]);

  // Friends: find someone by @handle or email, or make a group (UX refresh step 11).
  const openAddFriend = useCallback(() => router.push("/friends/add"), [router]);
  const openFriend = useCallback((id: string) => router.push({ pathname: "/friends/[id]", params: { id } }), [router]);
  // With friend ids (the Friends tab's Select): Create group opens with them already picked.
  // With text (a mood's request): the new group's "Plan something" opens its chat with that typed in.
  const openNewGroup = useCallback((withIds?: string[], planText?: string, moodId?: string) => router.push(withIds?.length || planText
    ? { pathname: "/group/new", params: { ...(withIds?.length ? { with: withIds.join(",") } : {}), ...(planText ? { plan: planText } : {}), ...(moodId ? { mood: moodId } : {}) } } : "/group/new"), [router]);
  // A group just made: its chat replaces the Create group screen, optionally with text ready to send.
  const openNewGroupChat = useCallback((g: MyGroup, prefill?: string, moodId?: string) => {
    if (g.conversation_id) router.replace({ pathname: "/chat/[id]", params: { id: g.conversation_id, title: g.name, groupId: g.id, ...(prefill ? { prefill } : {}), ...(prefill && moodId ? { mood: moodId } : {}) } });
  }, [router]);

  // A group's chat with text typed in, not sent (a mood's request, tagged @SeatAll).
  const openGroupWithText = useCallback((g: MyGroup, text: string, moodId?: string) => {
    if (g.conversation_id) router.push({ pathname: "/chat/[id]", params: { id: g.conversation_id, title: g.name, groupId: g.id, prefill: text, ...(moodId ? { mood: moodId } : {}) } });
  }, [router]);
  // A saved mood's "Find places": who is it for first (M4); the request travels in the URL.
  const openMoodWho = useCallback((request: string, moodId?: string) => router.push({ pathname: "/mood/who", params: { request, ...(moodId ? { mood: moodId } : {}) } }), [router]);

  const openGroup = useCallback((g: MyGroup) => {
    if (g.conversation_id) openChat(g.conversation_id, g.name, g.id);
  }, [openChat]);

  // Group info (UX v2 / V16): members, open plan, add / make admin / leave.
  const openGroupInfo = useCallback((groupId: string) => router.push({ pathname: "/group/[id]", params: { id: groupId } }), [router]);

  const findGroup = useCallback(async (groupId?: string | null) =>
    groupId ? (await getGroups(uid).catch(() => [] as MyGroup[])).find((g) => g.id === groupId) : undefined, [uid]);

  // A plan lives in a group chat, in its own shared plan chat, or in the person's own SeatAll chat.
  // A plan's chat (its group's chat, its own plan chat, else your private SeatAll chat), optionally with text typed in.
  const openPlanConversation = useCallback(async (plan: PlanSummary, prefill?: string) => {
    const group = await findGroup(plan.group_id);
    const chat = group?.conversation_id
      ? { id: group.conversation_id, title: group.name, groupId: group.id }
      : plan.plan_chat_id ? { id: plan.plan_chat_id, title: plan.name || plan.title || "Plan chat" } : null;
    if (!chat) { goToPlan(prefill); return; }
    router.push({ pathname: "/chat/[id]", params: { ...chat, ...(prefill ? { prefill } : {}) } });
  }, [findGroup, goToPlan, router]);

  // A curated event's "Let's go" (C6): the group's chat (or your private chat) with the request typed, not sent.
  const openCuratedEvent = useCallback((sec: CuratedSection, e: CuratedEvent) => {
    const text = `@SeatAll let's go to ${e.title} (${e.when})`;
    if (sec.kind === "group" && sec.conversation_id) {
      router.push({ pathname: "/chat/[id]", params: { id: sec.conversation_id, title: sec.name ?? "Group", ...(sec.group_id ? { groupId: sec.group_id } : {}), prefill: text } });
    } else goToPlan(text.replace("@SeatAll ", ""));
  }, [goToPlan, router]);

  // A past plan's "Plan it again": a group plan's chat, where SeatAll has just posted its line; otherwise your private
  // SeatAll chat opening with it (decided 2026-11-03). Throws when the server says no (the plan screen shows why).
  const openPlanAgain = useCallback(async (plan: PlanSummary) => {
    const r = await planAgain(uid, plan.id);
    const group = r.where === "group" ? await findGroup(plan.group_id) : undefined;
    if (r.where === "group" && r.conversation_id) {
      router.push({ pathname: "/chat/[id]", params: { id: r.conversation_id, title: group?.name ?? plan.group_name ?? "Group", ...(plan.group_id ? { groupId: plan.group_id } : {}) } });
      return;
    }
    setAgain({ planId: plan.id, line: r.line });
    router.push("/concierge");
  }, [uid, findGroup, router, setAgain]);

  // The Messages hub: a past 1:1 chat reopens the private chat; anything else opens its conversation.
  const openFromHub = useCallback(async (c: ConversationItem) => {
    if (c.kind === "private" && c.plan_id) {
      const chat = await getPrivateChat(uid, c.plan_id).catch(() => null);
      if (chat) { setResume(chat); router.push("/concierge"); }
      return;
    }
    if (c.conversation_id) openChat(c.conversation_id, c.title);
  }, [uid, setResume, router, openChat]);

  const openNotification = useCallback(async (n: AppNotification, onRead: () => void) => {
    if (!n.read_at) markNotificationsRead(uid, [n.id]).then(onRead).catch(() => {});
    const group = await findGroup(n.group_id);
    if (group?.conversation_id) { openGroup(group); return; }
    if (n.plan_id) {      // e.g. "Sam invited you to ...": open that plan's shared chat
      const plan = (await getMyPlans(uid).catch(() => [] as PlanSummary[])).find((p) => p.id === n.plan_id);
      if (plan?.plan_chat_id) openChat(plan.plan_chat_id, plan.name || plan.title || "Plan chat");
    }
  }, [uid, findGroup, openGroup, openChat]);

  return useMemo(() => ({ back, goToPlan, openMessages, openOnboarding, openMoodCreate, openMood, openMoodEdit, openMoodWho, openGroupWithText, toMoods, openAddFriend, openFriend, openNewGroup, openNewGroupChat, openPlan, openPlanId, openPlanStep, backToPlan, openChat, openGroup, openPlanConversation, openFromHub, openNotification, findGroup, openGroupInfo, openCuratedEvent, openPlanAgain }),
    [back, goToPlan, openMessages, openOnboarding, openMoodCreate, openMood, openMoodEdit, openMoodWho, openGroupWithText, toMoods, openAddFriend, openFriend, openNewGroup, openNewGroupChat, openPlan, openPlanId, openPlanStep, backToPlan, openChat, openGroup, openPlanConversation, openFromHub, openNotification, findGroup, openGroupInfo, openCuratedEvent, openPlanAgain]);
}
