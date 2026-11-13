// Who is signed in, and the bits of state that used to live in App.tsx and cross screens:
// the private SeatAll chat's starter text / resume, and the plan last opened from a list.
// Until login (S12) "signed in" means a person picked on the landing screen; their id is kept
// in the browser so a reload or a deep link (/plan/<id>) keeps them in.

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Platform } from "react-native";

import { API_BASE_URL } from "./constants/api";
import { getMyPlans, getPlan } from "./services/chatApi";
import { AgainPrompt, PlanSummary, PrivateChat, User } from "./types";

const KEY = "seatall.user_id";
const stored = {
  get: () => (Platform.OS === "web" && typeof localStorage !== "undefined" ? localStorage.getItem(KEY) : null),
  set: (id: string | null) => {
    if (Platform.OS !== "web" || typeof localStorage === "undefined") return;
    id ? localStorage.setItem(KEY, id) : localStorage.removeItem(KEY);
  },
};

type Session = {
  users: User[];
  user: User | null;
  ready: boolean;                       // users loaded and the stored person restored
  signIn: (u: User) => void;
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

  useEffect(() => {
    fetch(`${API_BASE_URL}/users`)
      .then((res) => res.json())
      .then((list: User[]) => {
        setUsers(list);
        const id = stored.get();
        setUser(list.find((u) => u.user_id === id) ?? null);
      })
      .catch(() => console.log("Could not load users"))
      .finally(() => setReady(true));
  }, []);

  const signIn = useCallback((u: User) => { stored.set(u.user_id); setUser(u); }, []);
  const signOut = useCallback(() => {
    stored.set(null);
    setUser(null);
    setStarterText("");
    setStarterMoodId(null);
    setResume(null);
    setAgain(null);
    setPlans({});
  }, []);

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
