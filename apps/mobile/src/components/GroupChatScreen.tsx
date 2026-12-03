import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { View, Text, TextInput, Pressable, FlatList, ScrollView } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { castVote, getMessages, getPlan, postMessage, remindToVote } from "../services/chatApi";
import { subscribe } from "../services/liveStream";
import { useMarkRead } from "../unread";
import { ConvMessage, MyGroup, OptionVenue, PlanView, User, VoteSummary } from "../types";
import RichText from "./RichText";
import { priceLabel } from "../constants/price";
import { BookPanel, BookingBanner } from "./BookPanel";
import { RsvpPanel, canAnswer } from "./RsvpPanel";
import { canSuggest } from "./SuggestionsPanel";
import { VenuePhoto } from "./VenuePhoto";
import { EventCard } from "./EventCard";
import { VotePanel } from "./VotePanel";
import { RecapCard } from "./RecapCard";
import { tableLine } from "../planDisplay";
import { AgentAvatar, Avatar, AvatarStack, Badge, Button, Caption, IconButton, toneFor } from "./ui";

type Props = {
  user: User;
  conversationId: string;
  title: string;
  group?: MyGroup;
  onBack: () => void;
  onOpenPlan?: (planId: string) => void;
  moodId?: string;                 // the saved mood the initial text came from: its words go to the agent with the first send
  initialText?: string;            // filled into the box, never sent by itself (a new group's "plan your first gathering")
  onSuggestChange?: (planId: string) => void;   // the pinned card's "Suggest a change" (guests)
  onOpenInfo?: () => void;         // a group chat's title opens Group info (V16)
};

// SeatAll's reply when a turn fails (/chat, the conversation API): its bubble offers Try again (v2)
const FAILED = /^Sorry, I couldn.t finish that/i;
const ASK_WINDOW_MS = 10 * 60 * 1000;      // agent_runner: an answer counts within ten minutes

// Ideas to start from; tapping one only fills the box (nothing is sent until you press send).
const QUICK = [
  "@SeatAll plan something for Friday night",
  "@SeatAll somewhere with veg options",
  "@SeatAll when is everyone free next week?",
  "@SeatAll who hasn't voted yet?",
];

export default function GroupChatScreen({ user, conversationId, title, group, onBack, onOpenPlan, initialText, moodId, onSuggestChange, onOpenInfo }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [messages, setMessages] = useState<ConvMessage[]>([]);
  const [text, setText] = useState(initialText ?? "");
  const moodRef = useRef<string | undefined>(moodId);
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

  // Unread counts: what is shown here is read (only while this screen is showing).
  useMarkRead(user.user_id, conversationId, messages[messages.length - 1]?.id);

  // Scroll to the newest message. On the web the list's scroll methods don't move the page element (RN 0.88 +
  // react-native-web 0.21), so set the element's position directly there; elsewhere use the list's own method.
  const toEnd = useCallback(() => {
    setTimeout(() => {
      const node = (listRef.current as any)?.getScrollableNode?.();
      if (node && typeof node.scrollHeight === "number") node.scrollTop = node.scrollHeight;
      else listRef.current?.scrollToEnd({ animated: false });
    }, 0);
  }, []);

  // Stay at the newest message. On the web (RN 0.88) the list's own onContentSizeChange doesn't fire, so also
  // scroll when messages change, and again shortly after for the plan banner and RSVP card that load later.
  useEffect(() => {
    toEnd();
    const id = setTimeout(toEnd, 600);
    return () => clearTimeout(id);
  }, [messages.length, waitingForAgent, toEnd]);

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
    // a mood's request: its typed words go to the agent once, and only if the request itself is still in the message
    const moodFor = moodRef.current && initialText && out.includes(initialText.replace(/^@seatall\s*/i, "")) ? moodRef.current : undefined;
    moodRef.current = undefined;
    try {
      const r = await postMessage(user.user_id, conversationId, out, moodFor);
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

  // one live options card per plan (v2): older replies keep their words, the newest card carries the votes
  const latestOptionsId = useMemo(() => {
    const last: Record<string, number> = {};
    messages.forEach((m) => { const p = m.card?.plan_id || m.plan_id; if (m.card_type === "options" && p) last[p] = m.id; });
    return last;
  }, [messages]);

  // "SeatAll asked you": its newest message asks something right after your own message, recently, so your next
  // plain message answers it (the same test as agent_runner.answers_agent_question, which the server applies)
  const askedYou = useMemo(() => {
    const said = messages.filter((m) => m.sender_type !== "system");
    const last = said[said.length - 1], before = said[said.length - 2];
    return !!last && last.sender_type === "agent" && !!before && before.sender_user_id === user.user_id
      && /\?/.test(last.text ?? "") && !FAILED.test(last.text ?? "") && Date.now() - new Date(last.created_at).getTime() < ASK_WINDOW_MS;
  }, [messages, user.user_id]);

  // Try again after a failed turn: your last @SeatAll message before it
  const lastAsk = (beforeId: number) => [...messages].reverse().find((m) => m.id < beforeId && m.sender_user_id === user.user_id && m.mentions_agent);
  const retry = async (beforeId: number) => {
    const ask = lastAsk(beforeId);
    if (!ask?.text) return;
    setWaitingForAgent(true);
    await postMessage(user.user_id, conversationId, ask.text).then((r) => addMessages([r.message])).catch(() => setWaitingForAgent(false));
  };

  const members = (group?.members ?? []).map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }));

  return (
    <View style={s.screen}>
      <View style={s.header}>
        <IconButton icon="arrow-left" onPress={onBack} testID="chat-back" />
        <Pressable style={{ flex: 1, minHeight: 44, justifyContent: "center" }} onPress={onOpenInfo} disabled={!onOpenInfo}
          accessibilityRole={onOpenInfo ? "button" : undefined} accessibilityLabel={onOpenInfo ? `${title}, group info` : undefined} testID="chat-title">
          <Text style={s.title} numberOfLines={1}>{title}{!!onOpenInfo && <Text style={s.infoTag}>  info ›</Text>}</Text>
          <Caption numberOfLines={1}>
            {group ? group.members.map((m) => m.display_name).join(", ") : "Tag @SeatAll to plan"}
          </Caption>
        </Pressable>
        {members.length > 1 ? <AvatarStack people={members} size={26} max={3} /> : null}
      </View>

      {!!latestPlanId && <PlanBanner me={user} planId={latestPlanId} tick={voteTicks[latestPlanId] || 0} onOpen={onOpenPlan} />}
      {!!latestPlanId && <PinnedRsvp me={user} planId={latestPlanId} tick={voteTicks[latestPlanId] || 0} onSuggest={onSuggestChange} />}
      {askedYou && (
        <View style={s.asked} testID="chat-asked-you">
          <View style={s.askedDot} />
          <Text style={s.askedText}><Text style={{ fontFamily: fonts.bold }}>SeatAll asked you</Text>: your next message answers it, no @ needed.</Text>
        </View>
      )}

      <FlatList
        ref={listRef}
        style={s.thread}
        data={messages}
        keyExtractor={(m) => String(m.id)}
        contentContainerStyle={s.threadContent}
        onContentSizeChange={toEnd}
        ListHeaderComponent={hasMore ? (
          <Pressable onPress={loadEarlier} style={s.earlier}><Text style={s.earlierText}>Load earlier messages</Text></Pressable>
        ) : undefined}
        renderItem={({ item, index }) => (
          <MessageRow
            message={item}
            prev={messages[index - 1]}
            me={user}
            voteTick={voteTicks[item.card?.plan_id || item.plan_id || ""] || 0}
            isLatestVote={item.card_type === "vote" && latestVoteId[item.plan_id || ""] === item.id}
            isLatestOptions={item.card_type !== "options" || latestOptionsId[item.card?.plan_id || item.plan_id || ""] === undefined
              || latestOptionsId[item.card?.plan_id || item.plan_id || ""] === item.id}
            onRetry={FAILED.test(item.text ?? "") && item.sender_type === "agent" && lastAsk(item.id) ? () => retry(item.id) : undefined}
            onAskDifferently={FAILED.test(item.text ?? "") && item.sender_type === "agent" && lastAsk(item.id) ? () => setText(lastAsk(item.id)!.text ?? "") : undefined}
            onAsk={(t) => setText(t)}
            onSendNow={async (t) => { setWaitingForAgent(true); await postMessage(user.user_id, conversationId, t).then((r) => addMessages([r.message])).catch(() => setWaitingForAgent(false)); }}
          />
        )}
        ListFooterComponent={waitingForAgent ? (
          <View style={[s.agentRow, { marginTop: spacing.md }]} testID="chat-thinking">
            <AgentAvatar size={30} />
            <View style={[s.agentBubble, { gap: 6 }]}>
              <Text style={s.agentName}>@SeatAll</Text>
              <View style={{ flexDirection: "row", gap: 5, alignItems: "center" }}>
                {[0, 1, 2].map((i) => <View key={i} style={s.dotThink} />)}
                <Text style={s.thinking}>  Working on it</Text>
              </View>
              <Text style={s.safeLine}>Nothing is booked or saved until it says so.</Text>
            </View>
          </View>
        ) : undefined}
      />

      {!!error && <Text style={s.error}>{error}</Text>}

      {messages.length < 4 && (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.quickRow} contentContainerStyle={s.quickContent}>
          {QUICK.map((q) => (
            <Pressable key={q} onPress={() => setText(q)} style={s.quick}><Text style={s.quickText}>{q}</Text></Pressable>
          ))}
        </ScrollView>
      )}

      <View style={s.composer}>
        <Pressable onPress={() => setText((t) => (/@seatall/i.test(t) ? t : `@SeatAll ${t}`))} style={s.tagBtn} accessibilityLabel="Tag @SeatAll">
          <Text style={s.tagText}>@</Text>
        </Pressable>
        <TextInput
          style={s.input}
          placeholder="Message the group… (@SeatAll to ask the planner)"
          testID="group-chat-input"
          value={text}
          onChangeText={setText}
          placeholderTextColor={colors.faint}
          onSubmitEditing={send}
          returnKeyType="send"
          blurOnSubmit={false}
        />
        <Pressable style={[s.sendBtn, !text.trim() && { opacity: 0.4 }]} onPress={send} accessibilityLabel="Send">
          <Feather name="arrow-up" size={18} color={colors.onBrandPrimary} />
        </Pressable>
      </View>
    </View>
  );
}

const STATUS: Record<string, { label: string; tone: "green" | "amber" | "sand" | "peach" }> = {
  booked: { label: "Booked", tone: "green" },
  ready_to_book: { label: "Ready to book", tone: "amber" },
  planning: { label: "Planning", tone: "amber" },
  draft: { label: "Draft", tone: "sand" },
  completed: { label: "Done", tone: "sand" },
  cancelled: { label: "Cancelled", tone: "peach" },
};

/** The chat's newest plan in one line under the header: when, who's in, its status; tap for the plan screen. */
function PlanBanner({ me, planId, tick, onOpen }: { me: User; planId: string; tick: number; onOpen?: (id: string) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plan, setPlan] = useState<PlanView | null>(null);
  useEffect(() => { getPlan(me.user_id, planId).then(setPlan).catch(() => setPlan(null)); }, [me.user_id, planId, tick]);
  if (!plan) return null;
  const status = STATUS[plan.status] ?? STATUS.planning;
  const people = plan.participants ?? [];
  const inCount = people.filter((p) => p.response_status === "accepted").length;
  const when = plan.start_at
    ? new Date(plan.start_at).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: plan.timezone })
    : "Time not set yet";
  const booked = (plan.bookings ?? []).find((b) => b.status === "confirmed" || b.status === "held");
  // the plan's place: booked or chosen, else the current top pick by votes (never just the first-ranked one)
  const leader = plan.votes.voted > 0 ? plan.votes.leading_option_ids[0] : undefined;
  const chosen = plan.options?.find((o) => o.id === (booked?.option_id ?? plan.selected_option_id))?.name;
  const top = !chosen && leader ? plan.options?.find((o) => o.id === leader)?.name : undefined;
  const place = chosen ?? (top ? `top pick ${top}` : undefined);
  return (
    <Pressable onPress={() => onOpen?.(planId)} disabled={!onOpen} style={s.planBar} accessibilityLabel="Open the plan">
      <Feather name={plan.status === "booked" ? "check-circle" : "clock"} size={16} color={plan.status === "booked" ? colors.success : colors.brandPrimary} />
      <View style={{ flex: 1 }}>
        <Text style={s.planTitle} numberOfLines={1}>{[when, place].filter(Boolean).join(" · ")}</Text>
        <Caption numberOfLines={1}>{people.length ? `${inCount} of ${people.length} in` : "Plan in progress"}{onOpen ? " · see the plan" : ""}</Caption>
      </View>
      <Badge label={status.label} tone={status.tone} />
      {onOpen ? <Feather name="chevron-right" size={16} color={colors.faint} /> : null}
    </Pressable>
  );
}

/** "Are you in?" for the chat's newest plan: the question while you haven't answered, a short line after
 * (hidden once the plan is booked, where the booking banner says it). Refetched when the plan's system lines change. */
function PinnedRsvp({ me, planId, tick, onSuggest }: { me: User; planId: string; tick: number; onSuggest?: (planId: string) => void }) {
  const s = useStyles();
  const [plan, setPlan] = useState<PlanView | null>(null);
  const refresh = useCallback(() => { getPlan(me.user_id, planId).then(setPlan).catch(() => setPlan(null)); }, [me.user_id, planId]);
  useEffect(() => { refresh(); }, [refresh, tick]);
  if (!plan || !canAnswer(plan, me.user_id)) return null;
  if (plan.my_rsvp !== "pending" && plan.status === "booked") return null;
  return (
    <View style={s.pinned}>
      <RsvpPanel userId={me.user_id} plan={plan} onChanged={refresh} compact
        onSuggest={onSuggest && canSuggest(plan, me.user_id) ? () => onSuggest(planId) : undefined} />
    </View>
  );
}

// Why SeatAll spoke up on its own (agent_triggers kinds, app/agents/triggers.py), for the "spoke up · …" tag.
const NUDGE_WHY: Record<string, string> = {
  all_responded: "everyone answered", vote_tie: "it's a tie", vote_winner: "a place is ahead",
  pending_too_long: "waiting on answers", start_approaching: "it's coming up", weather_risk: "the weather",
};

function MessageRow({ message, prev, me, voteTick, isLatestVote, isLatestOptions, onAsk, onSendNow, onRetry, onAskDifferently }: {
  message: ConvMessage; prev?: ConvMessage; me: User; voteTick: number; isLatestVote: boolean; isLatestOptions: boolean;
  onAsk: (t: string) => void; onSendNow: (t: string) => void; onRetry?: () => void; onAskDifferently?: () => void;
}) {
  const s = useStyles();
  const mine = message.sender_user_id === me.user_id;
  const isAgent = message.sender_type === "agent";
  const nudge = isAgent && !!message.trigger_kind;     // dashed: SeatAll spoke up on its own, nobody asked
  // a run of messages from the same person shows their name and face once
  const sameSender = !!prev && prev.sender_type === message.sender_type && prev.sender_user_id === message.sender_user_id;

  if (message.sender_type === "system") {
    if (message.card_type === "vote") return isLatestVote ? <VoteCard card={message.card} me={me} tick={voteTick} /> : null;
    return <View style={s.sysRow}><Text style={s.sysText}>{message.text}</Text></View>;
  }

  const options = message.card_type === "options" && isLatestOptions && message.card?.venues?.length > 0 && (
    <OptionsCard card={message.card} me={me} voteTick={voteTick} onAsk={onAsk} onSendNow={onSendNow} />
  );

  const recap = message.card_type === "recap" && !!message.card?.plan_id
    ? <RecapCard planId={message.card.plan_id} caption={message.card.caption ?? message.text ?? ""} kind={message.card.kind === "preview" ? "preview" : "recap"} testID={`chat-recap-${message.id}`} /> : null;

  if (isAgent) {
    return (
      <View style={{ marginTop: sameSender ? 4 : spacing.md, gap: spacing.sm }}>
        <View style={s.agentRow}>
          {!sameSender ? <AgentAvatar size={30} /> : <View style={{ width: 30 }} />}
          <View style={[s.agentBubble, nudge && s.nudgeBubble]} testID={nudge ? `chat-nudge-${message.id}` : undefined}>
            {!sameSender || nudge ? (
              <View style={s.agentHead}>
                <Text style={[s.agentName, { marginBottom: 0 }]}>@SeatAll</Text>
                {nudge && <Text style={s.nudgeTag}>spoke up · {NUDGE_WHY[message.trigger_kind!] ?? "on its own"}</Text>}
              </View>
            ) : null}
            {recap ? <Text style={s.bubbleText}>{message.card?.kind === "preview" ? "Here’s a preview of your night." : "Here’s a recap of your night."}</Text>
              : !!message.text && <RichText text={message.text} style={s.bubbleText} />}
            {!!onRetry && (
              <View style={{ flexDirection: "row", gap: spacing.sm, marginTop: 6, flexWrap: "wrap" }}>
                <Pressable onPress={onRetry} style={s.retry} testID="chat-retry"><Text style={s.retryText}>Try again</Text></Pressable>
                {!!onAskDifferently && <Pressable onPress={onAskDifferently} style={s.askDiff}><Text style={s.askDiffText}>Ask differently</Text></Pressable>}
              </View>
            )}
          </View>
        </View>
        {options ? <View style={{ paddingLeft: 38 }}>{options}</View> : null}
        {recap ? <View style={{ paddingLeft: 38 }}>{recap}</View> : null}
      </View>
    );
  }

  return (
    <View style={{ marginTop: sameSender ? 4 : spacing.md, gap: spacing.sm }}>
      <View style={[s.userRow, mine && { flexDirection: "row-reverse" }]}>
        {!mine ? (!sameSender ? <Avatar name={message.sender_name ?? undefined} tone={toneFor(message.sender_name)} size={30} /> : <View style={{ width: 30 }} />) : null}
        <View style={[s.userBubble, mine && s.mineBubble]}>
          {!mine && !sameSender ? <Text style={s.sender}>{message.sender_name}</Text> : null}
          {!!message.text && <Text style={[s.bubbleText, mine && s.mineText]}>{message.text}</Text>}
        </View>
      </View>
      {options}
    </View>
  );
}

function OptionsCard({ card, me, voteTick, onAsk, onSendNow }: {
  card: { venues: OptionVenue[]; plan_id?: string }; me: User; voteTick: number;
  onAsk: (t: string) => void; onSendNow: (t: string) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [booking, setBooking] = useState<{ optionId: string; name: string; placeId?: string } | null>(null);
  const [reminder, setReminder] = useState<string | null>(null);
  useEffect(() => setReminder(null), [plan?.version, plan?.votes.voted]);   // a new time or a new vote: a new round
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
  // The organizer's vote row: Remind only while someone else still has to vote (a reminder never goes to the organizer);
  // otherwise it says everyone has voted, or that the organizer's own vote is the last one.
  const showVoteRow = !!planId && isOrganizer && !closed && !active && !!plan && plan.votes.eligible > 1 && plan.votes.options.length > 0;
  const waiting = plan?.votes.waiting ?? 0;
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
        calendarUrl={plan?.add_to_calendar?.google_url} past={!!plan?.is_past}
        partyLine={plan?.is_past ? `Table for ${active.party_size}` : undefined} />
    )}
    {!!booking && !!planId && (
      <BookPanel key={booking.optionId} userId={me.user_id} planId={planId} optionId={booking.optionId} venueName={booking.name}
        placeId={booking.placeId} organizerName={plan?.participants?.find((p) => p.is_organizer)?.name ?? undefined}
        onClose={() => setBooking(null)} onDone={refresh} />
    )}
    {!!plan && !closed && !active && plan.votes.eligible > 0 && (
      // one cell per person who can vote, filled as votes come in (who voted for what is never shown)
      <View style={s.cellsRow} testID="chat-vote-cells">
        <View style={{ flexDirection: "row", gap: 3 }}>
          {Array.from({ length: plan.votes.eligible }, (_, i) => (
            <View key={i} style={[s.voteCell, i < plan.votes.voted && { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary }]} />
          ))}
        </View>
        <Text style={[s.cellsText, plan.votes.all_voted && { color: colors.success }]}>
          {plan.votes.voted} of {plan.votes.eligible} voted{plan.votes.all_voted ? " · everyone's in" : ""}
        </Text>
      </View>
    )}
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.carousel} contentContainerStyle={{ gap: spacing.md, paddingRight: spacing.sm }}>
      {card.venues.slice(0, 5).map((v, i) => {
        const leading = !!v.option_id && !!plan?.votes.leading_option_ids.includes(v.option_id);
        const mineVote = !!v.option_id && plan?.my_vote === v.option_id;
        const canBook = !!v.option_id && !!plan?.book_option_ids.includes(v.option_id);
        const meta = [v.rating != null ? `★ ${v.rating}` : null, priceLabel(v.price_level)].filter(Boolean).join(" · ");
        if (v.kind === "event") {
          return (
            <EventCard key={v.option_id || v.name + i} v={v} votes={v.option_id ? votes(v.option_id) : 0} mine={mineVote} leading={leading}
              voting={!!planId && !!v.option_id && !closed} busy={busy === v.option_id} onVote={() => vote(v.option_id!)} />
          );
        }
        return (
          <View key={v.option_id || v.place_id || i} style={[s.card, (leading || mineVote) && s.cardLeading]}>
            {/* the place's photo behind its name; without one, the dark tile */}
            <View style={s.cardTop}>
              <VenuePhoto placeId={v.place_id} width={480} shade />
              <View style={s.pills}>
                <Text style={s.matchPill}>{v.group_match_score != null ? `${v.group_match_score}% match` : "Match"}</Text>
                {leading && (
                  <View style={s.topPill}><Feather name="award" size={11} color={colors.onBrandPrimary} /><Text style={s.topText}>Most popular</Text></View>
                )}
              </View>
              <Text style={s.cardTitle} numberOfLines={1}>{v.name}</Text>
              <Text style={s.cardSub} numberOfLines={1}>{meta}</Text>
            </View>
            <View style={s.cardBody}>
              {!!v.match_reasons?.length && (
                <Text style={s.why} numberOfLines={3}><Text style={s.whyLabel}>Why: </Text>{v.match_reasons.slice(0, 2).join("; ")}</Text>
              )}
              {!!tableLine(v.table_check) && (
                <View style={s.addrRow} testID="option-table-line">
                  <Feather name="clock" size={11} color={tableLine(v.table_check)![1]} />
                  <Text style={[s.tableLine, { color: tableLine(v.table_check)![1] }]} numberOfLines={1}>{tableLine(v.table_check)![0]}</Text>
                </View>
              )}
              {!!v.address && (
                <View style={s.addrRow}><Feather name="map-pin" size={11} color={colors.faint} /><Text style={s.addr} numberOfLines={1}>{v.address}</Text></View>
              )}
              {!!planId && !!v.option_id && (
                <View style={s.actions}>
                  <Caption>{votes(v.option_id)} {votes(v.option_id) === 1 ? "vote" : "votes"}</Caption>
                  <View style={{ flexDirection: "row", gap: spacing.sm, flexWrap: "wrap" }}>
                    <Button
                      small
                      title={mineVote ? "Your vote" : "Vote"}
                      icon={mineVote ? "check" : "thumbs-up"}
                      variant={mineVote ? "secondary" : "outline"}
                      disabled={closed}
                      loading={busy === v.option_id}
                      onPress={() => vote(v.option_id!)}
                    />
                    {canBook && !closed && (
                      <Button small title="Book" onPress={() => setBooking({ optionId: v.option_id!, name: v.name, placeId: v.place_id })} />
                    )}
                  </View>
                </View>
              )}
            </View>
          </View>
        );
      })}
    </ScrollView>
    {showVoteRow && (
      <View style={s.remindRow} testID="chat-vote-row">
        {waiting > 0 ? (
          <>
            <Caption>{reminder ?? `${plan!.votes.voted} of ${plan!.votes.eligible} voted`}</Caption>
            {!reminder && <Button small variant="secondary" icon="bell" title={`Remind ${waiting} to vote`} onPress={remind} testID="chat-remind" />}
          </>
        ) : (
          <Caption style={{ color: plan!.votes.all_voted ? colors.success : colors.muted }}>
            {plan!.votes.all_voted ? "Everyone has voted ✓" : "Everyone else has voted. Your vote is the last one."}
          </Caption>
        )}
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
    <View style={{ marginTop: spacing.md }}>
      <VotePanel userId={me.user_id} votes={plan?.votes ?? card} plan={plan} onChanged={refresh} />
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surface },
  header: {
    flexDirection: "row", alignItems: "center", gap: spacing.md, paddingHorizontal: spacing.lg, paddingVertical: spacing.sm,
    borderBottomWidth: 1, borderBottomColor: colors.hairSoft,
  },
  title: { fontFamily: fonts.display, fontSize: 22, lineHeight: 26, color: colors.onSurface },
  infoTag: { fontFamily: fonts.semibold, fontSize: 11, color: colors.brandPrimary },
  planBar: {
    flexDirection: "row", alignItems: "center", gap: spacing.md, paddingHorizontal: spacing.lg, paddingVertical: spacing.sm,
    backgroundColor: colors.paperDeep, borderBottomWidth: 1, borderBottomColor: colors.hairSoft,
  },
  planTitle: { fontFamily: fonts.semibold, fontSize: 13, color: colors.onSurface },
  pinned: { paddingHorizontal: spacing.lg, paddingTop: spacing.sm },
  thread: { flex: 1 },
  threadContent: { padding: spacing.lg, paddingBottom: spacing.md },
  earlier: { alignSelf: "center", paddingVertical: 6, marginBottom: 8 },
  earlierText: { fontFamily: fonts.medium, fontSize: 12, color: colors.brandPrimary },

  sysRow: { alignItems: "center", marginTop: spacing.md },
  sysText: {
    fontFamily: fonts.medium, fontSize: 12, color: colors.muted, textAlign: "center", backgroundColor: colors.brandTertiary,
    paddingHorizontal: 12, paddingVertical: 5, borderRadius: radius.pill, overflow: "hidden",
  },
  agentRow: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-end" },
  agentBubble: {
    flexShrink: 1, maxWidth: "88%", backgroundColor: colors.surfaceSecondary, borderWidth: 1.5, borderColor: colors.brandPrimary,
    borderRadius: radius.lg, borderBottomLeftRadius: 6, padding: spacing.md,
  },
  agentName: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.6, color: colors.brandPrimary, marginBottom: 4 },
  agentHead: { flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 6, marginBottom: 4 },
  nudgeBubble: { borderStyle: "dashed", backgroundColor: "#FFF9F2" },
  nudgeTag: { fontFamily: fonts.regular, fontSize: 10.5, color: colors.muted, backgroundColor: colors.surfaceTertiary, paddingHorizontal: 7, paddingVertical: 2, borderRadius: radius.pill, overflow: "hidden" },
  thinking: { fontFamily: fonts.medium, fontSize: 13, color: colors.muted },
  dotThink: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.brandPrimary, opacity: 0.6 },
  safeLine: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  asked: { marginHorizontal: spacing.lg, marginTop: spacing.sm, backgroundColor: colors.warningSoft, borderRadius: radius.md, paddingVertical: spacing.sm, paddingHorizontal: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.sm },
  askedDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: colors.warning },
  askedText: { flex: 1, fontFamily: fonts.regular, fontSize: 12.5, color: colors.onSurface },
  retry: { height: 34, paddingHorizontal: spacing.mdl, borderRadius: radius.pill, backgroundColor: colors.brandPrimary, justifyContent: "center" },
  retryText: { fontFamily: fonts.semibold, fontSize: 12.5, color: "#FFFFFF" },
  askDiff: { height: 34, paddingHorizontal: spacing.md, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  askDiffText: { fontFamily: fonts.semibold, fontSize: 12.5, color: colors.muted },
  cellsRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingHorizontal: 2, marginBottom: spacing.sm },
  voteCell: { width: 16, height: 16, borderRadius: 4, borderWidth: 1.5, borderColor: colors.border, backgroundColor: colors.surfaceSecondary },
  cellsText: { fontFamily: fonts.semibold, fontSize: 12, color: colors.muted },
  why: { fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 17, color: colors.inkSoft },
  whyLabel: { fontFamily: fonts.semibold, color: colors.onSurface },
  userRow: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-end" },
  userBubble: {
    flexShrink: 1, maxWidth: "80%", backgroundColor: colors.paperDeep, borderWidth: 1, borderColor: colors.border,
    borderRadius: radius.lg, borderBottomLeftRadius: 6, padding: spacing.md,
  },
  mineBubble: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary, borderBottomLeftRadius: radius.lg, borderBottomRightRadius: 6 },
  sender: { fontFamily: fonts.semibold, fontSize: 11, color: colors.muted, marginBottom: 2 },
  bubbleText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.onSurface },
  mineText: { color: colors.onBrandPrimary },
  error: { fontFamily: fonts.regular, fontSize: 12, color: colors.error, paddingHorizontal: spacing.lg, paddingBottom: 4 },

  carousel: { marginTop: 2 },
  card: { width: 240, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1.5, borderColor: colors.hairSoft, overflow: "hidden" },
  cardLeading: { borderColor: colors.brandPrimary },
  cardTop: { backgroundColor: colors.surfaceInverse, padding: spacing.md, gap: 4, minHeight: 128, justifyContent: "flex-end", overflow: "hidden" },
  pills: { flexDirection: "row", gap: 6, position: "absolute", top: spacing.md, left: spacing.md, right: spacing.md },
  matchPill: {
    fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.8, textTransform: "uppercase", color: colors.onSurfaceInverse,
    backgroundColor: colors.overlay, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden",
  },
  topPill: { flexDirection: "row", alignItems: "center", gap: 4, backgroundColor: colors.brandPrimary, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill },
  topText: { fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.6, textTransform: "uppercase", color: colors.onBrandPrimary },
  cardTitle: { fontFamily: fonts.display, fontSize: 21, color: colors.onSurfaceInverse },
  cardSub: { fontFamily: fonts.medium, fontSize: 12, color: colors.onSurfaceInverse, opacity: 0.85 },
  cardBody: { padding: spacing.md, gap: spacing.sm },
  addrRow: { flexDirection: "row", alignItems: "center", gap: 4 },
  tableLine: { flex: 1, fontFamily: fonts.semibold, fontSize: 12 },
  addr: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted, flex: 1 },
  actions: { gap: spacing.sm },
  remindRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.sm, marginTop: spacing.sm },

  quickRow: { flexGrow: 0, maxHeight: 48 },
  quickContent: { paddingHorizontal: spacing.lg, gap: spacing.sm, alignItems: "center", paddingVertical: 6 },
  quick: { height: 34, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, justifyContent: "center" },
  quickText: { fontFamily: fonts.medium, fontSize: 12, color: colors.clayInk },
  composer: {
    flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingHorizontal: spacing.md, paddingVertical: spacing.sm,
    borderTopWidth: 1, borderTopColor: colors.hairSoft, backgroundColor: colors.surface,
  },
  tagBtn: { width: 42, height: 42, borderRadius: 21, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  tagText: { fontFamily: fonts.bold, fontSize: 16, color: colors.brandPrimary },
  input: {
    flex: 1, minHeight: 42, borderRadius: 21, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary,
    paddingHorizontal: spacing.lg, paddingVertical: 10, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface,
  },
  sendBtn: { width: 42, height: 42, borderRadius: 21, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
}));
