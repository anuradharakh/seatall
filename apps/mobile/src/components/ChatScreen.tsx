import React, { useEffect, useRef, useState } from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  FlatList,
  ScrollView,
  StyleSheet,
  Animated,
  Easing,
  Linking,
} from "react-native";

import { API_BASE_URL } from "../constants/api";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { Message, Place, PrivateChat, Reservation, User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import RichText from "./RichText";
import { priceLabel } from "../constants/price";
import { setAreaNearMe, stepPlanBudget } from "../services/chatApi";
import PhotoPlaceholder from "./PhotoPlaceholder";
import { SparkleIcon, ArrowRightIcon, StarIcon, PinIcon, CheckIcon } from "./Icons";

type Props = {
  selectedUser: User;
  starterText?: string;
  onStarterTextConsumed?: () => void;
  // Open a plan's shared chat (after someone was invited from this private chat).
  onOpenSharedChat?: (conversationId: string, title: string) => void;
  // A past 1:1 chat to reopen (from the Messages hub): its history and the chat id to continue with.
  resume?: PrivateChat | null;
  onResumeConsumed?: () => void;
};

type TraceStep = { id: number; text: string };

const SUGGESTIONS = ["Why this pick?", "Cheaper option", "Closer to me"];
const CARD_TONES = ["sage", "rose", "warm", "clay", "dim"] as const;

// Each chat is its own conversation on the backend. A fresh id per chat means old
// chats never bleed into new ones — SeatAll still knows your saved profile, but it
// doesn't assume you're continuing a previous conversation.
const newConversationId = () =>
  `chat_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;

export default function ChatScreen({
  selectedUser,
  starterText,
  onStarterTextConsumed,
  onOpenSharedChat,
  resume,
  onResumeConsumed,
}: Props) {
  const [text, setText] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [loading, setLoading] = useState(false);
  const [steps, setSteps] = useState<TraceStep[]>([]);

  // One id per chat; regenerated whenever the user starts a new chat.
  const [conversationId, setConversationId] = useState<string>(newConversationId);
  // The plan this chat is working on (from the last reply), so buttons can act on it directly.
  const [planId, setPlanId] = useState<string | null>(null);

  const welcome = (): Message => ({
    id: "welcome_user",
    sender: "agent",
    text: `Hi ${selectedUser.name}, I'm SeatAll. What kind of outing should we plan?`,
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
  };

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

    try {
      const res = await fetch(`${API_BASE_URL}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          group_id: conversationId,
          user_id: selectedUser.user_id,
          message: outgoing,
          // Where this device is right now, so "tomorrow" / "next Thursday" resolve
          // on the user's calendar even when they're planning from another zone.
          user_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        }),
      });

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

  return (
    <View style={styles.screen}>
      {/* Context strip */}
      <View style={styles.context}>
        <View>
          <Text style={styles.contextTitle}>New plan</Text>
          <Text style={styles.contextSub}>Planning as {selectedUser.name}</Text>
        </View>
        <View style={styles.contextRight}>
          <Pressable
            onPress={startNewChat}
            disabled={loading}
            style={[styles.newChatBtn, loading && styles.newChatBtnDisabled]}
          >
            <Text style={styles.newChatText}>New chat</Text>
          </Pressable>
          <Avatar name={selectedUser.name} size={30} tone="clay" />
        </View>
      </View>

      <FlatList
        style={styles.thread}
        data={messages}
        keyExtractor={(item) => item.id}
        contentContainerStyle={styles.threadContent}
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
                  <VenueCard key={p.place_id} place={p} index={i} />
                ))}
              </ScrollView>
            )}

            {places.length > 0 && !loading && (
              <View style={styles.suggestions}>
                {SUGGESTIONS.map((s) => (
                  <Pressable key={s} onPress={() => onSuggestion(s)}>
                    <Chip variant="ghost">{s}</Chip>
                  </Pressable>
                ))}
              </View>
            )}
          </>
        }
      />

      {/* Input pill */}
      <View style={styles.inputWrap}>
        <View style={styles.inputPill}>
          <TextInput
            style={styles.input}
            placeholder="Ask SeatAll…"
            value={text}
            onChangeText={setText}
            placeholderTextColor={COLORS.faint}
            onSubmitEditing={() => sendMessage()}
            returnKeyType="send"
            blurOnSubmit={false}
            editable={!loading}
          />
          <Pressable
            style={styles.sendBtn}
            onPress={() => sendMessage()}
            disabled={loading}
          >
            <ArrowRightIcon color="#fff" size={16} />
          </Pressable>
        </View>
      </View>
    </View>
  );
}

function Bubble({ message, onOpenSharedChat }: {
  message: Message;
  onOpenSharedChat?: (conversationId: string, title: string) => void;
}) {
  const isUser = message.sender === "user";
  return (
    <View
      style={[
        styles.bubble,
        isUser ? styles.userBubble : styles.agentBubble,
      ]}
    >
      {!isUser && (
        <View style={styles.bubbleBrand}>
          <SparkleIcon color={COLORS.primary} size={12} />
          <Text style={styles.bubbleBrandText}>SeatAll</Text>
        </View>
      )}
      {isUser ? (
        <Text style={[styles.bubbleText, styles.userBubbleText]}>{message.text}</Text>
      ) : (
        <RichText text={message.text} style={styles.bubbleText} />
      )}
      {!!message.sharedChat && !!onOpenSharedChat && (
        <Pressable
          style={styles.sharedChatButton}
          accessibilityRole="button"
          onPress={() => onOpenSharedChat(message.sharedChat!.conversation_id, `Plan with ${message.sharedChat!.with.join(" & ")}`)}
        >
          <Text style={styles.sharedChatButtonText}>Continue in the shared chat with {message.sharedChat.with.join(" & ")}</Text>
          <ArrowRightIcon color={COLORS.card} size={14} />
        </Pressable>
      )}
    </View>
  );
}

function ThinkingTrace({ steps }: { steps: TraceStep[] }) {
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
    <View style={styles.trace}>
      <View style={styles.bubbleBrand}>
        <SparkleIcon color={COLORS.primary} size={12} />
        <Text style={styles.bubbleBrandText}>SeatAll is thinking…</Text>
      </View>
      {shown.map((s, i) => {
        const isActive = i === shown.length - 1;
        return (
          <View key={s.id} style={styles.traceRow}>
            <View style={[styles.traceDotWrap, !isActive && styles.traceDotWrapDone]}>
              {isActive ? (
                <Animated.View style={[styles.traceDot, { opacity: pulse }]} />
              ) : (
                <CheckIcon color={COLORS.good} size={10} />
              )}
            </View>
            <Text style={[styles.traceText, !isActive && styles.traceTextDone]}>
              {s.text}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

function VenueCard({ place, index }: { place: Place; index: number }) {
  const isTop = index === 0;
  const tone = CARD_TONES[index % CARD_TONES.length];
  return (
    <View style={[styles.card, isTop && styles.cardTop]}>
      <PhotoPlaceholder label="venue" tone={tone} radius={0} style={styles.cardPhoto} />
      <View style={styles.cardBody}>
        <View style={styles.cardChipRow}>
          <Chip variant={isTop ? "clay" : "solid"} size="sm">
            {place.group_match_score != null
              ? `${place.group_match_score}% match`
              : isTop
              ? "Top pick"
              : "Match"}
          </Chip>
        </View>
        <Text style={styles.cardTitle} numberOfLines={1}>
          {place.name}
        </Text>
        <View style={styles.cardMeta}>
          {place.rating != null && (
            <>
              <StarIcon color={COLORS.amber} size={12} />
              <Text style={styles.cardMetaText}> {place.rating} · </Text>
            </>
          )}
          <Text style={styles.cardMetaText}>{priceLabel(place.price_level)}</Text>
        </View>
        {!!place.address && (
          <View style={styles.cardAddr}>
            <PinIcon color={COLORS.faint} size={11} />
            <Text style={styles.cardAddrText} numberOfLines={1}>
              {" "}
              {place.address}
            </Text>
          </View>
        )}
        {!!place.reservation && <ReservationRow reservation={place.reservation} />}
      </View>
    </View>
  );
}

function ReservationRow({ reservation }: { reservation: Reservation }) {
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
  const dotColor =
    status === "reservable"
      ? COLORS.primary
      : status === "walk_in_only"
      ? COLORS.faint
      : COLORS.amber;

  return (
    <View style={styles.resvRow}>
      <View style={[styles.resvDot, { backgroundColor: dotColor }]} />
      <Text style={styles.resvText}>{label}</Text>
      {canBook && (
        <Pressable
          onPress={() => Linking.openURL(opentable_search_url!)}
          style={styles.resvBtn}
        >
          <Text style={styles.resvBtnText}>Book on OpenTable</Text>
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },

  context: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 18,
    paddingTop: 4,
    paddingBottom: 10,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: COLORS.hairSoft,
  },
  contextTitle: { fontFamily: FONT.semibold, fontSize: 14, color: COLORS.text },
  contextSub: { fontFamily: FONT.regular, fontSize: 11, color: COLORS.muted, marginTop: 1 },
  contextRight: { flexDirection: "row", alignItems: "center", gap: 10 },
  newChatBtn: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: COLORS.border,
    backgroundColor: COLORS.card,
  },
  newChatBtnDisabled: { opacity: 0.5 },
  newChatText: { fontFamily: FONT.semibold, fontSize: 12, color: COLORS.primary },

  thread: { flex: 1 },
  threadContent: { padding: 16, paddingBottom: 12, gap: 10 },

  bubble: {
    maxWidth: "88%",
    borderRadius: 18,
    paddingVertical: 11,
    paddingHorizontal: 14,
  },
  agentBubble: {
    alignSelf: "flex-start",
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderBottomLeftRadius: 6,
  },
  userBubble: {
    alignSelf: "flex-end",
    backgroundColor: COLORS.primary,
    borderBottomRightRadius: 6,
  },
  bubbleBrand: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginBottom: 4,
  },
  bubbleBrandText: {
    fontFamily: FONT.bold,
    fontSize: 10.5,
    color: COLORS.primary,
    letterSpacing: 1,
    textTransform: "uppercase",
  },
  sharedChatButton: {
    marginTop: 10,
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.primary,
    borderRadius: 999,
    paddingVertical: 8,
    paddingHorizontal: 14,
  },
  sharedChatButtonText: {
    fontFamily: FONT.semibold,
    fontSize: 13,
    color: COLORS.card,
  },
  bubbleText: {
    fontFamily: FONT.regular,
    fontSize: 14,
    lineHeight: 20,
    color: COLORS.text,
    letterSpacing: -0.1,
  },
  userBubbleText: { color: "#fff" },

  // Thinking trace
  trace: {
    alignSelf: "flex-start",
    maxWidth: "88%",
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 18,
    borderBottomLeftRadius: 6,
    paddingVertical: 12,
    paddingHorizontal: 14,
    marginTop: 10,
  },
  traceRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingVertical: 4,
  },
  traceDotWrap: {
    width: 16,
    height: 16,
    borderRadius: 8,
    backgroundColor: COLORS.cream,
    alignItems: "center",
    justifyContent: "center",
  },
  traceDotWrapDone: { backgroundColor: COLORS.goodSoft },
  traceDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: COLORS.amber,
  },
  traceText: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted },
  traceTextDone: { color: COLORS.inkSoft },

  // Carousel
  carousel: { marginTop: 14, marginHorizontal: -16 },
  carouselContent: { paddingHorizontal: 16, gap: 10 },
  card: {
    width: 200,
    backgroundColor: COLORS.card,
    borderRadius: 18,
    borderWidth: 1,
    borderColor: COLORS.border,
    overflow: "hidden",
  },
  cardTop: {
    borderColor: COLORS.primary,
    borderWidth: 2,
    shadowColor: COLORS.primary,
    shadowOpacity: 0.18,
    shadowRadius: 20,
    shadowOffset: { width: 0, height: 8 },
    elevation: 4,
  },
  cardPhoto: { height: 96, width: "100%" },
  cardBody: { padding: 12 },
  cardChipRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  cardTitle: {
    fontFamily: FONT.display,
    fontSize: 17,
    color: COLORS.text,
    marginTop: 8,
    letterSpacing: -0.2,
  },
  cardMeta: { flexDirection: "row", alignItems: "center", marginTop: 4 },
  cardMetaText: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted },
  cardAddr: { flexDirection: "row", alignItems: "center", marginTop: 4 },
  cardAddrText: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.faint, flex: 1 },
  resvRow: { flexDirection: "row", alignItems: "center", marginTop: 8, gap: 6 },
  resvDot: { width: 7, height: 7, borderRadius: 999 },
  resvText: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.muted },
  resvBtn: {
    marginLeft: "auto",
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  resvBtnText: { fontFamily: FONT.semibold, fontSize: 11, color: COLORS.primary },

  // Suggestions
  suggestions: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 12 },

  // Input
  inputWrap: {
    paddingHorizontal: 14,
    paddingTop: 10,
    paddingBottom: 84,
    backgroundColor: COLORS.bg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: COLORS.hairSoft,
  },
  inputPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 999,
    paddingLeft: 16,
    paddingRight: 6,
    paddingVertical: 6,
  },
  input: {
    flex: 1,
    fontFamily: FONT.regular,
    fontSize: 14,
    color: COLORS.text,
    paddingVertical: 6,
  },
  sendBtn: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
  },
});
