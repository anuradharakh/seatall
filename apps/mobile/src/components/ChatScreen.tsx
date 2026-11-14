import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  FlatList,
  ScrollView,
  Animated,
  Easing,
  Linking,
} from "react-native";

import { notifySignedOut } from "../services/authApi";
import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { AgainPrompt, Message, Place, PrivateChat, Reservation, User } from "../types";
import RichText from "./RichText";
import { priceLabel } from "../constants/price";
import { setAreaNearMe, stepPlanBudget } from "../services/chatApi";
import { AgentAvatar, Badge, Button, Caption, Chip, IconButton } from "./ui";
import { EventCard } from "./EventCard";
import { VenuePhoto } from "./VenuePhoto";

type Props = {
  selectedUser: User;
  starterText?: string;
  starterMoodId?: string | null;   // the saved mood that text came from: its words go to the agent with the first send
  onStarterTextConsumed?: () => void;
  // Open a plan's shared chat (after someone was invited from this private chat).
  onOpenSharedChat?: (conversationId: string, title: string) => void;
  // A past 1:1 chat to reopen (from the Messages hub): its history and the chat id to continue with.
  resume?: PrivateChat | null;
  onResumeConsumed?: () => void;
  // "Plan it again" on a past plan with no group: a fresh chat that opens with SeatAll's line; the first reply carries
  // the plan's id, so the server gives the agent the line and what it offered (app/chat/again.py)
  again?: AgainPrompt | null;
  onAgainConsumed?: () => void;
  onBack?: () => void;
};

type TraceStep = { id: number; text: string };

const SUGGESTIONS = ["Why this pick?", "Cheaper option", "Closer to me"];
// After event cards the venue buttons (cheaper, closer) make no sense: these send their words as they are.
const EVENT_SUGGESTIONS = ["Only the free ones", "Something more laid-back", "What about next weekend?"];

// Each chat is its own conversation on the backend. A fresh id per chat means old
// chats never bleed into new ones — SeatAll still knows your saved profile, but it
// doesn't assume you're continuing a previous conversation.
const newConversationId = () =>
  `chat_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;

export default function ChatScreen({
  selectedUser,
  starterText,
  starterMoodId,
  onStarterTextConsumed,
  onOpenSharedChat,
  resume,
  onResumeConsumed,
  again,
  onAgainConsumed,
  onBack,
}: Props) {
  const styles = useStyles();
  const { colors } = useTheme();
  const [text, setText] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [loading, setLoading] = useState(false);
  const [steps, setSteps] = useState<TraceStep[]>([]);

  // One id per chat; regenerated whenever the user starts a new chat.
  const [conversationId, setConversationId] = useState<string>(newConversationId);
  // The plan this chat is working on (from the last reply), so buttons can act on it directly.
  const [planId, setPlanId] = useState<string | null>(null);
  // the past plan SeatAll just offered to plan again, until the person's first reply
  const [againPlanId, setAgainPlanId] = useState<string | null>(null);
  const moodRef = useRef<{ id: string; ask: string } | null>(null);   // a mood's request waiting to be sent

  const welcome = (): Message => ({
    id: "welcome_user",
    sender: "agent",
    text: `Hi ${selectedUser.name}! Who's it with, when, and what's the mood? I'll find places that can actually seat you.`,
  });

  const [messages, setMessages] = useState<Message[]>([welcome()]);

  // Wipe this conversation and start a clean one (new backend thread, empty UI).
  const startNewChat = () => {
    setConversationId(newConversationId());
    setMessages([welcome()]);
    setPlaces([]);
    setSteps([]);
    setText("");
    setPlanId(null);
    setAgainPlanId(null);
  };

  useEffect(() => {
    if (!again) return;
    startNewChat();
    setMessages([{ id: `again_${again.planId}`, sender: "agent", text: again.line }]);
    setAgainPlanId(again.planId);
    onAgainConsumed?.();
  }, [again]);

  // Reopen a past private chat: same chat id, so SeatAll carries on with the same plan and memory.
  useEffect(() => {
    if (!resume) return;
    setConversationId(resume.thread_id);
    setPlanId(resume.plan_id);
    setMessages([welcome(), ...resume.messages
      .filter((m) => (m.text || "").trim())
      .map((m) => ({ id: `h_${m.id}`, sender: (m.sender_type === "user" ? "user" : "agent") as Message["sender"], text: m.text as string }))]);
    const lastCard = [...resume.messages].reverse().find((m) => (m.card as any)?.venues?.length);
    setPlaces(((lastCard?.card as any)?.venues as Place[]) ?? []);
    setSteps([]);
    setText("");
    onResumeConsumed?.();
  }, [resume]);

  useEffect(() => {
    if (starterText) {
      setText(starterText);
      moodRef.current = starterMoodId ? { id: starterMoodId, ask: starterText } : null;
      onStarterTextConsumed?.();
    }
  }, [starterText]);

  // Parse one SSE block ("data: {...}") and apply it.
  const applyEvent = (block: string) => {
    const dataLine = block.split("\n").find((l) => l.startsWith("data:"));
    if (!dataLine) return;
    const raw = dataLine.slice(5).trim();
    if (!raw) return;

    let evt: any;
    try {
      evt = JSON.parse(raw);
    } catch {
      return;
    }

    if (evt.type === "step") {
      setSteps((prev) => [...prev, { id: prev.length, text: evt.text }]);
    } else if (evt.type === "result") {
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}_agent`, sender: "agent", text: evt.reply, sharedChat: evt.shared_chat },
      ]);
      if (evt.plan_id) setPlanId(evt.plan_id);
      // Only replace the carousel when this turn actually returned venues.
      // Follow-ups ("why this one?") return none — keep the cards on screen.
      if (evt.places && evt.places.length) setPlaces(evt.places);
    } else if (evt.type === "error") {
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}_err`, sender: "agent", text: evt.text || "Something went wrong." },
      ]);
    }
  };

  // The suggestion buttons do their part in code (not left to the model to read the text), then ask SeatAll:
  //   "Cheaper option" lowers the plan's budget, "Closer to me" sets the area to the person's home area,
  //   "Why this pick?" names the venue it is about.
  const onSuggestion = async (s: string) => {
    if (s === "Why this pick?" && places[0]?.name) {
      sendMessage(`Why this pick? (${places[0].name})`);
      return;
    }
    if (s === "Closer to me" && planId) {
      const r = await setAreaNearMe(selectedUser.user_id, planId).catch(() => null);
      if (r?.area) {
        sendMessage(`Closer to me (area is now ${r.area})`);
        return;
      }
    }
    if (s === "Cheaper option" && planId) {
      const r = await stepPlanBudget(selectedUser.user_id, planId, "cheaper").catch(() => null);
      if (r) {
        // Tell SeatAll it is already saved, so it ranks at this budget instead of lowering it again.
        const now = "$".repeat(r.budget_tier);
        sendMessage(r.budget_tier < r.was ? `Cheaper option (budget is now ${now})` : `Cheaper option (budget is already ${now}, the lowest)`);
        return;
      }
    }
    sendMessage(s);
  };

  const sendMessage = async (override?: string) => {
    const outgoing = (override ?? text).trim();
    if (!outgoing) return;

    setMessages((prev) => [
      ...prev,
      { id: Date.now().toString(), sender: "user", text: outgoing },
    ]);
    setText("");
    setSteps([]);
    setLoading(true);
    const againFor = againPlanId;
    setAgainPlanId(null);
    // sent once, and only if the request itself is still in what they send
    const moodFor = moodRef.current && outgoing.includes(moodRef.current.ask) ? moodRef.current.id : null;
    moodRef.current = null;

    try {
      const res = await fetch(`${API_BASE_URL}/chat/stream`, {
        method: "POST",
        credentials: "include",                     // the session cookie says who is sending (the user_id in the body is ignored)
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          group_id: conversationId,
          user_id: selectedUser.user_id,
          message: outgoing,
          ...(againFor ? { again_plan_id: againFor } : {}),
          ...(moodFor ? { mood_id: moodFor } : {}),
          // Where this device is right now, so "tomorrow" / "next Thursday" resolve
          // on the user's calendar even when they're planning from another zone.
          user_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        }),
      });

      if (res.status === 401) { notifySignedOut(); return; }       // the session ended: back to the sign-in screen
      // Streaming path (web / any client whose fetch exposes a readable body).
      const reader = (res as any).body?.getReader?.();
      if (reader) {
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let idx: number;
          while ((idx = buffer.indexOf("\n\n")) >= 0) {
            const block = buffer.slice(0, idx);
            buffer = buffer.slice(idx + 2);
            if (block.trim()) applyEvent(block);
          }
        }
        if (buffer.trim()) applyEvent(buffer);
      } else {
        // Fallback: read the whole SSE payload at once (steps won't be live).
        const body = await res.text();
        body.split("\n\n").forEach((b) => {
          if (b.trim()) applyEvent(b);
        });
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}_error`,
          sender: "agent",
          text: "Could not reach the backend. Check API URL and server.",
        },
      ]);
    } finally {
      setLoading(false);
      setSteps([]);
    }
  };

  // Stay at the newest message (see GroupChatScreen: on the web set the scroll element's position directly).
  const listRef = useRef<FlatList<Message>>(null);
  const toEnd = useCallback(() => {
    setTimeout(() => {
      const node = (listRef.current as any)?.getScrollableNode?.();
      if (node && typeof node.scrollHeight === "number") node.scrollTop = node.scrollHeight;
      else listRef.current?.scrollToEnd({ animated: false });
    }, 0);
  }, []);
  useEffect(() => { toEnd(); }, [messages.length, steps.length, places, loading, toEnd]);

  return (
    <View style={styles.screen}>
      {/* Header: your private planner */}
      <View style={styles.header}>
        {onBack ? <IconButton icon="arrow-left" onPress={onBack} testID="concierge-back" /> : null}
        <AgentAvatar size={36} />
        <View style={{ flex: 1 }}>
          <Text style={styles.title} numberOfLines={1}>SeatAll Concierge</Text>
          <Caption numberOfLines={1}>Your private planner · planning as {selectedUser.name}</Caption>
        </View>
        <Button title="New chat" variant="outline" small icon="plus" onPress={startNewChat} disabled={loading} />
      </View>

      <FlatList
        ref={listRef}
        style={styles.thread}
        data={messages}
        keyExtractor={(item) => item.id}
        contentContainerStyle={styles.threadContent}
        onContentSizeChange={toEnd}
        renderItem={({ item }) => <Bubble message={item} onOpenSharedChat={onOpenSharedChat} />}
        ListFooterComponent={
          <>
            {loading && <ThinkingTrace steps={steps} />}

            {places.length > 0 && (
              <ScrollView
                horizontal
                style={styles.carousel}
                contentContainerStyle={styles.carouselContent}
                showsHorizontalScrollIndicator={false}
              >
                {places.slice(0, 5).map((p, i) => (
                  p.kind === "event"
                    ? <EventCard key={p.option_id || `${p.name}-${i}`} v={p} />
                    : <VenueCard key={p.place_id} place={p} index={i} />
                ))}
              </ScrollView>
            )}

            {places.length > 0 && !loading && (
              <View style={styles.suggestions}>
                {(places[0]?.kind === "event" ? EVENT_SUGGESTIONS : SUGGESTIONS).map((s) => (
                  <Chip key={s} label={s} tone="white" onPress={() => (places[0]?.kind === "event" ? sendMessage(s) : onSuggestion(s))} />
                ))}
              </View>
            )}
          </>
        }
      />

      {/* Composer */}
      <View style={styles.composer}>
        <TextInput
          style={styles.input}
          placeholder="Ask SeatAll…"
          value={text}
          onChangeText={setText}
          placeholderTextColor={colors.faint}
          onSubmitEditing={() => sendMessage()}
          returnKeyType="send"
          blurOnSubmit={false}
          editable={!loading}
        />
        <Pressable
          style={[styles.sendBtn, (loading || !text.trim()) && { opacity: 0.4 }]}
          onPress={() => sendMessage()}
          disabled={loading}
          accessibilityLabel="Send"
        >
          <Feather name="arrow-up" size={18} color={colors.onBrandPrimary} />
        </Pressable>
      </View>
    </View>
  );
}

function Bubble({ message, onOpenSharedChat }: {
  message: Message;
  onOpenSharedChat?: (conversationId: string, title: string) => void;
}) {
  const styles = useStyles();
  const { colors } = useTheme();
  const isUser = message.sender === "user";
  if (isUser) {
    return (
      <View style={[styles.bubble, styles.userBubble]}>
        <Text style={[styles.bubbleText, styles.userBubbleText]}>{message.text}</Text>
      </View>
    );
  }
  return (
    <View style={styles.agentRow}>
      <AgentAvatar size={30} />
      <View style={[styles.bubble, styles.agentBubble]}>
        <Text style={styles.agentName}>@SeatAll</Text>
        <RichText text={message.text} style={styles.bubbleText} />
        {!!message.sharedChat && !!onOpenSharedChat && (
          <Pressable
            style={styles.sharedChatButton}
            accessibilityRole="button"
            onPress={() => onOpenSharedChat(message.sharedChat!.conversation_id, `Plan with ${message.sharedChat!.with.join(" & ")}`)}
          >
            <Text style={styles.sharedChatButtonText}>Continue in the shared chat with {message.sharedChat.with.join(" & ")}</Text>
            <Feather name="arrow-right" size={14} color={colors.onBrandPrimary} />
          </Pressable>
        )}
      </View>
    </View>
  );
}

function ThinkingTrace({ steps }: { steps: TraceStep[] }) {
  const styles = useStyles();
  const { colors } = useTheme();
  const pulse = useRef(new Animated.Value(0.3)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, {
          toValue: 1,
          duration: 600,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
        Animated.timing(pulse, {
          toValue: 0.3,
          duration: 600,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [pulse]);

  // Real steps stream in from the backend; show a placeholder until the first lands.
  const shown: TraceStep[] = steps.length
    ? steps
    : [{ id: -1, text: "Getting started…" }];

  return (
    <View style={[styles.agentRow, { marginTop: spacing.md }]}>
      <AgentAvatar size={30} />
      <View style={[styles.bubble, styles.agentBubble]}>
        <Text style={styles.agentName}>SeatAll is thinking…</Text>
        {shown.map((s, i) => {
          const isActive = i === shown.length - 1;
          return (
            <View key={s.id} style={styles.traceRow}>
              <View style={[styles.traceDotWrap, !isActive && styles.traceDotWrapDone]}>
                {isActive ? (
                  <Animated.View style={[styles.traceDot, { opacity: pulse }]} />
                ) : (
                  <Feather name="check" size={10} color={colors.success} />
                )}
              </View>
              <Text style={[styles.traceText, !isActive && styles.traceTextDone]}>
                {s.text}
              </Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

function VenueCard({ place, index }: { place: Place; index: number }) {
  const styles = useStyles();
  const { colors } = useTheme();
  const isTop = index === 0;
  const meta = [place.rating != null ? `★ ${place.rating}` : null, priceLabel(place.price_level)].filter(Boolean).join(" · ");
  return (
    <View style={[styles.card, isTop && styles.cardTopPick]}>
      {/* the place's photo behind its name; without one, the dark tile */}
      <View style={styles.cardTop}>
        <VenuePhoto placeId={place.place_id} width={480} shade />
        <View style={styles.pills}>
          <Text style={styles.matchPill}>
            {place.group_match_score != null ? `${place.group_match_score}% match` : isTop ? "Top pick" : "Match"}
          </Text>
        </View>
        <Text style={styles.cardTitle} numberOfLines={1}>{place.name}</Text>
        <Text style={styles.cardSub} numberOfLines={1}>{meta}</Text>
      </View>
      <View style={styles.cardBody}>
        {!!place.address && (
          <View style={styles.cardAddr}>
            <Feather name="map-pin" size={11} color={colors.faint} />
            <Text style={styles.cardAddrText} numberOfLines={1}>{place.address}</Text>
          </View>
        )}
        {!!place.reservation && <ReservationRow reservation={place.reservation} />}
      </View>
    </View>
  );
}

function ReservationRow({ reservation }: { reservation: Reservation }) {
  const styles = useStyles();
  const { status, for_time, opentable_search_url } = reservation;
  const label =
    status === "reservable"
      ? for_time
        ? `Reservable · ${for_time}`
        : "Reservable"
      : status === "walk_in_only"
      ? "Walk-in only"
      : "Check availability";
  const canBook = status !== "walk_in_only" && !!opentable_search_url;
  const tone = status === "reservable" ? "green" : status === "walk_in_only" ? "sand" : "amber";

  return (
    <View style={styles.resvRow}>
      <Badge label={label} tone={tone} />
      {canBook && (
        <Button small variant="outline" title="Book on OpenTable" onPress={() => Linking.openURL(opentable_search_url!)} />
      )}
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

  thread: { flex: 1 },
  threadContent: { padding: spacing.lg, paddingBottom: spacing.md, gap: spacing.md },

  bubble: { maxWidth: "88%", borderRadius: radius.lg, padding: spacing.md },
  agentRow: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-end" },
  agentBubble: {
    flexShrink: 1, backgroundColor: colors.surfaceSecondary, borderWidth: 1.5, borderColor: colors.brandPrimary, borderBottomLeftRadius: 6,
  },
  userBubble: { alignSelf: "flex-end", backgroundColor: colors.brandPrimary, borderBottomRightRadius: 6, maxWidth: "80%" },
  agentName: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.6, color: colors.brandPrimary, marginBottom: 4 },
  sharedChatButton: {
    marginTop: 10, alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6,
    backgroundColor: colors.brandPrimary, borderRadius: radius.pill, paddingVertical: 8, paddingHorizontal: 14,
  },
  sharedChatButtonText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.onBrandPrimary },
  bubbleText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.onSurface, letterSpacing: -0.1 },
  userBubbleText: { color: colors.onBrandPrimary },

  // Thinking trace
  traceRow: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 4 },
  traceDotWrap: { width: 16, height: 16, borderRadius: 8, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" },
  traceDotWrapDone: { backgroundColor: colors.successSoft },
  traceDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.warning },
  traceText: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  traceTextDone: { color: colors.inkSoft },

  // Carousel
  carousel: { marginTop: spacing.md, marginHorizontal: -spacing.lg },
  carouselContent: { paddingHorizontal: spacing.lg, gap: spacing.md },
  card: { width: 240, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1.5, borderColor: colors.hairSoft, overflow: "hidden" },
  cardTopPick: { borderColor: colors.brandPrimary },
  cardTop: { backgroundColor: colors.surfaceInverse, padding: spacing.md, gap: 4, minHeight: 128, justifyContent: "flex-end", overflow: "hidden" },
  pills: { flexDirection: "row", gap: 6, position: "absolute", top: spacing.md, left: spacing.md, right: spacing.md },
  matchPill: {
    fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.8, textTransform: "uppercase", color: colors.onSurfaceInverse,
    backgroundColor: colors.overlay, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden",
  },
  cardTitle: { fontFamily: fonts.display, fontSize: 21, color: colors.onSurfaceInverse },
  cardSub: { fontFamily: fonts.medium, fontSize: 12, color: colors.onSurfaceInverse, opacity: 0.85 },
  cardBody: { padding: spacing.md, gap: spacing.sm },
  cardAddr: { flexDirection: "row", alignItems: "center", gap: 4 },
  cardAddrText: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted, flex: 1 },
  resvRow: { gap: spacing.sm, alignItems: "flex-start" },

  // Suggestions
  suggestions: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, marginTop: spacing.md },

  // Composer
  composer: {
    flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingHorizontal: spacing.md, paddingVertical: spacing.sm,
    borderTopWidth: 1, borderTopColor: colors.hairSoft, backgroundColor: colors.surface,
  },
  input: {
    flex: 1, minHeight: 42, borderRadius: 21, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary,
    paddingHorizontal: spacing.lg, paddingVertical: 10, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface,
  },
  sendBtn: { width: 42, height: 42, borderRadius: 21, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
}));
