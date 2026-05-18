import React, { useState } from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  FlatList,
  SafeAreaView,
  StyleSheet,
  ScrollView,
} from "react-native";

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL;

type Message = {
  id: string;
  sender: "user" | "agent";
  text: string;
};

export default function App() {
  const [text, setText] = useState("");
  const [messages, setMessages] = useState<Message[]>([
    {
      id: "welcome",
      sender: "agent",
      text: "Hey 👋 I’m SeatAll — I can help your group discover restaurants, events, and plans together."
    },
  ]);

  const [places, setPlaces] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  const sendMessage = async () => {
    if (!text.trim()) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      sender: "user",
      text,
    };

    setMessages((prev) => [...prev, userMessage]);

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
          user_id: "friend_1",
          message: userMessage.text,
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
    } catch (err) {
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
    <SafeAreaView style={styles.container}>
      <Text style={styles.header}>SeatAll Chat POC</Text>

      <FlatList
        style={styles.chat}
        data={messages}
        keyExtractor={(item) => item.id}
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
        <ScrollView horizontal style={styles.carousel}>
          {places.slice(0, 5).map((p) => (
            <View key={p.place_id} style={styles.card}>
              <Text style={styles.cardTitle}>{p.name}</Text>

              <Text>
                {p.rating ? `⭐ ${p.rating}` : "No rating"}
              </Text>

              <Text>
                {p.price_level || "Price unknown"}
              </Text>

              <Text numberOfLines={2}>
                {p.address}
              </Text>
            </View>
          ))}
        </ScrollView>
      )}

      <View style={styles.inputRow}>
        <TextInput
          style={styles.input}
          placeholder="Ask for restaurants..."
          value={text}
          onChangeText={setText}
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
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    padding: 16,
    backgroundColor: "#fff",
  },

  header: {
    fontSize: 22,
    fontWeight: "700",
    marginBottom: 12,
  },

  chat: {
    flex: 1,
  },

  bubble: {
    padding: 12,
    marginVertical: 6,
    borderRadius: 14,
    maxWidth: "85%",
  },

  userBubble: {
    backgroundColor: "#DCFCE7",
    alignSelf: "flex-end",
  },

  agentBubble: {
    backgroundColor: "#F3F4F6",
    alignSelf: "flex-start",
  },

  bubbleText: {
    fontSize: 15,
  },

  inputRow: {
    flexDirection: "row",
    gap: 8,
    alignItems: "center",
    marginTop: 8,
  },

  input: {
    flex: 1,
    borderWidth: 1,
    borderColor: "#D1D5DB",
    borderRadius: 12,
    padding: 12,
  },

  button: {
    backgroundColor: "#111827",
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderRadius: 12,
  },

  buttonText: {
    color: "#fff",
    fontWeight: "600",
  },

  carousel: {
    maxHeight: 150,
    marginVertical: 8,
  },

  card: {
    width: 220,
    padding: 12,
    marginRight: 10,
    borderRadius: 14,
    backgroundColor: "#F9FAFB",
    borderWidth: 1,
    borderColor: "#E5E7EB",
  },

  cardTitle: {
    fontWeight: "700",
    marginBottom: 6,
  },
});