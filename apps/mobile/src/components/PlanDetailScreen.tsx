import React, { useCallback, useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, StyleSheet, Linking, ActivityIndicator } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { cancelPlan, getPlan } from "../services/chatApi";
import { PlanSummary, PlanView, User } from "../types";
import { BookingBanner } from "./BookPanel";
import { RsvpPanel, canAnswer } from "./RsvpPanel";
import { VotePanel } from "./VotePanel";
import { CalendarIcon, CheckIcon, ChevronLeftIcon, ClockIcon, PinIcon } from "./Icons";

// Plan detail (the "Plan Status" mock): when, where, who, the booking, and what you can do.
// Read from GET /api/plans/{id}; every action calls an existing endpoint. Nothing here talks to the agent.

type Props = {
  user: User;
  summary: PlanSummary;           // from Home: title, venue, the chat the plan lives in
  onBack: () => void;
  onOpenChat: (plan: PlanSummary) => void;
};

const RSVP: Record<string, { label: string; color: string }> = {
  accepted: { label: "Works", color: COLORS.good },
  pending: { label: "Pending", color: COLORS.amber },
  declined: { label: "Can't make it", color: COLORS.muted },
};

const fmtWhen = (iso?: string | null, tz?: string) =>
  iso ? new Date(iso).toLocaleString([], {
    weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz,
  }) : null;

const STATUS: Record<string, string> = {
  draft: "DRAFT", planning: "PLANNING", ready_to_book: "READY TO BOOK", booked: "BOOKED",
  completed: "DONE", cancelled: "CANCELLED",
};

export default function PlanDetailScreen({ user, summary, onBack, onOpenChat }: Props) {
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<"cancel" | null>(null);

  const refresh = useCallback(() => {
    getPlan(user.user_id, summary.id).then((p) => { setPlan(p); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id, summary.id]);
  useEffect(() => { refresh(); }, [refresh]);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); setConfirming(null); refresh(); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  if (!plan) {
    return (
      <View style={styles.center}>
        {error ? <Text style={styles.err}>{error}</Text> : <ActivityIndicator color={COLORS.primary} />}
      </View>
    );
  }

  const isOrganizer = plan.organizer_id === user.user_id;
  const people = plan.participants ?? [];
  const accepted = people.filter((p) => p.response_status === "accepted").length;
  const booking = (plan.bookings ?? []).find((b) => b.status === "held" || b.status === "confirmed");
  const placeId = booking?.option_id ?? plan.selected_option_id ?? plan.options?.[0]?.id;
  const place = plan.options?.find((o) => o.id === placeId);
  const when = fmtWhen(booking?.start_at ?? plan.start_at, plan.timezone);
  const past = !!plan.is_past;
  // a past plan is read-only: its Cancel / I'm in / Leave buttons couldn't work (Beste's Oct 15 plan)
  const cancelled = plan.status === "cancelled";
  const closed = cancelled || plan.status === "completed" || past;
  // the newest booking, when it was cancelled and the plan carries on (B-01, B-02 in the QA plan)
  const lastBooking = (plan.bookings ?? [])[(plan.bookings ?? []).length - 1];
  const dropped = !booking && !closed && lastBooking?.status === "cancelled" ? lastBooking : null;
  const droppedName = plan.options?.find((o) => o.id === dropped?.option_id)?.name ?? "the restaurant";
  const policy = booking?.cancellation_policy;
  const freeUntil = fmtWhen(policy?.free_cancellation_until, plan.timezone);

  // asked where the button was tapped: under the cancelled-booking note, or at the bottom
  const cancelBox = (
    <View style={styles.confirm}>
      <Text style={styles.body}>
        Cancel the whole plan{booking ? " and its booking" : ""}? Everyone is told. It moves out of your plans
        but stays in the history.
      </Text>
      <View style={styles.rowGap}>
        <Pressable disabled={busy} onPress={() => act(() => cancelPlan(user.user_id, plan.id, !!booking, plan.version))}
          style={styles.danger}>
          <Text style={styles.primaryText}>Yes, cancel the plan</Text>
        </Pressable>
        <Pressable onPress={() => setConfirming(null)} style={styles.soft}><Text style={styles.softText}>Keep it</Text></Pressable>
      </View>
    </View>
  );

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Pressable onPress={onBack} style={styles.back} accessibilityLabel="Back">
        <ChevronLeftIcon color={COLORS.primary} size={16} />
        <Text style={styles.backText}>Plans</Text>
      </Pressable>

      <Text style={styles.kicker}>{past ? "PAST" : STATUS[plan.status] ?? plan.status.toUpperCase()}</Text>
      <Text style={styles.title}>{summary.title || place?.name || summary.venue_name || "Your plan"}</Text>
      {cancelled ? (
        // a cancelled plan reads as cancelled: no live answers or votes (the design's status label, with the facts)
        <View style={[styles.policy, styles.cancelledCard]}>
          <Text style={[styles.label, { color: COLORS.primary }]}>CANCELLED</Text>
          <Text style={styles.body}>
            {people.find((p) => p.is_organizer)?.name ?? "The organizer"} cancelled this plan
            {plan.cancelled_at ? ` on ${fmtWhen(plan.cancelled_at, plan.timezone)}` : ""}. Everyone in it was told.
          </Text>
        </View>
      ) : (
        <View style={styles.pill}>
          <Text style={styles.pillText}>{accepted} of {people.length} {people.length === 1 ? "person" : "people"} confirmed</Text>
        </View>
      )}

      <View style={styles.card}>
        <View style={styles.row}>
          <View style={styles.iconBox}><CalendarIcon color={COLORS.primary} size={18} /></View>
          <View style={styles.flex}>
            <Text style={styles.label}>TIME</Text>
            <Text style={styles.value}>{when ?? "Not set yet"}</Text>
          </View>
        </View>
        <View style={styles.divider} />
        <View style={styles.row}>
          <View style={styles.iconBox}><PinIcon color={COLORS.primary} size={18} /></View>
          <View style={styles.flex}>
            <Text style={styles.label}>PLACE</Text>
            <Text style={styles.value}>{place?.name ?? "Not chosen yet"}</Text>
            {!!place?.area && <Text style={styles.sub}>{place.area}</Text>}
            {!!place && (
              <Pressable onPress={() => Linking.openURL(
                `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${place.name} ${place.area ?? "Chicago"}`)}`)}>
                <Text style={styles.link}>Open in Maps</Text>
              </Pressable>
            )}
          </View>
        </View>
      </View>

      {!!booking && (
        <View style={styles.section}>
          <BookingBanner userId={user.user_id} planId={plan.id} venueName={place?.name ?? "Your table"}
            when={`${when ?? ""} · party of ${booking.party_size}`} code={booking.confirmation_number}
            isOrganizer={isOrganizer && !past} onChanged={refresh} calendarUrl={plan.add_to_calendar?.google_url} />
          <View style={styles.policy}>
            <Text style={styles.label}>CANCELLATION</Text>
            {policy ? (
              <>
                <Text style={styles.body}>
                  Free to cancel{freeUntil ? ` until ${freeUntil}` : ` up to ${policy.free_cancellation_hours} hours before`}.
                </Text>
                <Text style={styles.body}>After that: ${(policy.fee_cents / 100).toFixed(0)} fee.</Text>
              </>
            ) : (
              <Text style={styles.body}>Free to cancel anytime.</Text>
            )}
          </View>
        </View>
      )}

      {!!dropped && (
        <View style={[styles.section, styles.policy]}>
          <Text style={styles.label}>BOOKING CANCELLED</Text>
          <Text style={styles.body}>
            Your table at {droppedName} ({fmtWhen(dropped.start_at, plan.timezone)}) was cancelled
            {dropped.cancelled_reason === "by_venue" ? " by the restaurant" : ""}. The plan is still on:
            {isOrganizer ? " book again from the chat, or cancel the whole plan." : ` ${people.find((p) => p.is_organizer)?.name ?? "the organizer"} can book again.`}
          </Text>
          {isOrganizer && (confirming === "cancel" ? cancelBox : (
            <Pressable onPress={() => setConfirming("cancel")} style={[styles.soft, { alignSelf: "flex-start", marginTop: 6 }]}>
              <Text style={styles.softText}>Cancel this plan</Text>
            </Pressable>
          ))}
        </View>
      )}

      {!closed && isOrganizer && (
        <Text style={[styles.sub, styles.section]}>
          You're organizing this plan. To leave it, hand it to someone else: ask @SeatAll in the chat.
        </Text>
      )}

      {canAnswer(plan, user.user_id) && (
        <View style={styles.section}><RsvpPanel userId={user.user_id} plan={plan} onChanged={refresh} /></View>
      )}

      {!booking && !cancelled && (plan.options?.length ?? 0) > 0 && (
        <>
          <Text style={styles.h2}>Places</Text>
          <View style={styles.section}><VotePanel userId={user.user_id} votes={plan.votes} plan={plan} onChanged={refresh} /></View>
        </>
      )}

      <Text style={styles.h2}>Guests</Text>
      {people.map((p, i) => {
        const s = RSVP[p.response_status] ?? RSVP.pending;
        return (
          <View key={`${p.user_id ?? p.name}-${i}`} style={styles.guest}>
            <View style={styles.flex}>
              <Text style={styles.guestName}>{p.name ?? "Someone"}{p.user_id === user.user_id ? " (you)" : ""}</Text>
              <Text style={styles.sub}>{p.is_organizer ? "Host" : p.is_guest ? "Guest" : "Invited"}</Text>
            </View>
            {!cancelled && <View style={styles.status}>
              {p.response_status === "accepted" ? <CheckIcon color={s.color} size={14} /> : <ClockIcon color={s.color} size={13} />}
              <Text style={[styles.statusText, { color: s.color }]}>{s.label}</Text>
            </View>}
          </View>
        );
      })}

      {!!error && <Text style={styles.err}>{error}</Text>}

      <View style={styles.actions}>
        <Pressable onPress={() => onOpenChat(summary)} style={styles.primary}>
          <Text style={styles.primaryText}>Open chat</Text>
        </Pressable>
        {!closed && isOrganizer && !dropped && confirming !== "cancel" && (
          <Pressable onPress={() => setConfirming("cancel")} style={styles.soft}>
            <Text style={styles.softText}>Cancel this plan</Text>
          </Pressable>
        )}
        {confirming === "cancel" && !dropped && cancelBox}
        {closed && <Text style={styles.sub}>{plan.status === "cancelled" ? "This plan is cancelled." : past ? "This plan has passed." : "This plan is done."}</Text>}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.bg },
  content: { padding: 20, paddingBottom: 40, gap: 6, maxWidth: 720, width: "100%", alignSelf: "center" },
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: COLORS.bg },
  back: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 6 },
  backText: { fontFamily: FONT.semibold, color: COLORS.primary, fontSize: 14 },
  kicker: { fontFamily: FONT.semibold, fontSize: 12, letterSpacing: 1.2, color: COLORS.primary, marginTop: 6 },
  title: { fontFamily: FONT.bold, fontSize: 30, color: COLORS.text, lineHeight: 36 },
  pill: { alignSelf: "flex-start", backgroundColor: COLORS.peach, borderRadius: 999, paddingVertical: 6, paddingHorizontal: 12, marginTop: 4 },
  pillText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.clayInk },
  card: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 16, marginTop: 14 },
  row: { flexDirection: "row", gap: 12, alignItems: "flex-start" },
  rowGap: { flexDirection: "row", gap: 8, flexWrap: "wrap" },
  flex: { flex: 1 },
  iconBox: { width: 38, height: 38, borderRadius: 10, backgroundColor: COLORS.card, alignItems: "center", justifyContent: "center" },
  divider: { height: 1, backgroundColor: COLORS.hairSoft, marginVertical: 14 },
  label: { fontFamily: FONT.semibold, fontSize: 11, letterSpacing: 1, color: COLORS.muted },
  value: { fontFamily: FONT.semibold, fontSize: 16, color: COLORS.text, marginTop: 2 },
  sub: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted, marginTop: 2 },
  link: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary, marginTop: 6 },
  section: { marginTop: 14, gap: 8 },
  cancelledCard: { marginTop: 10, borderColor: COLORS.primary },
  policy: { backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, borderRadius: 14, padding: 14, gap: 4 },
  body: { fontFamily: FONT.regular, fontSize: 14, color: COLORS.inkSoft, lineHeight: 20 },
  h2: { fontFamily: FONT.bold, fontSize: 20, color: COLORS.text, marginTop: 22, marginBottom: 4 },
  guest: { flexDirection: "row", alignItems: "center", backgroundColor: COLORS.card, borderRadius: 14, padding: 14,
    borderWidth: 1, borderColor: COLORS.hairSoft, marginTop: 6 },
  guestName: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.text },
  status: { flexDirection: "row", alignItems: "center", gap: 6 },
  statusText: { fontFamily: FONT.semibold, fontSize: 14 },
  actions: { marginTop: 20, gap: 10 },
  primary: { backgroundColor: COLORS.primary, borderRadius: 14, paddingVertical: 14, alignItems: "center", paddingHorizontal: 16 },
  primaryText: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.card },
  soft: { backgroundColor: COLORS.peach, borderRadius: 14, paddingVertical: 14, alignItems: "center", paddingHorizontal: 16 },
  softText: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.clayInk },
  danger: { backgroundColor: COLORS.primaryDark, borderRadius: 14, paddingVertical: 12, paddingHorizontal: 16, alignItems: "center" },
  confirm: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 14, padding: 14, gap: 10 },
  err: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.primaryDark },
});
