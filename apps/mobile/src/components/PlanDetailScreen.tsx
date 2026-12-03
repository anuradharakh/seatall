import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, Linking, ActivityIndicator, StyleSheet } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { cancelPlan, getPlan, handOffPlan, remindToVote } from "../services/chatApi";
import { PlanSummary, PlanView, User } from "../types";
import { BookPanel, BookingBanner } from "./BookPanel";
import { RsvpPanel, canAnswer } from "./RsvpPanel";
import { SuggestionsPanel, canSuggest } from "./SuggestionsPanel";
import { PlacesCarousel } from "./VotePanel";
import { linkLabel } from "./EventCard";
import { RecapSection } from "./RecapCard";
import { VenuePhoto } from "./VenuePhoto";
import { PlanCover } from "./PlanCover";
import { Avatar, Body, Button, Caption, Card, ComingSoon, IconButton, Sheet, toneFor } from "./ui";

// Plan details (the v2 design handoff, screen 8). Read from GET /api/plans/{id}; every action calls an existing
// endpoint and nothing here talks to the agent. The organizer sees "Ready to book" under today's rule (at least one
// vote and the top choice, decision D2; book_option_ids already applies it); guests answer and suggest. A booked plan
// shows its confirmation (and, on the day, the day-of card); a table the restaurant cancelled shows a banner. A plan
// whose day has gone by is a record (PastPlan): a photo card, what people said, the booking in grey, Plan it again.

type Props = {
  user: User;
  summary: PlanSummary;
  onBack: () => void;
  onOpenChat: (plan: PlanSummary) => void;
  onSuggest: () => void;                              // the change menu
  onSuggestStep?: (step: "time" | "place") => void;   // straight to the time or place picker
  onMoveTime: () => void;                             // the organizer's "Change the time"
  onInviteMore?: () => void;                          // opens the chat with "@SeatAll add " typed
  onSay?: (text: string) => void;                      // the day-of card: the plan's chat with this typed in, not sent
  onPlanAgain?: (plan: PlanSummary) => Promise<void>;  // a past plan's "Plan it again" (SeatAll offers it in a chat)
};

const STATUS: Record<string, [string, string]> = {     // the guest's line: label, glyph
  accepted: ["Works", "✓"], pending: ["Pending", "◷"], declined: ["Can't make it", "×"],
};

// the day-of card (readiness plan C13): only on the plan's own day, in the plan's time zone
const dayKey = (d: Date, tz?: string) => d.toLocaleDateString("en-CA", { timeZone: tz });
const isToday = (iso?: string | null, tz?: string) => !!iso && dayKey(new Date(iso), tz) === dayKey(new Date(), tz);
const fmtTime = (iso?: string | null, tz?: string) =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", timeZone: tz }) : "";
const fmtWhen = (iso?: string | null, tz?: string) =>
  iso ? new Date(iso).toLocaleString([], { weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz }) : null;

export default function PlanDetailScreen({ user, summary, onBack, onOpenChat, onSuggest, onSuggestStep, onMoveTime, onInviteMore, onSay, onPlanAgain }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<"cancel" | null>(null);
  const [handingOff, setHandingOff] = useState(false);

  const refresh = useCallback(() => {
    getPlan(user.user_id, summary.id).then((p) => { setPlan(p); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id, summary.id]);
  // also on coming back from Suggest a change / Change the time
  useFocusEffect(useCallback(() => { refresh(); }, [refresh]));

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); setConfirming(null); setHandingOff(false); refresh(); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  if (!plan) {
    return (
      <View style={s.center}>
        {error ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={refresh} />
          </Card>
        ) : <ActivityIndicator color={colors.brandPrimary} />}
      </View>
    );
  }

  const isOrganizer = plan.organizer_id === user.user_id;
  const people = plan.participants ?? [];
  const accepted = people.filter((p) => p.response_status === "accepted").length;
  const goingNames = people.filter((p) => p.response_status === "accepted").map((p) => p.name).filter(Boolean) as string[];
  const booking = (plan.bookings ?? []).find((b) => b.status === "held" || b.status === "confirmed");
  // the plan's place (2026-11-02): the booked one, else the chosen one, else the vote leader (ties: the higher-ranked,
  // which leading_option_ids lists first), else none yet; never just the first-ranked one
  const leader = plan.votes.voted > 0 ? plan.votes.leading_option_ids[0] : undefined;
  const placeId = booking?.option_id ?? plan.selected_option_id ?? leader;
  const place = plan.options?.find((o) => o.id === placeId);
  const leaderVotes = leader ? plan.votes.options.find((o) => o.option_id === leader)?.votes ?? 0 : 0;
  const placeSub = !booking && !plan.selected_option_id && place ? `Top pick · ${leaderVotes} ${leaderVotes === 1 ? "vote" : "votes"}` : null;
  const isEvent = place?.kind === "event";      // an event picked from search_events: tickets at its link, never booked here
  const onlyEvents = (plan.options ?? []).length > 0 && (plan.options ?? []).every((o) => o.kind === "event");
  const when = fmtWhen(booking?.start_at ?? plan.start_at, plan.timezone);
  const past = !!plan.is_past;
  const cancelled = plan.status === "cancelled";
  const closed = cancelled || plan.status === "completed" || past;
  // the newest booking, when it was cancelled and the plan carries on (QA B-01, B-02)
  const lastBooking = (plan.bookings ?? [])[(plan.bookings ?? []).length - 1];
  const dropped = !booking && !closed && lastBooking?.status === "cancelled" ? lastBooking : null;
  const droppedName = plan.options?.find((o) => o.id === dropped?.option_id)?.name ?? "The restaurant";
  const policy = booking?.cancellation_policy;
  const freeUntil = fmtWhen(policy?.free_cancellation_until, plan.timezone);
  const title = summary.name || summary.title || "Your plan";            // never a place being voted on
  const organizer = people.find((p) => p.is_organizer)?.name ?? "The organizer";
  const answering = canAnswer(plan, user.user_id);
  const guestCanSuggest = canSuggest(plan, user.user_id);
  const kicker = plan.status === "booked" && !past ? "Booked plan" : cancelled ? "Cancelled" : past ? "Past plan" : "Upcoming plan";
  // the organizer's "Ready to book" head (today's rule: book_option_ids is what can be booked now)
  const hasOptions = (plan.options?.length ?? 0) > 0;
  const showReady = isOrganizer && !booking && !closed && hasOptions;
  const tie = plan.book_option_ids.length > 1;
  const handOffTo = people.filter((p) => !p.is_organizer && p.user_id && p.response_status === "accepted");

  if (past && !cancelled) {
    return <PastPlan user={user} plan={plan} summary={summary} title={title} organizer={organizer} onBack={onBack}
      onOpenChat={onOpenChat} onPlanAgain={onPlanAgain} />;
  }

  const cancelBox = (
    <Card style={s.confirm}>
      <Body style={s.body}>
        Cancel the whole plan{booking ? " and its booking" : ""}? Everyone is told. It moves out of your plans but stays in the history.
      </Body>
      <View style={s.rowGap}>
        <Button title="Yes, cancel the plan" variant="danger" small loading={busy}
          onPress={() => act(() => cancelPlan(user.user_id, plan.id, !!booking, plan.version))} />
        <Button title="Keep it" variant="outline" small onPress={() => setConfirming(null)} />
      </View>
    </Card>
  );

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <View style={s.top}>
        <IconButton icon="arrow-left" onPress={onBack} testID="plan-back" />
        <Text style={s.topTitle}>Plan details</Text>
        <View style={{ width: 40 }} />
      </View>

      {showReady ? (
        <View style={s.readyHead} testID="plan-ready-head">
          <Text style={[s.readyPill, plan.book_option_ids.length ? s.readyPillOn : null]}>
            {plan.votes.voted} of {plan.votes.eligible} voted
          </Text>
          <Text style={s.readyTitle}>{!plan.book_option_ids.length ? "Almost there" : tie ? "It's a tie" : "Ready to book"}</Text>
          <Text style={s.readyBody}>
            {!plan.book_option_ids.length ? "Booking opens once someone votes for a place."
              : tie ? "The top places are tied. Book any of them, or vote to break it."
                : `${plan.options?.find((o) => o.id === plan.book_option_ids[0])?.name ?? "The top place"} is the top choice. Book now or wait for the others.`}
          </Text>
        </View>
      ) : (
        <View style={{ gap: spacing.sm }}>
          <Text style={[s.kicker, cancelled && { color: colors.muted }]}>{kicker}</Text>
          <Text style={s.title}>{title}</Text>
          {!cancelled && (
            <View style={s.confirmedPill}>
              <Feather name="users" size={15} color={colors.bodyWarm} />
              <Text style={s.confirmedText}>{accepted} of {people.length} {people.length === 1 ? "person" : "people"} confirmed</Text>
            </View>
          )}
        </View>
      )}

      {cancelled && (
        <Card style={s.cancelledCard}>
          <Body style={s.body}>
            {organizer} cancelled this plan{plan.cancelled_at ? ` on ${fmtWhen(plan.cancelled_at, plan.timezone)}` : ""}. Everyone in it was told.
          </Body>
        </Card>
      )}

      {/* time and place */}
      <View style={s.facts}>
        <View style={s.fact}>
          <View style={s.factIcon}><Feather name="calendar" size={22} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1 }}>
            <Text style={s.factLabel}>Time</Text>
            <Text style={s.factText}>{when ?? "Not set yet"}</Text>
            {!!booking && <Text style={s.factSub}>Your table's time</Text>}
          </View>
        </View>
        <View style={s.factDivider} />
        <View style={s.fact}>
          <View style={s.factIcon}><Feather name={isEvent ? "star" : "map-pin"} size={22} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1 }}>
            <Text style={s.factLabel}>{isEvent ? "Event" : "Place"}</Text>
            <Text style={s.factText}>{place?.name ?? "Not chosen yet"}</Text>
            {!!placeSub && <Text style={s.factSub}>{placeSub}</Text>}
            {!place && (plan.options?.length ?? 0) > 0 && <Text style={s.factSub}>{plan.options!.length} places to vote on</Text>}
            {isEvent ? (!!(place?.venue || place?.price) && <Text style={s.factSub}>{[place?.venue, place?.price].filter(Boolean).join(" · ")}</Text>)
              : !!place?.area && <Text style={s.factSub}>{place.area}</Text>}
            {isEvent && !!place?.link && (
              <Pressable onPress={() => Linking.openURL(place.link as string)} hitSlop={6} testID="event-tickets">
                <Text style={s.link}>{linkLabel(place?.price === "Free", place?.price)}</Text>
              </Pressable>
            )}
            {isEvent && place?.confirmed === false && <Text style={s.factSub}>Seen only in a post: check the link before you go.</Text>}
            {!!place && (
              <Pressable onPress={() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${isEvent ? place.venue ?? place.name : place.name} ${isEvent ? "Chicago" : place.area ?? "Chicago"}`)}`)} hitSlop={6}>
                <Text style={s.link}>Open in Maps</Text>
              </Pressable>
            )}
          </View>
          {!!place && <View style={s.thumb}><VenuePhoto placeId={place.place_id} width={200} /></View>}
        </View>
      </View>

      {!!booking && (
        <>
          <BookingBanner userId={user.user_id} planId={plan.id} venueName={place?.name ?? "Your table"} when={when ?? ""}
            code={booking.confirmation_number} isOrganizer={isOrganizer && !past} onChanged={refresh}
            calendarUrl={plan.add_to_calendar?.google_url} partyLine={`Table for ${booking.party_size} · under ${organizer}`}
            mapsQuery={place ? `${place.name} ${place.area ?? "Chicago"}` : undefined}
            policyLine={policy ? `Free to cancel ${freeUntil ? `until ${freeUntil}` : `up to ${policy.free_cancellation_hours} hours before`}, then a $${(policy.fee_cents / 100).toFixed(0)} fee.` : "Free to cancel anytime."} />
          {!past && isToday(booking.start_at, plan.timezone) && (
            <View style={s.dayOf} testID="plan-day-of">
              <Text style={s.factLabel}>Today</Text>
              <Text style={s.dayOfTitle}>{fmtTime(booking.start_at, plan.timezone)} at {place?.name ?? "your table"}</Text>
              <Text style={s.dayOfSub}>
                {goingNames.length ? `Going: ${goingNames.join(", ")}` : "Nobody has said yes yet."}{booking.confirmation_number ? ` · Booking ${booking.confirmation_number}` : ""}
              </Text>
              {!!onSay && (
                <View style={s.rowGap}>
                  <Pressable onPress={() => onSay("I'm here!")} style={[s.dayBtn, { backgroundColor: colors.surfaceTertiary }]} testID="plan-day-here">
                    <Text style={s.dayBtnText}>I'm here</Text>
                  </Pressable>
                  <Pressable onPress={() => onSay("Running about 15 minutes late, sorry!")} style={[s.dayBtn, { borderWidth: 1, borderColor: colors.border }]} testID="plan-day-late">
                    <Text style={s.dayBtnText}>Running late</Text>
                  </Pressable>
                </View>
              )}
            </View>
          )}
        </>
      )}

      {!!booking && !closed && <RecapSection user={user} planId={plan.id} kind="preview" />}

      {!!dropped && (
        <View style={s.dropped}>
          <Text style={[s.factLabel, { color: colors.warning }]}>
            Booking cancelled{dropped.cancelled_reason === "by_venue" ? " by the restaurant" : ""}
          </Text>
          <Body style={s.body}>
            {droppedName}'s table ({fmtWhen(dropped.start_at, plan.timezone)}) was cancelled. The plan is still on:
            {isOrganizer ? " ask @SeatAll in the chat for another table, or cancel the whole plan." : ` ${organizer} can book again.`}
          </Body>
          <View style={s.rowGap}>
            <Pressable onPress={() => onOpenChat(summary)} style={s.amberBtn}><Text style={s.amberBtnText}>See alternatives</Text></Pressable>
          </View>
        </View>
      )}

      {answering && <RsvpPanel userId={user.user_id} plan={plan} onChanged={refresh} />}

      {!closed && <SuggestionsPanel userId={user.user_id} plan={plan} isOrganizer={isOrganizer} onChanged={refresh} />}

      {!booking && !cancelled && hasOptions && (
        <View style={{ gap: spacing.md }}>
          <View style={s.sectionHead}>
            <Text style={s.section}>{onlyEvents ? "Events" : "Places"}</Text>
            <Text style={[s.sectionRight, plan.votes.all_voted && { color: colors.success }]}>
              {plan.votes.voted} of {plan.votes.eligible} voted
            </Text>
          </View>
          {tie && isOrganizer && <Text style={s.tieNote}>It's a tie: your vote decides.</Text>}
          <PlacesCarousel userId={user.user_id} plan={plan} onChanged={refresh} />
        </View>
      )}

      <View style={{ gap: spacing.md }}>
        <View style={s.sectionHead}>
          <Text style={s.section}>Guests</Text>
          {isOrganizer && !closed && !!onInviteMore && (
            <Pressable onPress={onInviteMore} hitSlop={8} testID="plan-invite-more"><Text style={s.invite}>Invite more</Text></Pressable>
          )}
        </View>
        {people.map((p, i) => {
          const [label, glyph] = STATUS[p.response_status] ?? STATUS.pending;
          const declined = p.response_status === "declined";
          return (
            <View key={`${p.user_id ?? p.name}-${i}`} style={[s.guest, declined && { opacity: 0.6 }]}>
              <Avatar name={p.name ?? undefined} tone={toneFor(p.name)} size={52} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.guestName} numberOfLines={1}>{p.name ?? "Someone"}{p.user_id === user.user_id ? " (you)" : ""}</Text>
                <Text style={s.guestSub}>{p.is_organizer ? "Host" : p.is_guest ? "Guest" : "Invited"}</Text>
              </View>
              {!cancelled && (
                <View style={s.guestStatus}>
                  <View style={[s.glyph, p.response_status === "accepted" ? s.glyphOk : declined ? s.glyphNo : s.glyphWait]}>
                    <Text style={[s.glyphText, p.response_status === "accepted" && { color: "#FFFFFF" }]}>{glyph}</Text>
                  </View>
                  <Text style={[s.guestLabel, p.response_status === "accepted" ? { color: colors.success } : declined ? { color: colors.muted } : { color: colors.warning }]}>{label}</Text>
                </View>
              )}
            </View>
          );
        })}
      </View>

      {!!error && <Text style={s.err}>{error}</Text>}

      <View style={s.actions}>
        {showReady && <ReadyToBookActions plan={plan} userId={user.user_id} onChanged={refresh} />}
        {guestCanSuggest && (
          <>
            <Pressable onPress={() => (onSuggestStep ? onSuggestStep("time") : onSuggest())} style={s.softBtn} testID="plan-suggest-time">
              <Feather name="clock" size={17} color={colors.clayInk} /><Text style={s.softBtnText}>Suggest new time</Text>
            </Pressable>
            <Pressable onPress={() => (onSuggestStep ? onSuggestStep("place") : onSuggest())} style={s.softBtn} testID="plan-suggest-place">
              <Feather name="map-pin" size={17} color={colors.clayInk} /><Text style={s.softBtnText}>Suggest new place</Text>
            </Pressable>
            <Pressable onPress={onSuggest} hitSlop={6} style={{ alignSelf: "center" }} testID="plan-suggest-change"><Text style={s.link}>Something else</Text></Pressable>
          </>
        )}
        <Pressable onPress={() => onOpenChat(summary)} style={s.outlineBtn} testID="plan-open-chat">
          <Text style={s.outlineBtnText}>{plan.group_id ? "Open the group chat" : "Open the chat"}</Text>
        </Pressable>
        {!closed && isOrganizer && confirming !== "cancel" && (
          <View style={s.textLinks}>
            {plan.status !== "booked" && <Pressable onPress={onMoveTime} hitSlop={6} testID="plan-change-time"><Text style={s.linkStrong}>Change the time</Text></Pressable>}
            {handOffTo.length > 0 && <Pressable onPress={() => setHandingOff(true)} hitSlop={6} testID="plan-hand-off"><Text style={s.linkStrong}>Hand off plan</Text></Pressable>}
            <Pressable onPress={() => setConfirming("cancel")} hitSlop={6} testID="plan-cancel"><Text style={s.linkMuted}>Cancel plan</Text></Pressable>
          </View>
        )}
        {!closed && isOrganizer && (
          <Caption style={{ textAlign: "center" }}>You're organizing this plan. To leave it, hand it to someone who has said yes.</Caption>
        )}
        {confirming === "cancel" && cancelBox}
        {closed && <Caption style={{ textAlign: "center" }}>{cancelled ? "This plan is cancelled." : past ? "This plan has passed." : "This plan is done."}</Caption>}
      </View>

      <Sheet visible={handingOff} onClose={() => setHandingOff(false)} title="Hand off this plan" testID="plan-hand-off-sheet">
        <Body muted style={{ marginBottom: spacing.md }}>
          They become the organizer, the only one who can book, move or cancel it. Only people who said yes can take it.
        </Body>
        <View style={{ gap: spacing.sm }}>
          {handOffTo.map((p) => (
            <Pressable key={p.user_id!} disabled={busy} onPress={() => act(() => handOffPlan(user.user_id, plan.id, p.user_id!, plan.version))}
              style={s.handRow} testID={`plan-hand-to-${p.user_id}`}>
              <Avatar name={p.name ?? undefined} tone={toneFor(p.name)} size={36} />
              <Text style={[s.guestName, { flex: 1, fontSize: 15 }]}>Hand to {p.name}</Text>
              <Feather name="arrow-right" size={16} color={colors.brandPrimary} />
            </Pressable>
          ))}
        </View>
        {!!error && <Text style={[s.err, { marginTop: spacing.sm }]}>{error}</Text>}
      </Sheet>
    </ScrollView>
  );
}

// What people said, on a past plan: never who went (we don't know), and nothing still waiting (2026-11-03)
const SAID: Record<string, [string, string]> = {
  accepted: ["Said yes", "✓"], declined: ["Couldn't make it", "×"], pending: ["Didn't answer", "–"],
};
const fmtDay = (iso?: string | null, tz?: string, long = false) =>
  iso ? new Date(iso).toLocaleDateString([], { weekday: long ? "long" : "short", month: "short", day: "numeric", timeZone: tz }) : null;

/** A plan whose day has gone by (plans.is_past; its status in the database is left as it was). The same photo card as
 * Group info's "Past nights": the place's photo, the plan's name, "Thu, Oct 15 · Aba · 2 said yes" and the grey line
 * "This plan was on …" (", it was never booked" when nobody booked or picked a place: then the places people voted on,
 * read-only). Time and place in the past tense with the Maps link; the booking in grey with its code, never Directions
 * or a cancellation window. Plan it again (SeatAll offers it in a chat; nothing is booked) and Open the chat. */
function PastPlan({ user, plan, summary, title, organizer, onBack, onOpenChat, onPlanAgain }: {
  user: User; plan: PlanView; summary: PlanSummary; title: string; organizer: string; onBack: () => void;
  onOpenChat: (plan: PlanSummary) => void; onPlanAgain?: (plan: PlanSummary) => Promise<void>;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const people = plan.participants ?? [];
  const saidYes = people.filter((p) => p.response_status === "accepted").length;
  const booking = (plan.bookings ?? []).find((b) => b.status === "confirmed");
  const placeId = booking?.option_id ?? plan.selected_option_id;       // settled: booked, or a place picked
  const place = plan.options?.find((o) => o.id === placeId);
  const isEvent = place?.kind === "event";
  const start = booking?.start_at ?? plan.start_at;
  const votesFor = (id: string) => plan.votes.options.find((o) => o.option_id === id)?.votes ?? 0;
  // TODO(how was it?): "How was it?" attaches here once we ask it; the API already learns the group's habits from a
  // plan once it's over (services/rhythm.py usual_outings, recall_memory's group_habits), so nothing to send yet.
  const again = async () => {
    if (!onPlanAgain) return;
    setBusy(true); setError(null);
    try { await onPlanAgain(summary); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <View style={s.top}>
        <IconButton icon="arrow-left" onPress={onBack} testID="plan-back" />
        <Text style={s.topTitle}>Plan details</Text>
        <View style={{ width: 40 }} />
      </View>

      <View style={s.hero} testID="plan-past-hero">
        <PlanCover plan={{ outing: summary.outing, venue_place_id: place?.place_id ?? (placeId ? summary.venue_place_id : null) }} width={900} />
        <LinearGradient colors={["rgba(28,21,18,0.05)", "rgba(28,21,18,0.9)"]} locations={[0.2, 1]} style={StyleSheet.absoluteFill} />
        <Text style={s.heroWas} testID="plan-past-line">
          This plan was on {fmtDay(start, plan.timezone, true) ?? "a day that has passed"}{place ? "" : " · it was never booked"}
        </Text>
        <View style={s.heroFoot}>
          <Text style={s.heroTitle} numberOfLines={2}>{title}</Text>
          <Text style={s.heroMeta} numberOfLines={1}>
            {[fmtDay(start, plan.timezone), place?.name, `${saidYes} said yes`].filter(Boolean).join(" · ")}
          </Text>
        </View>
      </View>

      <View style={s.facts}>
        <View style={s.fact}>
          <View style={s.factIcon}><Feather name="calendar" size={22} color={colors.muted} /></View>
          <View style={{ flex: 1 }}>
            <Text style={s.factLabel}>Time</Text>
            <Text style={s.factText}>{fmtWhen(start, plan.timezone) ?? "No time was set"}</Text>
            <Text style={s.factSub}>{booking ? "When your table was" : "When it was planned for"}</Text>
          </View>
        </View>
        {!!place && (
          <>
            <View style={s.factDivider} />
            <View style={s.fact}>
              <View style={s.factIcon}><Feather name={isEvent ? "star" : "map-pin"} size={22} color={colors.muted} /></View>
              <View style={{ flex: 1 }}>
                <Text style={s.factLabel}>{isEvent ? "Event" : "Place"}</Text>
                <Text style={s.factText}>{place.name}</Text>
                <Text style={s.factSub}>{booking ? "Where your table was" : isEvent ? "The event you picked" : "The place you picked"}</Text>
                <Pressable onPress={() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${isEvent ? place.venue ?? place.name : place.name} ${isEvent ? "Chicago" : place.area ?? "Chicago"}`)}`)}
                  hitSlop={10} testID="plan-past-maps">
                  <Text style={s.link}>Open in Maps</Text>
                </Pressable>
              </View>
              <View style={s.thumb}><VenuePhoto placeId={place.place_id} width={200} /></View>
            </View>
          </>
        )}
      </View>

      {!!booking && (
        <BookingBanner past userId={user.user_id} planId={plan.id} venueName={place?.name ?? "Your table"}
          when={fmtWhen(booking.start_at, plan.timezone) ?? ""} code={booking.confirmation_number} isOrganizer={false}
          onChanged={() => {}} partyLine={`Table for ${booking.party_size} · under ${organizer}`} />
      )}

      {!place && (plan.options?.length ?? 0) > 0 && (
        <View style={{ gap: spacing.md }} testID="plan-past-places">
          <View style={s.sectionHead}>
            <Text style={s.section}>Places you looked at</Text>
            <Text style={s.sectionRight}>{plan.votes.voted} of {plan.votes.eligible} voted</Text>
          </View>
          {plan.options!.map((o) => (
            <View key={o.id} style={s.guest}>
              <View style={s.placeThumb}><VenuePhoto placeId={o.place_id} width={120} /></View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.guestName} numberOfLines={1}>{o.name}</Text>
                {!!o.area && <Text style={s.guestSub} numberOfLines={1}>{o.area}</Text>}
              </View>
              <Text style={s.pastVotes}>{votesFor(o.id) ? `${votesFor(o.id)} ${votesFor(o.id) === 1 ? "vote" : "votes"}` : "No votes"}</Text>
            </View>
          ))}
        </View>
      )}

      <RecapSection user={user} planId={plan.id} kind="recap" />

      <View style={{ gap: spacing.md }}>
        <Text style={s.section}>Guests</Text>
        {people.map((p, i) => {
          const [label, glyph] = SAID[p.response_status] ?? SAID.pending;
          const yes = p.response_status === "accepted";
          return (
            <View key={`${p.user_id ?? p.name}-${i}`} style={s.guest} testID={`plan-past-guest-${i}`}>
              <Avatar name={p.name ?? undefined} tone={toneFor(p.name)} size={52} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.guestName} numberOfLines={1}>{p.name ?? "Someone"}{p.user_id === user.user_id ? " (you)" : ""}</Text>
                <Text style={s.guestSub}>{p.is_organizer ? "Host" : p.is_guest ? "Guest" : "Invited"}</Text>
              </View>
              <View style={s.guestStatus}>
                <View style={[s.glyph, yes ? s.glyphOk : s.glyphNo]}>
                  <Text style={[s.glyphText, yes && { color: "#FFFFFF" }]}>{glyph}</Text>
                </View>
                <Text style={[s.guestLabel, { color: yes ? colors.success : colors.muted }]}>{label}</Text>
              </View>
            </View>
          );
        })}
      </View>

      <View style={s.actions}>
        {!!onPlanAgain && (
          <Pressable onPress={again} disabled={busy} style={({ pressed }) => [s.bookBtn, (pressed || busy) && { backgroundColor: colors.brandSecondary }]}
            testID="plan-again" accessibilityLabel="Plan it again: SeatAll offers it in the chat">
            {busy ? <ActivityIndicator color="#FFFFFF" /> : <Feather name="repeat" size={18} color="#FFFFFF" />}
            <Text style={s.bookBtnText}>Plan it again</Text>
          </Pressable>
        )}
        {!!error && <Text style={[s.err, { textAlign: "center" }]}>{error}</Text>}
        <Pressable onPress={() => onOpenChat(summary)} style={s.outlineBtn} testID="plan-open-chat">
          <Text style={s.outlineBtnText}>{plan.group_id ? "Open the group chat" : "Open the chat"}</Text>
        </Pressable>
      </View>
    </ScrollView>
  );
}

/** The organizer's Book and Remind (v2: a big Book button per bookable place, "Wait for others · remind"). Book opens
 * the same preview-then-confirm panel as the chat; Remind only while votes are missing, at most once an hour. */
function ReadyToBookActions({ plan, userId, onChanged }: { plan: PlanView; userId: string; onChanged: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [booking, setBooking] = useState<{ optionId: string; name: string } | null>(null);
  const [reminder, setReminder] = useState<string | null>(null);
  useEffect(() => setReminder(null), [plan.version, plan.votes.voted]);     // a new time or a new vote: a new round
  // the size that will be booked: the plan's party size, else everyone who hasn't declined (the book preview uses it)
  const party = plan.party_size ?? (plan.participants ?? []).filter((p) => p.response_status !== "declined").length;
  const bookable = plan.book_option_ids.map((id) => ({ id, name: plan.options?.find((o) => o.id === id)?.name ?? "this place" }));
  // Remind only while someone else still has to vote (it never goes to the organizer); otherwise say where it stands.
  const waiting = plan.votes.waiting ?? 0;
  const showVotes = plan.votes.eligible > 1 && (plan.options?.length ?? 0) > 0;
  const remind = async () => {
    try {
      const r = await remindToVote(userId, plan.id);
      setReminder(r.reminded ? "Reminder sent ✓" : "Everyone has voted");
    } catch (e: any) { setReminder(e.message); }
  };
  return (
    <View style={{ gap: spacing.smd }}>
      {bookable.length === 0 && <Text style={s.disabledWhy}>Book opens once someone votes for a place.</Text>}
      {bookable.map((o) => (
        <Pressable key={o.id} onPress={() => setBooking({ optionId: o.id, name: o.name })} style={({ pressed }) => [s.bookBtn, pressed && { backgroundColor: colors.brandSecondary }]} testID={`plan-book-${o.id}`}>
          <Feather name="check-circle" size={18} color="#FFFFFF" />
          <Text style={s.bookBtnText}>{bookable.length > 1 ? `Book ${o.name}` : `Book for ${Math.max(party, 1)} ${party === 1 ? "person" : "people"}`}</Text>
        </Pressable>
      ))}
      {showVotes && waiting > 0 && (
        <Pressable onPress={remind} disabled={!!reminder} style={s.remindBtn} testID="plan-remind">
          <Text style={s.remindText}>{reminder ?? `Remind ${waiting} to vote`}</Text>
        </Pressable>
      )}
      {showVotes && waiting === 0 && (
        <Text style={[s.disabledWhy, plan.votes.all_voted && { color: colors.success }]} testID="plan-all-voted">
          {plan.votes.all_voted ? "Everyone has voted ✓" : "Everyone else has voted. Your vote is the last one."}
        </Text>
      )}
      {!!booking && (
        <BookPanel key={booking.optionId} userId={userId} planId={plan.id} optionId={booking.optionId} venueName={booking.name}
          placeId={plan.options?.find((o) => o.id === booking.optionId)?.place_id} organizerName={plan.participants?.find((p) => p.is_organizer)?.name ?? undefined}
          onClose={() => setBooking(null)} onDone={onChanged} />
      )}
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xlg, maxWidth: 760, width: "100%", alignSelf: "center" },
  center: { flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.xl },
  top: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  hero: { height: 280, borderRadius: 24, overflow: "hidden", backgroundColor: colors.surfaceInverse, justifyContent: "space-between", padding: spacing.lg },
  heroWas: { alignSelf: "flex-start", maxWidth: "100%", overflow: "hidden", borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: 6, backgroundColor: "rgba(246,243,242,0.92)", fontFamily: fonts.semibold, fontSize: 12.5, color: colors.bodyWarm },
  heroFoot: { gap: 4 },
  heroTitle: { fontFamily: fonts.display, fontSize: 36, lineHeight: 38, color: "#FFFFFF" },
  heroMeta: { fontFamily: fonts.medium, fontSize: 14, color: "rgba(255,255,255,0.85)" },
  placeThumb: { width: 52, height: 52, borderRadius: radius.md, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  pastVotes: { fontFamily: fonts.semibold, fontSize: 14, color: colors.muted },
  topTitle: { flex: 1, textAlign: "center", fontFamily: fonts.display, fontSize: 20, color: colors.brandPrimary },
  kicker: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 1.2, textTransform: "uppercase", color: colors.brandPrimary },
  title: { fontFamily: fonts.display, fontSize: 42, lineHeight: 43, color: colors.inkDeep },
  confirmedPill: { alignSelf: "flex-start", height: 40, paddingHorizontal: spacing.lg, borderRadius: radius.pill, backgroundColor: colors.soft, flexDirection: "row", alignItems: "center", gap: spacing.sm },
  confirmedText: { fontFamily: fonts.regular, fontSize: 15, color: colors.bodyWarm },
  readyHead: { alignItems: "center", gap: spacing.smd, paddingTop: 4 },
  readyPill: { height: 30, lineHeight: 30, paddingHorizontal: spacing.mdl, borderRadius: radius.pill, overflow: "hidden", backgroundColor: colors.soft, fontFamily: fonts.semibold, fontSize: 13, color: colors.bodyWarm },
  readyPillOn: { backgroundColor: colors.peachAlt, color: colors.clayInk },
  readyTitle: { fontFamily: fonts.display, fontSize: 38, lineHeight: 39, color: colors.inkDeep, textAlign: "center" },
  readyBody: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, color: colors.bodyWarm, textAlign: "center", maxWidth: 320 },
  facts: { backgroundColor: colors.soft, borderRadius: 22, padding: 18, gap: spacing.lg, borderWidth: 1, borderColor: "rgba(224,192,181,0.3)" },
  fact: { flexDirection: "row", gap: spacing.mdl, alignItems: "center" },
  factIcon: { width: 60, height: 60, borderRadius: radius.mdl, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  factLabel: { fontFamily: fonts.semibold, fontSize: 12, letterSpacing: 0.8, textTransform: "uppercase", color: colors.bodyWarm },
  factText: { fontFamily: fonts.regular, fontSize: 18, color: colors.inkDeep, marginTop: 2 },
  factSub: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.mutedCool, marginTop: 2 },
  factDivider: { height: 1, backgroundColor: colors.border },
  thumb: { width: 84, height: 84, borderRadius: radius.mdl - 2, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  link: { fontFamily: fonts.semibold, fontSize: 12.5, color: colors.brandPrimary, marginTop: 4 },
  linkStrong: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandPrimary },
  linkMuted: { fontFamily: fonts.medium, fontSize: 14, color: colors.muted },
  body: { fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  rowGap: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: spacing.sm },
  cancelledCard: { gap: 6, backgroundColor: colors.surfaceTertiary, borderWidth: 0 },
  dayOf: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: 20, padding: spacing.lg, gap: spacing.smd },
  dayOfSub: { fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19, color: colors.inkSoft },
  dayOfTitle: { fontFamily: fonts.display, fontSize: 20, lineHeight: 23, color: colors.onSurface },
  dayBtn: { flex: 1, height: 44, borderRadius: radius.sm, alignItems: "center", justifyContent: "center" },
  dayBtnText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandDeep },
  dropped: { backgroundColor: colors.warningSoft, borderRadius: 18, padding: spacing.mdl, gap: 6 },
  amberBtn: { height: 38, paddingHorizontal: spacing.mdl, borderRadius: radius.sm, backgroundColor: colors.warning, justifyContent: "center" },
  amberBtnText: { fontFamily: fonts.semibold, fontSize: 13, color: "#FFFFFF" },
  sectionHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" },
  section: { fontFamily: fonts.display, fontSize: 26, color: colors.inkDeep },
  sectionRight: { fontFamily: fonts.semibold, fontSize: 13, color: colors.muted },
  tieNote: { backgroundColor: colors.warningSoft, borderRadius: radius.md, paddingVertical: spacing.smd, paddingHorizontal: spacing.md, fontFamily: fonts.regular, fontSize: 13, color: colors.onSurface, overflow: "hidden" },
  invite: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.8, textTransform: "uppercase", color: colors.brandPrimary },
  guest: { flexDirection: "row", alignItems: "center", gap: spacing.mdl, paddingVertical: spacing.mdl, paddingHorizontal: spacing.lg, borderRadius: 18, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  guestName: { fontFamily: fonts.regular, fontSize: 17, color: colors.inkDeep },
  guestSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.mutedCool, marginTop: 1 },
  guestStatus: { flexDirection: "row", alignItems: "center", gap: 6 },
  glyph: { width: 26, height: 26, borderRadius: 13, borderWidth: 2, alignItems: "center", justifyContent: "center" },
  glyphOk: { backgroundColor: colors.success, borderColor: colors.success },
  glyphWait: { backgroundColor: colors.warningSoft, borderColor: colors.warning },
  glyphNo: { backgroundColor: colors.soft, borderColor: colors.border },
  glyphText: { fontFamily: fonts.bold, fontSize: 12, color: colors.onSurface },
  guestLabel: { fontFamily: fonts.semibold, fontSize: 15 },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  actions: { gap: spacing.smd, marginTop: 4 },
  bookBtn: { height: 56, borderRadius: radius.mdl, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  bookBtnText: { fontFamily: fonts.semibold, fontSize: 16, color: "#FFFFFF" },
  remindBtn: { height: 52, borderRadius: radius.mdl, backgroundColor: colors.border, alignItems: "center", justifyContent: "center" },
  remindText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.clayInk },
  disabledWhy: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted, textAlign: "center" },
  softBtn: { height: 52, borderRadius: radius.mdl, backgroundColor: colors.peachAlt, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  softBtnText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.clayInk },
  outlineBtn: { height: 52, borderRadius: radius.mdl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  outlineBtnText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  textLinks: { flexDirection: "row", justifyContent: "center", gap: spacing.xlg, flexWrap: "wrap", paddingVertical: spacing.sm },
  confirm: { gap: spacing.sm, backgroundColor: colors.surfaceTertiary, borderColor: colors.peachDeep },
  handRow: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md, borderRadius: radius.mdl, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
}));
