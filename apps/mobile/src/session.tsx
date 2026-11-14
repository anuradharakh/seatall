// Who is signed in, and the bits of state that used to live in App.tsx and cross screens:
// the private SeatAll chat's starter text / resume, and the plan last opened from a list.
// "Signed in" is decided by the server's cookie (S12): on load the app asks who the cookie belongs to, so a reload or a deep link
// (/plan/<id>) keeps them in. Nothing about who you are is kept in the browser's storage.

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { API_BASE_URL } from "./constants/api";
import { login, logout, setSignedOutHandler, whoAmI } from "./services/authApi";
import { getMyPlans, getPlan } from "./services/chatApi";
import { AgainPrompt, PlanSummary, PrivateChat, User } from "./types";

// An older version of the app kept the picked person's id here; it is no longer used, so clear it.
const OLD_KEY = "seatall.user_id";
const forgetOldPick = () => { if (typeof localStorage !== "undefined") localStorage.removeItem(OLD_KEY); };

type Session = {
  users: User[];
  user: User | null;
  ready: boolean;                       // users loaded and the stored person restored
  /** Check the email and password; the person is signed in, or the server's message comes back. */
  signIn: (email: string, password: string) => Promise<string | null>;
  signOut: () => void;
  // The private SeatAll chat (it stays mounted; these feed it).
  starterText: string;
  setStarterText: (t: string) => void;
  starterMoodId: string | null;     // the saved mood the starter text came from (its words go to the agent, not the chat)
  setStarterMoodId: (id: string | null) => void;
  resume: PrivateChat | null;
  setResume: (c: PrivateChat | null) => void;
  // "Plan it again" on a past plan with no group: a fresh private chat opening with SeatAll's line
  again: AgainPrompt | null;
  setAgain: (a: AgainPrompt | null) => void;
  // Plans opened from a list, so the plan screen has its summary without refetching.
  rememberPlan: (p: PlanSummary) => void;
  /** The plan, null when it isn't this person's or is gone (403 / 404), "error" when it couldn't be loaded. */
  findPlan: (id: string) => Promise<PlanSummary | null | "error">;
};

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [users, setUsers] = useState<User[]>([]);
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [starterText, setStarterText] = useState("");
  const [starterMoodId, setStarterMoodId] = useState<string | null>(null);
  const [resume, setResume] = useState<PrivateChat | null>(null);
  const [again, setAgain] = useState<AgainPrompt | null>(null);
  const [plans, setPlans] = useState<Record<string, PlanSummary>>({});

  // The list of people is only for the signed-in (the server refuses it otherwise); the app finds yourself in it.
  const loadUsers = useCallback(
    () => fetch(`${API_BASE_URL}/users`, { credentials: "include" }).then((res) => (res.ok ? (res.json() as Promise<User[]>) : [])).catch(() => [] as User[]),
    [],
  );

  useEffect(() => {
    forgetOldPick();
    whoAmI()
      .then(async (me) => {
        if (!me) return;
        const list = await loadUsers();
        setUsers(list);
        setUser(list.find((u) => u.user_id === me.id) ?? null);
      })
      .finally(() => setReady(true));
  }, [loadUsers]);

  const signIn = useCallback(async (email: string, password: string): Promise<string | null> => {
    const result = await login(email, password);
    if ("error" in result) return result.error;
    const list = await loadUsers();
    setUsers(list);
    const person = list.find((u) => u.user_id === result.user.id);
    if (!person) return "Signed in, but couldn't load your profile. Please try again.";
    setUser(person);
    return null;
  }, [loadUsers]);
  const signOut = useCallback(() => {
    logout();
    setUser(null);
    setUsers([]);
    setStarterText("");
    setStarterMoodId(null);
    setResume(null);
    setAgain(null);
    setPlans({});
  }, []);

  // Any request the server answers with "please sign in" (the session ended) returns to the sign-in screen.
  useEffect(() => {
    setSignedOutHandler(signOut);
    return () => setSignedOutHandler(null);
  }, [signOut]);

  const rememberPlan = useCallback((p: PlanSummary) => setPlans((m) => ({ ...m, [p.id]: p })), []);
  // A plan opened by URL: look it up in this person's current and past plans.
  const findPlan = useCallback(async (id: string): Promise<PlanSummary | null | "error"> => {
    if (plans[id]) return plans[id];
    if (!user) return null;
    const [current, past] = await Promise.all([
      getMyPlans(user.user_id, false, true).catch(() => [] as PlanSummary[]),
      getMyPlans(user.user_id, true).catch(() => [] as PlanSummary[]),
    ]);
    const listed = [...current, ...past].find((p) => p.id === id);
    if (listed) return listed;
    // not in either list (a cancelled plan, say): the plan itself, if this person is in it
    let unreachable = false;
    const view = await getPlan(user.user_id, id).catch((e) => {
      unreachable = e?.status !== 403 && e?.status !== 404;   // the server said no, or never answered
      return null;
    });
    if (!view) return unreachable ? "error" : null;
    const people = view.participants ?? [];
    return {
      id: view.id, title: view.title ?? null, status: view.status, venue_name: null,
      booked: view.status === "booked", confirmation_number: null, start_at: view.start_at ?? null,
      timezone: view.timezone ?? "America/Chicago", accepted: people.filter((p) => p.response_status === "accepted").length,
      people: people.length, my_rsvp: view.my_rsvp ?? null, group_id: view.group_id ?? null, group_name: null,
      plan_chat_id: null, is_past: view.is_past,
    } as PlanSummary;
  }, [plans, user]);

  const value = useMemo<Session>(() => ({
    users, user, ready, signIn, signOut, starterText, setStarterText, starterMoodId, setStarterMoodId, resume, setResume, again, setAgain, rememberPlan, findPlan,
  }), [users, user, ready, signIn, signOut, starterText, starterMoodId, resume, again, rememberPlan, findPlan]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}
