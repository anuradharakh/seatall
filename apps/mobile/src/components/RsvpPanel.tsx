import React, { useState } from "react";
import { View, Text, Pressable, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { setRsvp } from "../services/chatApi";
import { PlanView } from "../types";

// RSVP for one plan: "does it work for you?" while you haven't answered, then "Your answer: … · Change".
// Calls POST /api/plans/{id}/rsvp only; the time shown is always the plan's current one, so after a move
// (which resets everyone to pending) it simply asks again about the new time.

type Answer = "accepted" | "declined" | "pending";
// the design's words: "Works for me" / "Can't make it" to answer, "Works" / "Can't make it" / "Pending" as the status
const ANSWER: Record<Answer, string> = { accepted: "Works for me", declined: "Can't make it", pending: "Not sure yet" };
const STATUS: Record<Answer, string> = { accepted: "Works", declined: "Can't make it", pending: "Pending" };
const OPEN = ["draft", "planning", "ready_to_book", "booked"];

export const fmtPlanTime = (plan: PlanView) =>
  plan.start_at ? new Date(plan.start_at).toLocaleString([], {
    weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: plan.timezone,
  }) : null;

/** "2 in · 1 can't · waiting on Minhae" (the same facts the plan's guest list shows). */
export function whoIsIn(plan: PlanView): string {
  const people = plan.participants ?? [];
  const inn = people.filter((p) => p.response_status === "accepted").length;
  const out = people.filter((p) => p.response_status === "declined").length;
  const waiting = people.filter((p) => p.response_status === "pending").map((p) => p.name ?? "someone");
  return [`${inn} in`, out ? `${out} can't` : null, waiting.length ? `waiting on ${waiting.join(", ")}` : null]
    .filter(Boolean).join(" · ");
}

/** Whether this person can still answer: in the plan, not its organizer, plan still open and not over. */
export const canAnswer = (plan: PlanView, userId: string) =>
  OPEN.includes(plan.status) && !plan.is_past && plan.organizer_id !== userId && plan.my_rsvp != null;

export function RsvpPanel({ userId, plan, onChanged, compact, onSuggest }: {
  userId: string; plan: PlanView; onChanged: () => void;
  compact?: boolean;   // the chat card: a short line once answered (the plan screen always shows "Your answer")
  onSuggest?: () => void;   // v2: "Suggest a change" beside the answers (guests only; the caller decides)
}) {
  const [changing, setChanging] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mine = (plan.my_rsvp ?? "pending") as Answer;
  const when = fmtPlanTime(plan);
  const place = plan.options?.find((o) => o.id === plan.selected_option_id)?.name;

  const myVote = plan.votes?.options.find((o) => o.option_id === plan.my_vote)?.name;
  const table = (plan.bookings ?? []).find((b) => b.status === "confirmed" || b.status === "held");
  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "The organizer";
  // "Leave this gathering?" (the design's Opt Out sheet): who carries on, where, and what leaving changes
  const others = (plan.participants ?? []).filter((p) => p.user_id !== userId && p.response_status !== "declined")
    .map((p) => p.name ?? "someone");
  const where = place ?? plan.options?.find((o) => o.id === table?.option_id)?.name;
  const leaveText = [
    others.length === 1 ? `${others[0]} carries on${where ? ` at ${where}` : ""} as planned.`
      : others.length ? `The other ${others.length} (${others.join(", ")}) carry on${where ? ` at ${where}` : ""} as planned.` : null,
    myVote ? `Your vote for ${myVote} will be removed.` : null,
    table ? `The table stays booked for ${table.party_size}; ${organizer} will be told.` : "You can change your mind later.",
  ].filter(Boolean).join(" ");

  const answer = async (status: Answer) => {
    setBusy(true); setError(null);
    try { await setRsvp(userId, plan.id, status); setChanging(false); setLeaving(false); onChanged(); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  const choices = (
    <View style={styles.row}>
      {(["accepted", "declined", "pending"] as Answer[]).filter((a) => a !== mine).map((a) => (
        <Pressable key={a} disabled={busy}
          onPress={() => (a === "declined" ? setLeaving(true) : answer(a))}
          style={a === "accepted" ? styles.go : styles.ghost}>
          <Text style={a === "accepted" ? styles.goText : styles.ghostText}>{ANSWER[a]}</Text>
        </Pressable>
      ))}
    </View>
  );
  const confirmLeave = (
    <View style={styles.confirm}>
      <Text style={styles.title}>Leave this gathering?</Text>
      <Text style={styles.body}>{leaveText}</Text>
      <View style={styles.row}>
        <Pressable disabled={busy} onPress={() => answer("declined")} style={styles.danger}>
          <Text style={styles.goText}>Confirm & opt out</Text>
        </Pressable>
        <Pressable onPress={() => setLeaving(false)} style={styles.ghost}><Text style={styles.ghostText}>Keep my seat</Text></Pressable>
      </View>
    </View>
  );

  const asking = mine === "pending" && !changing;
  return (
    <View style={[styles.card, asking && styles.asking]}>
      {asking ? (
        <>
          <Text style={styles.kicker}>ARE YOU IN?</Text>
          <Text style={styles.title}>
            {when ? `${when}${place ? ` at ${place}` : ""}: does it work for you?` : "Are you in for this plan?"}
          </Text>
          {leaving ? confirmLeave : (
            <View style={styles.row}>
              <Pressable disabled={busy} onPress={() => answer("accepted")} style={styles.go}><Text style={styles.goText}>Works for me</Text></Pressable>
              <Pressable disabled={busy} onPress={() => setLeaving(true)} style={styles.ghost}><Text style={styles.ghostText}>Can't make it</Text></Pressable>
              {!!onSuggest && <Pressable onPress={onSuggest} style={styles.ghost}><Text style={styles.ghostText}>Suggest a change</Text></Pressable>}
            </View>
          )}
        </>
      ) : (
        <>
          <View style={styles.line}>
            <Text style={styles.body}>
              {compact ? (mine === "accepted" ? "It works for you" : mine === "declined" ? "You can't make it" : "You're not sure yet")
                : <>Your answer: <Text style={styles.strong}>{STATUS[mine]}</Text></>}
            </Text>
            {!changing && (
              <Pressable onPress={() => setChanging(true)}><Text style={styles.link}>Change</Text></Pressable>
            )}
          </View>
          {changing && (leaving ? confirmLeave : (
            <>
              {choices}
              <Pressable onPress={() => setChanging(false)}><Text style={styles.link}>Keep my answer</Text></Pressable>
            </>
          ))}
        </>
      )}
      <Text style={styles.sub}>{whoIsIn(plan)}</Text>
      {!!error && <Text style={styles.err}>{error}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14, gap: 6 },
  asking: { borderWidth: 2, borderColor: COLORS.amber },
  kicker: { fontFamily: FONT.bold, fontSize: 10.5, color: COLORS.amber, letterSpacing: 1.2 },
  title: { fontFamily: FONT.semibold, fontSize: 15, lineHeight: 21, color: COLORS.text },
  body: { fontFamily: FONT.regular, fontSize: 14, lineHeight: 20, color: COLORS.text },
  strong: { fontFamily: FONT.semibold },
  sub: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.muted },
  err: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.primary },
  line: { flexDirection: "row", alignItems: "center", gap: 10, flexWrap: "wrap" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center", marginTop: 4 },
  confirm: { gap: 6 },
  go: { paddingHorizontal: 16, paddingVertical: 9, borderRadius: 999, backgroundColor: COLORS.good },
  danger: { paddingHorizontal: 16, paddingVertical: 9, borderRadius: 999, backgroundColor: COLORS.primary },
  goText: { fontFamily: FONT.bold, fontSize: 13, color: "#fff" },
  ghost: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  ghostText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.muted },
  link: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary },
});
