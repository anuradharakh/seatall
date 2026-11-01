import React, { useState } from "react";
import { View, Text, Pressable, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { castVote } from "../services/chatApi";
import { PlanView, VoteSummary } from "../types";
import { CheckIcon } from "./Icons";

// The plan's places with their votes, and a Vote button on each (POST /api/plans/{id}/votes: one vote per person,
// voting for another place moves it). Used by the chat's newest vote card and by the plan screen.

const OPEN = ["draft", "planning", "ready_to_book"];

/** Whether this person can vote now: in the plan, hasn't declined, and the plan isn't booked, cancelled or over. */
export const canVote = (plan: PlanView) =>
  OPEN.includes(plan.status) && !plan.is_past && plan.my_rsvp != null && plan.my_rsvp !== "declined";

export function VotePanel({ userId, votes, plan, onChanged }: {
  userId: string;
  votes: VoteSummary;          // the counts to show (the live plan's, or a chat card's when the plan can't be read)
  plan?: PlanView | null;      // the live plan: needed for the buttons (your vote, whether you can still vote)
  onChanged?: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const voting = !!plan && canVote(plan);
  const leaders = votes.options.filter((o) => votes.leading_option_ids.includes(o.option_id));

  const vote = async (optionId: string) => {
    if (!plan) return;
    setBusy(optionId); setError(null);
    try { await castVote(userId, plan.id, optionId); onChanged?.(); }
    catch (e: any) { setError(e.message); }
    setBusy(null);
  };

  return (
    <View style={styles.card}>
      <Text style={styles.kicker}>{votes.all_voted ? "EVERYONE HAS VOTED" : `${votes.voted} OF ${votes.eligible} VOTED`}</Text>
      <Text style={styles.lead}>
        {leaders.length ? `Most popular: ${leaders.map((o) => o.name).join(" & ")}` : "No votes yet"}
      </Text>
      {/* while voting is open: the top 5 (like the options card) plus any place with votes, so a place nobody
          picked yet can be voted for without listing every place earlier searches found */}
      {votes.options.filter((o, i) => o.votes > 0 || (voting && i < 5)).map((o) => {
        const mine = plan?.my_vote === o.option_id;
        const dropped = !!plan?.options?.find((p) => p.id === o.option_id)?.venue_cancelled_at;
        return (
          <View key={o.option_id} style={styles.row}>
            <View style={styles.nameBox}>
              <Text style={styles.name} numberOfLines={1}>{o.name}</Text>
              {dropped && <Text style={styles.flag} numberOfLines={1}>cancelled by the restaurant</Text>}
            </View>
            <View style={styles.track}>
              <View style={[styles.bar, { width: `${votes.eligible ? Math.min(100, (o.votes / votes.eligible) * 100) : 0}%` }]} />
            </View>
            <Text style={styles.num}>{o.votes}</Text>
            {voting && (
              <Pressable disabled={!!busy || mine} onPress={() => vote(o.option_id)} style={[styles.btn, mine && styles.btnOn]}
                accessibilityLabel={mine ? `Your vote: ${o.name}` : `Vote for ${o.name}`}>
                {mine && <CheckIcon color="#fff" size={11} />}
                <Text style={[styles.btnText, mine && { color: "#fff" }]}>{mine ? "Your vote" : "Vote"}</Text>
              </Pressable>
            )}
          </View>
        );
      })}
      {voting && !!plan?.my_vote && <Text style={styles.sub}>Tap another place to move your vote.</Text>}
      {!!error && <Text style={styles.err}>{error}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14 },
  kicker: { fontFamily: FONT.bold, fontSize: 10.5, color: COLORS.primary, letterSpacing: 1.2 },
  lead: { fontFamily: FONT.display, fontSize: 18, color: COLORS.text, marginTop: 4, marginBottom: 8 },
  row: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 6 },
  nameBox: { width: 110 },
  name: { fontFamily: FONT.medium, fontSize: 12.5, color: COLORS.inkSoft },
  flag: { fontFamily: FONT.regular, fontSize: 10.5, color: COLORS.primary },
  track: { flex: 1, height: 8, borderRadius: 4, backgroundColor: COLORS.sand, overflow: "hidden" },
  bar: { height: 8, backgroundColor: COLORS.primary, borderRadius: 4 },
  num: { width: 18, textAlign: "right", fontFamily: FONT.semibold, fontSize: 12.5, color: COLORS.text },
  btn: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 12, paddingVertical: 5, borderRadius: 999, borderWidth: 1, borderColor: COLORS.primary },
  btnOn: { backgroundColor: COLORS.primary },
  btnText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.primary },
  sub: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted, marginTop: 8 },
  err: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.primary, marginTop: 6 },
});
