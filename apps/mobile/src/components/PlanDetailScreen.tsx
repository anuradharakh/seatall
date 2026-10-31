import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { View, Text, Pressable, ScrollView, Linking, ActivityIndicator } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { cancelPlan, getPlan, remindToVote } from "../services/chatApi";
import { PlanSummary, PlanView, User } from "../types";
import { BookPanel, BookingBanner } from "./BookPanel";
import { RsvpPanel, canAnswer } from "./RsvpPanel";
import { SuggestionsPanel, canSuggest } from "./SuggestionsPanel";
import { linkLabel } from "./EventCard";
import { VenuePhoto } from "./VenuePhoto";
import { VotePanel } from "./VotePanel";
import { Avatar, AvatarStack, Badge, Body, Button, Caption, Card, Display, IconButton, Kicker, SectionLabel, toneFor } from "./ui";

// Plan detail (the "Plan Status" mock): when, where, who, the booking, and what you can do.
// Read from GET /api/plans/{id}; every action calls an existing endpoint. Nothing here talks to the agent.
// While you still have to answer, it opens as an invitation ("Plan Invite" mock): who asked you, when, where.

type Props = {
  user: User;
  summary: PlanSummary;           // from Home: title, venue, the chat the plan lives in
  onBack: () => void;
  onOpenChat: (plan: PlanSummary) => void;
  onSuggest: () => void;          // a guest's "Suggest a change"
  onMoveTime: () => void;         // the organizer's "Change the time"
};

const RSVP: Record<string, { label: string; tone: "green" | "amber" | "sand" }> = {
  accepted: { label: "Works", tone: "green" },
  pending: { label: "Pending", tone: "amber" },
  declined: { label: "Can't make it", tone: "sand" },
};

const fmtWhen = (iso?: string | null, tz?: string) =>
  iso ? new Date(iso).toLocaleString([], {
    weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz,
  }) : null;

const STATUS: Record<string, string> = {
  draft: "DRAFT", planning: "PLANNING", ready_to_book: "READY TO BOOK", booked: "BOOKED",
  completed: "DONE", cancelled: "CANCELLED",
};
const TONE: Record<string, "green" | "amber" | "sand" | "peach"> = {
  draft: "sand", planning: "amber", ready_to_book: "amber", booked: "green", completed: "sand", cancelled: "peach",
};

export default function PlanDetailScreen({ user, summary, onBack, onOpenChat, onSuggest, onMoveTime }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<"cancel" | null>(null);

  const refresh = useCallback(() => {
    getPlan(user.user_id, summary.id).then((p) => { setPlan(p); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id, summary.id]);
  // also on coming back from Suggest a change / Change the time
  useFocusEffect(useCallback(() => { refresh(); }, [refresh]));

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); setConfirming(null); refresh(); } catch (e: any) { setError(e.message); }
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
  const booking = (plan.bookings ?? []).find((b) => b.status === "held" || b.status === "confirmed");
  const placeId = booking?.option_id ?? plan.selected_option_id ?? plan.options?.[0]?.id;
  const place = plan.options?.find((o) => o.id === placeId);
  const isEvent = place?.kind === "event";
  const onlyEvents = (plan.options ?? []).length > 0 && (plan.options ?? []).every((o) => o.kind === "event");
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
  const title = summary.title || place?.name || summary.venue_name || "Your plan";
  const organizer = people.find((p) => p.is_organizer)?.name ?? "The organizer";
  const answering = canAnswer(plan, user.user_id);
  const invited = answering && plan.my_rsvp === "pending";     // still to answer: open as an invitation
  const faces = people.map((p) => ({ name: p.name ?? "?", avatar_tone: toneFor(p.name) }));

  // asked where the button was tapped: under the cancelled-booking note, or at the bottom
  const cancelBox = (
    <Card style={s.confirm}>
      <Body style={s.body}>
        Cancel the whole plan{booking ? " and its booking" : ""}? Everyone is told. It moves out of your plans
        but stays in the history.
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
      <View style={s.topRow}>
        <IconButton icon="arrow-left" onPress={onBack} testID="plan-back" />
        <Badge label={past ? "PAST" : STATUS[plan.status] ?? plan.status.toUpperCase()} tone={past ? "sand" : TONE[plan.status] ?? "sand"} />
      </View>

      {invited ? (
        // "You're invited": who asked, when, where, who's in; the answer buttons follow right below
        <View style={s.invite}>
          <Kicker style={{ color: colors.brandPrimary }}>You're invited</Kicker>
          <Display style={s.inviteTitle}>{title}</Display>
          <Body style={s.body}>{organizer} invited you{place ? ` to ${place.name}` : ""}.</Body>
          <View style={s.inviteFacts}>
            <Fact icon="calendar" text={when ?? "Time not set yet"} />
            <Fact icon="map-pin" text={place ? `${place.name}${place.area ? ` · ${place.area}` : ""}` : "Place not chosen yet"} />
          </View>
          <View style={s.rowGap}>
            <AvatarStack people={faces} size={28} />
            <Caption>{accepted} of {people.length} confirmed</Caption>
          </View>
        </View>
      ) : (
        // the plan's hero: the place's photo (else a dark card) with the name, the place and who's in
        <View style={[s.hero, !!place?.place_id && s.heroPhoto]}>
          <VenuePhoto placeId={place?.place_id} width={1000} shade />
          <Text style={s.heroTitle}>{title}</Text>
          {place ? <Text style={s.heroSub}>{place.name}{place.area ? ` · ${place.area}` : ""}</Text> : null}
          {!cancelled && (
            <View style={[s.rowGap, { marginTop: spacing.sm }]}>
              <AvatarStack people={faces} size={26} />
              <Text style={s.heroMeta}>{accepted} of {people.length} {people.length === 1 ? "person" : "people"} confirmed</Text>
            </View>
          )}
        </View>
      )}

      {invited && <RsvpPanel userId={user.user_id} plan={plan} onChanged={refresh} />}

      {cancelled && (
        // a cancelled plan reads as cancelled: no live answers or votes (the design's status label, with the facts)
        <Card style={s.cancelledCard}>
          <Kicker style={{ color: colors.brandPrimary }}>Cancelled</Kicker>
          <Body style={s.body}>
            {organizer} cancelled this plan
            {plan.cancelled_at ? ` on ${fmtWhen(plan.cancelled_at, plan.timezone)}` : ""}. Everyone in it was told.
          </Body>
        </Card>
      )}

      {!invited && (
        <Card style={{ gap: spacing.md }}>
          <Fact icon="calendar" label="Time" text={when ?? "Not set yet"} />
          <View style={s.divider} />
          <View>
            <Fact icon={isEvent ? "calendar" : "map-pin"} label={isEvent ? "Event" : "Place"} text={place?.name ?? "Not chosen yet"}
              sub={isEvent ? [place?.venue, place?.price].filter(Boolean).join(" · ") || undefined : place?.area ?? undefined} />
            {isEvent && !!place?.link && (
              <Pressable onPress={() => Linking.openURL(place.link as string)} style={{ marginLeft: 50 }} testID="event-tickets">
                <Text style={s.link}>{linkLabel(place?.price === "Free", place?.price)}</Text>
              </Pressable>
            )}
            {isEvent && place?.confirmed === false && (
              <Caption style={{ marginLeft: 50 }}>Seen only in a post: check the link before you go.</Caption>
            )}
            {!!place && (
              <Pressable onPress={() => Linking.openURL(
                `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${isEvent ? place.venue ?? place.name : place.name} ${isEvent ? "Chicago" : place.area ?? "Chicago"}`)}`)}
                style={{ marginLeft: 50 }}>
                <Text style={s.link}>Open in Maps</Text>
              </Pressable>
            )}
          </View>
        </Card>
      )}

      {!!booking && (
        <View style={s.section}>
          <BookingBanner userId={user.user_id} planId={plan.id} venueName={place?.name ?? "Your table"}
            when={`${when ?? ""} · party of ${booking.party_size}`} code={booking.confirmation_number}
            isOrganizer={isOrganizer && !past} onChanged={refresh} calendarUrl={plan.add_to_calendar?.google_url} />
          <Card style={{ gap: 4 }}>
            <Kicker>Cancellation</Kicker>
            {policy ? (
              <>
                <Body style={s.body}>
                  Free to cancel{freeUntil ? ` until ${freeUntil}` : ` up to ${policy.free_cancellation_hours} hours before`}.
                </Body>
                <Body style={s.body}>After that: ${(policy.fee_cents / 100).toFixed(0)} fee.</Body>
              </>
            ) : (
              <Body style={s.body}>Free to cancel anytime.</Body>
            )}
          </Card>
        </View>
      )}

      {!!dropped && (
        <Card style={s.warning}>
          <View style={s.rowGap}>
            <Feather name="alert-circle" size={16} color={colors.warning} />
            <Kicker style={{ color: colors.warning }}>Booking cancelled</Kicker>
          </View>
          <Body style={s.body}>
            Your table at {droppedName} ({fmtWhen(dropped.start_at, plan.timezone)}) was cancelled
            {dropped.cancelled_reason === "by_venue" ? " by the restaurant" : ""}. The plan is still on:
            {isOrganizer ? " book again from the chat, or cancel the whole plan." : ` ${organizer === "The organizer" ? "the organizer" : organizer} can book again.`}
          </Body>
          {isOrganizer && (confirming === "cancel" ? cancelBox : (
            <View style={{ alignSelf: "flex-start" }}>
              <Button title="Cancel this plan" variant="secondary" small onPress={() => setConfirming("cancel")} />
            </View>
          ))}
        </Card>
      )}

      {!closed && isOrganizer && (
        <Caption style={s.note}>
          You're organizing this plan. To leave it, hand it to someone else: ask @SeatAll in the chat.
        </Caption>
      )}

      {isOrganizer && !booking && !closed && plan.book_option_ids.length > 0 && (
        <ReadyToBook plan={plan} userId={user.user_id} onChanged={refresh} />
      )}

      {answering && !invited && (
        <View style={s.section}><RsvpPanel userId={user.user_id} plan={plan} onChanged={refresh} /></View>
      )}

      {!closed && (
        <SuggestionsPanel userId={user.user_id} plan={plan} isOrganizer={isOrganizer} onChanged={refresh} />
      )}

      {!booking && !cancelled && (plan.options?.length ?? 0) > 0 && (
        <View style={s.section}>
          <SectionLabel>{onlyEvents ? "Events" : "Places"}</SectionLabel>
          <VotePanel userId={user.user_id} votes={plan.votes} plan={plan} onChanged={refresh} />
        </View>
      )}

      <View style={s.section}>
        <SectionLabel>Guests</SectionLabel>
        <Card style={{ padding: 0 }}>
          {people.map((p, i) => {
            const st = RSVP[p.response_status] ?? RSVP.pending;
            return (
              <View key={`${p.user_id ?? p.name}-${i}`} style={[s.guest, i > 0 && s.guestDivider]}>
                <Avatar name={p.name ?? undefined} tone={toneFor(p.name)} size={36} />
                <View style={{ flex: 1 }}>
                  <Text style={s.guestName}>{p.name ?? "Someone"}{p.user_id === user.user_id ? " (you)" : ""}</Text>
                  <Caption>{p.is_organizer ? "Host" : p.is_guest ? "Guest" : "Invited"}</Caption>
                </View>
                {!cancelled && <Badge label={st.label} tone={st.tone} />}
              </View>
            );
          })}
        </Card>
      </View>

      {!!error && <Text style={s.err}>{error}</Text>}

      <View style={s.actions}>
        <Button title="Open chat" icon="message-circle" onPress={() => onOpenChat(summary)} />
        {canSuggest(plan, user.user_id) && (
          <Button title="Suggest a change" icon="edit-3" variant="secondary" onPress={onSuggest} testID="plan-suggest-change" />
        )}
        {/* a booked plan can't be moved until its table is cancelled (plan_edits.reschedule_in) */}
        {!closed && isOrganizer && plan.status !== "booked" && (
          <Button title="Change the time" icon="clock" variant="secondary" onPress={onMoveTime} testID="plan-change-time" />
        )}
        {!closed && isOrganizer && !dropped && confirming !== "cancel" && (
          <Button title="Cancel this plan" variant="outline" onPress={() => setConfirming("cancel")} />
        )}
        {confirming === "cancel" && !dropped && cancelBox}
        {closed && <Caption style={{ textAlign: "center" }}>{plan.status === "cancelled" ? "This plan is cancelled." : past ? "This plan has passed." : "This plan is done."}</Caption>}
      </View>
    </ScrollView>
  );
}

/** The organizer's "Ready to book" (design: Ready to Book): who's in, who hasn't answered, and Book for the
 * place(s) the server says can be booked now (book_option_ids: the vote rule already applied). Book opens the
 * same preview-then-confirm panel as the chat; "Remind to vote" only while votes are missing. */
function ReadyToBook({ plan, userId, onChanged }: { plan: PlanView; userId: string; onChanged: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [booking, setBooking] = useState<{ optionId: string; name: string } | null>(null);
  const [reminder, setReminder] = useState<string | null>(null);
  const people = plan.participants ?? [];
  const confirmed = people.filter((p) => p.response_status === "accepted");
  const pending = people.filter((p) => p.response_status === "pending");
  const bookable = plan.book_option_ids
    .map((id) => ({ id, name: plan.options?.find((o) => o.id === id)?.name ?? "this place" }));
  const showRemind = !plan.votes.all_voted && plan.votes.eligible > 1;
  const remind = async () => {
    try {
      const r = await remindToVote(userId, plan.id);
      setReminder(r.reminded ? `Reminded ${r.reminded} ${r.reminded === 1 ? "person" : "people"} to vote` : "Everyone has voted");
    } catch (e: any) { setReminder(e.message); }
  };
  return (
    <Card style={s.ready}>
      <View style={s.rowGap}>
        <Feather name="check-circle" size={14} color={colors.success} />
        <Kicker style={{ color: colors.success }}>Ready to book</Kicker>
      </View>
      <Body style={s.body}>
        {pending.length
          ? `${confirmed.length} confirmed, ${pending.length} still to answer. You can book now or wait for them.`
          : "Everyone has answered. Book when you're ready."}
      </Body>
      <PeopleList label={`Confirmed (${confirmed.length})`} people={confirmed.map((p) => p.name ?? "Someone")} done />
      {pending.length > 0 && <PeopleList label={`Still pending (${pending.length})`} people={pending.map((p) => p.name ?? "Someone")} />}
      <View style={s.rowGap}>
        {bookable.map((o) => (
          <Button key={o.id} title={`Book ${o.name}`} icon="book-open" small onPress={() => setBooking({ optionId: o.id, name: o.name })} />
        ))}
        {showRemind && <Button title="Remind to vote" icon="bell" variant="secondary" small onPress={remind} />}
      </View>
      {!!reminder && <Caption>{reminder}</Caption>}
      {!!booking && (
        <BookPanel key={booking.optionId} userId={userId} planId={plan.id} optionId={booking.optionId} venueName={booking.name}
          onClose={() => setBooking(null)} onDone={onChanged} />
      )}
    </Card>
  );
}

function PeopleList({ label, people, done }: { label: string; people: string[]; done?: boolean }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <View style={{ gap: 6 }}>
      <Kicker>{label}</Kicker>
      {people.map((name, i) => (
        <View key={`${name}-${i}`} style={s.rowGap}>
          <Avatar name={name} tone={toneFor(name)} size={28} />
          <Text style={[s.guestName, { flex: 1, fontSize: 14 }]}>{name}</Text>
          <Feather name={done ? "check-circle" : "clock"} size={16} color={done ? colors.success : colors.muted} />
        </View>
      ))}
    </View>
  );
}

function Fact({ icon, label, text, sub }: { icon: React.ComponentProps<typeof Feather>["name"]; label?: string; text: string; sub?: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <View style={s.fact}>
      <View style={s.iconBox}><Feather name={icon} size={17} color={colors.brandPrimary} /></View>
      <View style={{ flex: 1 }}>
        {label ? <Kicker>{label}</Kicker> : null}
        <Text style={s.value}>{text}</Text>
        {sub ? <Caption>{sub}</Caption> : null}
      </View>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.md, maxWidth: 720, width: "100%", alignSelf: "center" },
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface, padding: spacing.lg },
  topRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  rowGap: { flexDirection: "row", alignItems: "center", gap: spacing.sm, flexWrap: "wrap" },

  hero: { backgroundColor: colors.surfaceInverse, borderRadius: radius.lg, padding: spacing.xl, gap: 4, overflow: "hidden" },
  heroPhoto: { minHeight: 200, justifyContent: "flex-end" },
  heroTitle: { fontFamily: fonts.display, fontSize: 32, lineHeight: 36, color: colors.onSurfaceInverse },
  heroSub: { fontFamily: fonts.medium, fontSize: 14, color: colors.onSurfaceInverse, opacity: 0.85 },
  heroMeta: { fontFamily: fonts.medium, fontSize: 12, color: colors.onSurfaceInverse, opacity: 0.85 },

  invite: { backgroundColor: colors.surfaceTertiary, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.peachDeep, padding: spacing.xl, gap: spacing.sm },
  inviteTitle: { fontSize: 32, lineHeight: 36 },
  inviteFacts: { gap: spacing.sm, marginVertical: spacing.xs },

  fact: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start" },
  iconBox: { width: 38, height: 38, borderRadius: 10, backgroundColor: colors.paperDeep, alignItems: "center", justifyContent: "center" },
  value: { fontFamily: fonts.semibold, fontSize: 16, color: colors.onSurface, marginTop: 2 },
  divider: { height: 1, backgroundColor: colors.hairSoft },
  link: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary, marginTop: 6 },

  section: { gap: spacing.sm },
  body: { fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  note: { fontSize: 13 },
  cancelledCard: { gap: 4, borderColor: colors.brandPrimary },
  warning: { gap: spacing.sm, backgroundColor: colors.warningSoft, borderColor: colors.warningSoft },
  confirm: { gap: spacing.md, backgroundColor: colors.paperDeep },

  guest: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md },
  guestDivider: { borderTopWidth: 1, borderTopColor: colors.hairSoft },
  guestName: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },

  actions: { marginTop: spacing.sm, gap: spacing.sm },
  ready: { gap: spacing.md, borderWidth: 1.5, borderColor: colors.success },
  err: { fontFamily: fonts.regular, fontSize: 13, color: colors.error },
}));
