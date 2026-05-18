import React, { useEffect, useState } from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  FlatList,
  ScrollView,
  StyleSheet,
} from "react-native";

import { API_BASE_URL } from "../constants/api";
import { COLORS } from "../constants/colors";
import { Message, Place, User } from "../types";

type Props = {
  selectedUser: User;
  starterText?: string;
  onStarterTextConsumed?: () => void;
};

export default function ChatScreen({
  selectedUser,
  starterText,
  onStarterTextConsumed,
}: Props) {
  const [text, setText] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [loading, setLoading] = useState(false);

  const [messages, setMessages] = useState<Message[]>([
    {
      id: "welcome_user",
      sender: "agent",
      text: `Hi ${selectedUser.name}, I’m SeatAll. What kind of outing should we plan?`,
    },
  ]);

  useEffect(() => {
    if (starterText) {
      setText(starterText);
      onStarterTextConsumed?.();
    }
  }, [starterText]);

  const sendMessage = async () => {
    if (!text.trim()) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      sender: "user",
      text,
    };

    setMessages((prev) => [...prev, userMessage]);

    const currentText = text;

    setText("");
    setLoading(true);

    try {
      const res = await fetch(`${API_BASE_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          group_id: "demo_group",
          user_id: selectedUser.user_id,
          message: currentText,
        }),
      });

      const data = await res.json();

      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}_agent`,
          sender: "agent",
          text: data.reply,
        },
      ]);

      setPlaces(data.places || []);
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
    }
  };

  return (
    <>
      {/* <View style={styles.chatHeader}>
        <Text style={styles.kicker}>FRIENDS CHAT</Text>

        <Text style={styles.chatTitle}>
          Planning as {selectedUser.name}
        </Text>
      </View> */}

      <FlatList
        style={styles.chat}
        data={messages}
        keyExtractor={(item) => item.id}
        contentContainerStyle={{ paddingBottom: 12 }}
        renderItem={({ item }) => (
          <View
            style={[
              styles.bubble,
              item.sender === "user"
                ? styles.userBubble
                : styles.agentBubble,
            ]}
          >
            <Text style={styles.bubbleText}>{item.text}</Text>
          </View>
        )}
      />

      {places.length > 0 && (
        <ScrollView
          horizontal
          style={styles.carousel}
          showsHorizontalScrollIndicator={false}
        >
          {places.slice(0, 5).map((p) => (
            <View key={p.place_id} style={styles.placeCard}>
              <View style={styles.matchBadge}>
                <Text style={styles.matchText}>Match</Text>
              </View>

              <Text style={styles.cardTitle}>{p.name}</Text>

              <Text style={styles.cardMeta}>
                {p.rating ? `⭐ ${p.rating}` : "No rating"} •{" "}
                {p.price_level || "Price unknown"}
              </Text>

              <Text numberOfLines={2} style={styles.cardAddress}>
                {p.address}
              </Text>
            </View>
          ))}
        </ScrollView>
      )}

      <View style={styles.inputRow}>
       <TextInput
          style={styles.input}
          placeholder="Ask SeatAll..."
          value={text}
          onChangeText={setText}
          placeholderTextColor="#9CA3AF"
          onSubmitEditing={sendMessage}
          returnKeyType="send"
          blurOnSubmit={false}
        />

        <Pressable
          style={styles.button}
          onPress={sendMessage}
          disabled={loading}
        >
          <Text style={styles.buttonText}>
            {loading ? "..." : "Send"}
          </Text>
        </Pressable>
      </View>
    </>
  );
}

const styles = StyleSheet.create({
  chatHeader: {
    marginBottom: 8,
  },

  kicker: {
    fontSize: 11,
    fontWeight: "800",
    color: COLORS.primary,
    letterSpacing: 1.2,
    marginBottom: 12,
  },

  chatTitle: {
    fontSize: 28,
    color: COLORS.text,
    fontFamily: "Georgia",
  },

  chat: {
    flex: 1,
  },

  bubble: {
    padding: 14,
    marginVertical: 6,
    borderRadius: 18,
    maxWidth: "84%",
  },

  userBubble: {
    backgroundColor: "#E8F8E8",
    alignSelf: "flex-end",
  },

  agentBubble: {
    backgroundColor: "#FFFFFF",
    alignSelf: "flex-start",
    borderWidth: 1,
    borderColor: COLORS.border,
  },

  bubbleText: {
    fontSize: 15,
    color: COLORS.text,
    lineHeight: 22,
  },

  carousel: {
    maxHeight: 165,
    marginVertical: 10,
  },

  placeCard: {
    width: 240,
    backgroundColor: "#fff",
    borderRadius: 22,
    padding: 16,
    marginRight: 12,
    borderWidth: 1,
    borderColor: COLORS.border,
  },

  matchBadge: {
    alignSelf: "flex-start",
    backgroundColor: COLORS.primary,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
    marginBottom: 10,
  },

  matchText: {
    color: "#fff",
    fontWeight: "700",
    fontSize: 12,
  },

  cardTitle: {
    fontSize: 18,
    fontWeight: "800",
    color: COLORS.text,
    marginBottom: 6,
  },

  cardMeta: {
    color: COLORS.primary,
    fontWeight: "700",
    marginBottom: 6,
  },

  cardAddress: {
    color: COLORS.muted,
    lineHeight: 20,
  },

  inputRow: {
    flexDirection: "row",
    gap: 8,
    alignItems: "center",
    marginTop: 8,
    marginBottom: 72,
  },

  input: {
    flex: 1,
    backgroundColor: "#fff",
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 16,
    padding: 14,
    fontSize: 15,
    color: COLORS.text,
  },

  button: {
    backgroundColor: COLORS.primary,
    paddingHorizontal: 18,
    paddingVertical: 14,
    borderRadius: 16,
  },

  buttonText: {
    color: "#fff",
    fontWeight: "800",
  },
});