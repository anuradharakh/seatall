// Unread counts (UX refresh B1): the Messages icon's total, and marking a chat read while it is on screen.
// A chat counts as read only while its screen is the one showing and the browser tab is visible, and only up to
// the newest message it has shown, so nothing that arrives later is marked by accident.

import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";

import { getConversations, markConversationRead } from "./services/chatApi";

const listeners = new Set<() => void>();
const visible = () => typeof document === "undefined" || document.visibilityState !== "hidden";

export async function markRead(userId: string, conversationId: string, upTo?: number) {
  await markConversationRead(userId, conversationId, upTo).catch(() => {});
  listeners.forEach((f) => f());
}

/** The total for the header's Messages icon: re-read every few seconds, on moving around, and after a read. */
export function useUnreadTotal(userId: string, pathname: string) {
  const [total, setTotal] = useState(0);
  const refresh = useCallback(() => {
    getConversations(userId).then((c) => setTotal(c.reduce((n, x) => n + (x.unread ?? 0), 0))).catch(() => {});
  }, [userId]);
  useEffect(() => { refresh(); }, [refresh, pathname]);
  useEffect(() => {
    const id = setInterval(refresh, 8000);
    listeners.add(refresh);
    return () => { clearInterval(id); listeners.delete(refresh); };
  }, [refresh]);
  return total;
}

/** Mark a group or plan chat read up to `lastId` while its screen is focused and the tab is visible. */
export function useMarkRead(userId: string, conversationId: string, lastId?: number) {
  const focused = useRef(false);
  const mark = useCallback(() => {
    if (focused.current && lastId && visible()) markRead(userId, conversationId, lastId);
  }, [userId, conversationId, lastId]);
  useFocusEffect(useCallback(() => { focused.current = true; mark(); return () => { focused.current = false; }; }, [mark]));
  useEffect(() => {
    if (typeof document === "undefined") return;
    document.addEventListener("visibilitychange", mark);
    return () => document.removeEventListener("visibilitychange", mark);
  }, [mark]);
}
