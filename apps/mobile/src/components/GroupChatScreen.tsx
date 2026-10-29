import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { View, Text, TextInput, Pressable, FlatList, ScrollView, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { castVote, getMessages, getPlan, postMessage, remindToVote } from "../services/chatApi";
import { subscribe } from "../services/liveStream";
import { ConvMessage, MyGroup, OptionVenue, PlanView, User, VoteSummary } from "../types";
import Chip from "./Chip";
import RichText from "./RichText";
import { priceLabel } from "../constants/price";
import { BookPanel, BookingBanner } from "./BookPanel";
import { RsvpPanel, canAnswer } from "./RsvpPanel";
import { VotePanel } from "./VotePanel";
import PhotoPlaceholder from "./PhotoPlaceholder";
import { ArrowRightIcon, ChevronLeftIcon, PinIcon, SparkleIcon, StarIcon, CheckIcon } from "./Icons";

type Props = {
  user: User;
  conversationId: string;
  title: string;
  group?: MyGroup;
  onBack: () => void;
};

const TONES = ["sage", "rose", "warm", "clay", "dim"] as const;

export default function GroupChatScreen({ user, conversationId, title, group, onBack }: Props) {
  const [messages, setMessages] = useState<ConvMessage[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [waitingForAgent, setWaitingForAgent] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const listRef = useRef<FlatList<ConvMessage>>(null);

  const addMessages = useCallback((incoming: ConvMessage[]) => {
    setMessages((prev) => {
      const byId = new Map(prev.map((m) => [m.id, m]));
      incoming.forEach((m) => byId.set(m.id, m));
      return Array.from(byId.values()).sort((a, b) => a.id - b.id);
    });
  }, []);

  // History first, then live messages from the shared stream.
  useEffect(() => {
    let alive = true;
    setMessages([]);
    getMessages(user.user_id, conversationId)
      .then((r) => { if (alive) { addMessages(r.messages); setHasMore(r.has_more); } })
      .catch((e) => alive && setError(e.message));
    const off = subscribe(user.user_id, (m) => {
      if (m.conversation_id !== conversationId) return;
      addMessages([m]);
      if (m.sender_type === "agent" || m.sender_type === "system") setWaitingForAgent(false);
    });
    return () => { alive = false; off(); };
  }, [user.user_id, conversationId, addMessages]);

  const loadEarlier = async () => {
    if (!messages.length) return;
    const r = await getMessages(user.user_id, conversationId, messages[0].id).catch(() => null);
    if (r) { addMessages(r.messages); setHasMore(r.has_more); }
  };

  const send = async () => {
    const out = text.trim();
    if (!out) return;
    setText("");
    setError(null);
    if (/@seatall/i.test(out)) setWaitingForAgent(true);
    try {
      const r = await postMessage(user.user_id, conversationId, out);
      addMessages([r.message]);
    } catch (e: any) {
      setWaitingForAgent(false);
      setError(e.message || "Couldn't send that message.");
      setText(out);
    }
  };

  // How many vote cards exist per plan: when it changes, cards refetch the plan (counts, my vote, Book).
  const voteTicks = useMemo(() => {
    const t: Record<string, number> = {};
    messages.forEach((m) => { if ((m.card_type === "vote" || m.sender_type === "system") && m.plan_id) t[m.plan_id] = (t[m.plan_id] || 0) + 1; });
    return t;
  }, [messages]);

  const latestVoteId = useMemo(() => {
    const last: Record<string, number> = {};
    messages.forEach((m) => { if (m.card_type === "vote" && m.plan_id) last[m.plan_id] = m.id; });
    return last;
  }, [messages]);

  // the chat's newest plan: its "Are you in?" card is pinned under the header
  const latestPlanId = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      const id = messages[i].card?.plan_id || messages[i].plan_id;
      if (id) return id;
    }
    return null;
  }, [messages]);

  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack} style={styles.back} accessibilityLabel="Back">
          <ChevronLeftIcon color={COLORS.primary} size={16} />
        </Pressable>
        <View style={{ flex: 1 }}>
          <Text style={styles.title} numberOfLines={1}>{title}</Text>
          {!!group && (
            <Text style={styles.sub} numberOfLines={1}>{group.members.map((m) => m.display_name).join(", ")}</Text>
          )}
        </View>
      </View>

      {!!latestPlanId && <PinnedRsvp me={user} planId={latestPlanId} tick={voteTicks[latestPlanId] || 0} />}

      <FlatList
        ref={listRef}
        style={styles.thread}
        data={messages}
        keyExtractor={(m) => String(m.id)}
        contentContainerStyle={styles.threadContent}
        onContentSizeChange={() => listRef.current?.scrollToEnd({ animated: false })}
        ListHeaderComponent={hasMore ? (
          <Pressable onPress={loadEarlier} style={styles.earlier}><Text style={styles.earlierText}>Load earlier messages</Text></Pressable>
        ) : undefined}
        renderItem={({ item }) => (
          <MessageRow
            message={item}
            me={user}
            voteTick={voteTicks[item.card?.plan_id || item.plan_id || ""] || 0}
            isLatestVote={item.card_type === "vote" && latestVoteId[item.plan_id || ""] === item.id}
            onAsk={(t) => setText(t)}
            onSendNow={async (t) => { setWaitingForAgent(true); await postMessage(user.user_id, conversationId, t).then((r) => addMessages([r.message])).catch(() => setWaitingForAgent(false)); }}
          />
        )}
        ListFooterComponent={waitingForAgent ? (
          <View style={[styles.bubble, styles.agentBubble, { marginTop: 10 }]}>
            <View style={styles.brand}><SparkleIcon color={COLORS.primary} size={12} /><Text style={styles.brandText}>SeatAll is thinking…</Text></View>
          </View>
        ) : undefined}
      />

      {!!error && <Text style={styles.error}>{error}</Text>}

      <View style={styles.inputWrap}>
        <Pressable onPress={() => setText((t) => (/@seatall/i.test(t) ? t : `@SeatAll ${t}`))} style={styles.mention}>
          <Text style={styles.mentionText}>@SeatAll</Text>
        </Pressable>
        <View style={styles.inputPill}>
          <TextInput
            style={styles.input}
            placeholder="Message the group… (@SeatAll to ask the planner)"
            value={text}
            onChangeText={setText}
            placeholderTextColor={COLORS.faint}
            onSubmitEditing={send}
            returnKeyType="send"
            blurOnSubmit={false}
          />
          <Pressable style={styles.sendBtn} onPress={send}><ArrowRightIcon color="#fff" size={16} /></Pressable>
        </View>
      </View>
    </View>
  );
}

/** "Are you in?" for the chat's newest plan: the question while you haven't answered, a short line after
 * (hidden once the plan is booked, where the booking banner says it). Refetched when the plan's system lines change. */
function PinnedRsvp({ me, planId, tick }: { me: User; planId: string; tick: number }) {
  const [plan, setPlan] = useState<PlanView | null>(null);
  const refresh = useCallback(() => { getPlan(me.user_id, planId).then(setPlan).catch(() => setPlan(null)); }, [me.user_id, planId]);
  useEffect(() => { refresh(); }, [refresh, tick]);
  if (!plan || !canAnswer(plan, me.user_id)) return null;
  if (plan.my_rsvp !== "pending" && plan.status === "booked") return null;
  return <View style={styles.pinned}><RsvpPanel userId={me.user_id} plan={plan} onChanged={refresh} compact /></View>;
}

function MessageRow({ message, me, voteTick, isLatestVote, onAsk, onSendNow }: {
  message: ConvMessage; me: User; voteTick: number; isLatestVote: boolean;
  onAsk: (t: string) => void; onSendNow: (t: string) => void;
}) {
  const mine = message.sender_user_id === me.user_id;
  const isAgent = message.sender_type === "agent";

  if (message.sender_type === "system") {
    if (message.card_type === "vote") return isLatestVote ? <VoteCard card={message.card} me={me} tick={voteTick} /> : null;
    return <Text style={styles.systemText}>{message.text}</Text>;
  }

  return (
    <View style={{ marginBottom: 10 }}>
      <View style={[styles.bubble, mine ? styles.userBubble : styles.agentBubble]}>
        {isAgent ? (
          <View style={styles.brand}><SparkleIcon color={COLORS.primary} size={12} /><Text style={styles.brandText}>SeatAll</Text></View>
        ) : !mine ? (
          <Text style={styles.sender}>{message.sender_name}</Text>
        ) : null}
        {!!message.text && (isAgent
          ? <RichText text={message.text} style={styles.bubbleText} />
          : <Text style={[styles.bubbleText, mine && styles.userBubbleText]}>{message.text}</Text>)}
      </View>
      {message.card_type === "options" && message.card?.venues?.length > 0 && (
        <OptionsCard card={message.card} me={me} voteTick={voteTick} onAsk={onAsk} onSendNow={onSendNow} />
      )}
    </View>
  );
}

function OptionsCard({ card, me, voteTick, onAsk, onSendNow }: {
  card: { venues: OptionVenue[]; plan_id?: string }; me: User; voteTick: number;
  onAsk: (t: string) => void; onSendNow: (t: string) => void;
}) {
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [booking, setBooking] = useState<{ optionId: string; name: string } | null>(null);
  const [reminder, setReminder] = useState<string | null>(null);
  const planId = card.plan_id;
  const refresh = useCallback(() => { if (planId) getPlan(me.user_id, planId).then(setPlan).catch(() => {}); }, [planId, me.user_id]);

  useEffect(() => {
    if (!planId) return;
    getPlan(me.user_id, planId).then(setPlan).catch(() => {});
  }, [planId, me.user_id, voteTick]);

  const vote = async (optionId: string) => {
    if (!planId) return;
    setBusy(optionId);
    try {
      await castVote(me.user_id, planId, optionId);
      setPlan(await getPlan(me.user_id, planId));
    } catch { /* the plan may be closed or you may not be in it */ }
    setBusy(null);
  };

  const closed = !!plan && !["draft", "planning", "ready_to_book"].includes(plan.status);
  const active = plan?.bookings?.find((b) => b.status === "confirmed");
  const activeName = plan?.options?.find((o) => o.id === active?.option_id)?.name ?? "Your table";
  const activeWhen = active ? new Date(active.start_at).toLocaleString([], {
    weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: plan?.timezone,
  }) + ` · party of ${active.party_size}` : "";
  const votes = (id?: string) => plan?.votes.options.find((o) => o.option_id === id)?.votes ?? 0;
  const isOrganizer = plan?.organizer_id === me.user_id;
  const showRemind = !!planId && isOrganizer && !closed && !active && !!plan && !plan.votes.all_voted && plan.votes.eligible > 1;
  const remind = async () => {
    if (!planId) return;
    try {
      const r = await remindToVote(me.user_id, planId);
      setReminder(r.reminded ? `Reminded ${r.reminded} ${r.reminded === 1 ? "person" : "people"}` : "Everyone has voted");
    } catch (e: any) { setReminder(e.message); }
  };

  return (
    <View>
    {!!active && !!planId && (
      <BookingBanner userId={me.user_id} planId={planId} venueName={activeName} when={activeWhen}
        code={active.confirmation_number} isOrganizer={plan?.organizer_id === me.user_id} onChanged={refresh}
        calendarUrl={plan?.add_to_calendar?.google_url} />
    )}
    {!!booking && !!planId && (
      <BookPanel key={booking.optionId} userId={me.user_id} planId={planId} optionId={booking.optionId} venueName={booking.name}
        onClose={() => setBooking(null)} onDone={refresh} />
    )}
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.carousel} contentContainerStyle={{ gap: 10, paddingHorizontal: 4 }}>
      {card.venues.slice(0, 5).map((v, i) => {
        const leading = !!v.option_id && !!plan?.votes.leading_option_ids.includes(v.option_id);
        const mineVote = !!v.option_id && plan?.my_vote === v.option_id;
        const canBook = !!v.option_id && !!plan?.book_option_ids.includes(v.option_id);
        return (
          <View key={v.option_id || v.place_id || i} style={[styles.card, leading && styles.cardLeading]}>
            <PhotoPlaceholder label="venue" tone={TONES[i % TONES.length]} radius={0} style={styles.cardPhoto} />
            <View style={styles.cardBody}>
              <View style={styles.row}>
                <Chip variant={i === 0 ? "clay" : "solid"} size="sm">
                  {v.group_match_score != null ? `${v.group_match_score}% match` : "Match"}
                </Chip>
                {leading && <Chip variant="solid" size="sm">Most popular</Chip>}
              </View>
              <Text style={styles.cardTitle} numberOfLines={1}>{v.name}</Text>
              <View style={styles.row}>
                {v.rating != null && (<><StarIcon color={COLORS.amber} size={12} /><Text style={styles.meta}> {v.rating} · </Text></>)}
                <Text style={styles.meta}>{priceLabel(v.price_level, "—")}</Text>
              </View>
              {!!v.address && (
                <View style={styles.row}><PinIcon color={COLORS.faint} size={11} /><Text style={styles.addr} numberOfLines={1}> {v.address}</Text></View>
              )}
              {!!planId && !!v.option_id && (
                <View style={[styles.row, { marginTop: 10, gap: 6 }]}>
                  <Pressable
                    disabled={closed || busy === v.option_id}
                    onPress={() => vote(v.option_id!)}
                    style={[styles.voteBtn, mineVote && styles.voteBtnOn, closed && { opacity: 0.5 }]}
                  >
                    {mineVote && <CheckIcon color="#fff" size={11} />}
                    <Text style={[styles.voteText, mineVote && { color: "#fff" }]}>{mineVote ? "Your vote" : "Vote"}</Text>
                  </Pressable>
                  <Text style={styles.count}>{votes(v.option_id)} {votes(v.option_id) === 1 ? "vote" : "votes"}</Text>
                  {canBook && !closed && (
                    <Pressable style={styles.bookBtn} onPress={() => setBooking({ optionId: v.option_id!, name: v.name })}>
                      <Text style={styles.bookText}>Book</Text>
                    </Pressable>
                  )}
                </View>
              )}
            </View>
          </View>
        );
      })}
    </ScrollView>
    {showRemind && (
      <View style={[styles.row, styles.remindRow]}>
        <Text style={styles.count}>{reminder ?? `${plan!.votes.voted} of ${plan!.votes.eligible} voted`}</Text>
        <Pressable onPress={remind} style={styles.voteBtn}>
          <Text style={styles.voteText}>Remind to vote</Text>
        </Pressable>
      </View>
    )}
    </View>
  );
}

/** The chat's newest vote card for a plan: live counts and a Vote button on every place (the card's own counts
 * only until the plan loads, or if it can't be read). */
function VoteCard({ card, me, tick }: { card: VoteSummary; me: User; tick: number }) {
  const [plan, setPlan] = useState<PlanView | null>(null);
  const refresh = useCallback(() => {
    getPlan(me.user_id, card.plan_id).then(setPlan).catch(() => setPlan(null));
  }, [me.user_id, card.plan_id]);
  useEffect(() => { refresh(); }, [refresh, tick]);
  if (plan?.status === "cancelled") return null;      // "X cancelled the plan." says it; old votes would look live
  return (
    <View style={{ marginBottom: 12 }}>
      <VotePanel userId={me.user_id} votes={plan?.votes ?? card} plan={plan} onChanged={refresh} />
    </View>
  );
}

const styles = StyleSheet.create({
  pinned: { paddingHorizontal: 16, paddingTop: 8 },
  screen: { flex: 1 },
  header: { flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingBottom: 10, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: COLORS.hairSoft },
  back: { width: 32, height: 32, borderRadius: 16, backgroundColor: COLORS.paperDeep, alignItems: "center", justifyContent: "center" },
  title: { fontFamily: FONT.display, fontSize: 20, color: COLORS.text },
  sub: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.muted, marginTop: 1 },
  thread: { flex: 1 },
  threadContent: { padding: 16, paddingBottom: 12 },
  earlier: { alignSelf: "center", paddingVertical: 6, marginBottom: 8 },
  earlierText: { fontFamily: FONT.medium, fontSize: 12, color: COLORS.primary },
  bubble: { maxWidth: "88%", borderRadius: 18, paddingVertical: 10, paddingHorizontal: 14 },
  agentBubble: { alignSelf: "flex-start", backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, borderBottomLeftRadius: 6 },
  userBubble: { alignSelf: "flex-end", backgroundColor: COLORS.primary, borderBottomRightRadius: 6 },
  brand: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 4 },
  brandText: { fontFamily: FONT.bold, fontSize: 10.5, color: COLORS.primary, letterSpacing: 1, textTransform: "uppercase" },
  sender: { fontFamily: FONT.semibold, fontSize: 11.5, color: COLORS.muted, marginBottom: 3 },
  bubbleText: { fontFamily: FONT.regular, fontSize: 14, lineHeight: 20, color: COLORS.text },
  userBubbleText: { color: "#fff" },
  systemText: { alignSelf: "center", fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted, marginBottom: 10, textAlign: "center" },
  error: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.primary, paddingHorizontal: 16, paddingBottom: 4 },

  carousel: { marginTop: 10 },
  card: { width: 214, backgroundColor: COLORS.card, borderRadius: 18, borderWidth: 1, borderColor: COLORS.border, overflow: "hidden" },
  cardLeading: { borderColor: COLORS.primary, borderWidth: 2 },
  cardPhoto: { height: 80, width: "100%" },
  cardBody: { padding: 12 },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  cardTitle: { fontFamily: FONT.display, fontSize: 17, color: COLORS.text, marginTop: 8 },
  meta: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted },
  addr: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.faint, flex: 1, marginTop: 3 },
  voteBtn: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, borderWidth: 1, borderColor: COLORS.primary },
  voteBtnOn: { backgroundColor: COLORS.primary },
  voteText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.primary },
  count: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.muted },
  bookBtn: { marginLeft: "auto", paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, backgroundColor: COLORS.good },
  bookText: { fontFamily: FONT.bold, fontSize: 12, color: "#fff" },
  remindRow: { paddingHorizontal: 6, marginTop: 8, gap: 8 },


  inputWrap: { paddingHorizontal: 14, paddingTop: 10, paddingBottom: 84, backgroundColor: COLORS.bg, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: COLORS.hairSoft },
  mention: { alignSelf: "flex-start", paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: COLORS.peach, marginBottom: 8 },
  mentionText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.clayInk },
  inputPill: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, borderRadius: 999, paddingLeft: 16, paddingRight: 6, paddingVertical: 6 },
  input: { flex: 1, fontFamily: FONT.regular, fontSize: 14, color: COLORS.text, paddingVertical: 6 },
  sendBtn: { width: 34, height: 34, borderRadius: 17, backgroundColor: COLORS.primary, alignItems: "center", justifyContent: "center" },
});
