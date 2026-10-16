import React, { useCallback, useEffect, useState } from "react";
import { View, Text, TextInput, Pressable, ScrollView, StyleSheet } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { AvatarTone } from "../constants/colors";
import { addFriend, createGroup, getFriends, getGroups, searchUsers } from "../services/chatApi";
import { FriendPerson, MyGroup, Person, User } from "../types";
import Avatar from "./Avatar";
import Chip from "./Chip";
import { ArrowRightIcon, PlusIcon } from "./Icons";

type Props = {
  user: User;
  onOpenGroup: (group: MyGroup) => void;
};

const TONES: AvatarTone[] = ["clay", "peach", "sand", "olive", "sky", "rose"];

// Stable tone per name so the same person looks the same everywhere.
function toneFor(name: string): AvatarTone {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
  return TONES[h % TONES.length];
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <Text style={styles.sectionLabel}>{children}</Text>;
}

export default function FriendsScreen({ user, onOpenGroup }: Props) {
  const [groups, setGroups] = useState<MyGroup[]>([]);
  const [friends, setFriends] = useState<FriendPerson[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [panel, setPanel] = useState<"none" | "add" | "group">("none");
  const [notice, setNotice] = useState<string | null>(null);

  // add friend
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Person[] | null>(null);
  // new group
  const [groupName, setGroupName] = useState("");
  const [picked, setPicked] = useState<string[]>([]);

  const load = useCallback(() => {
    setFailed(false);
    return Promise.all([getGroups(user.user_id), getFriends(user.user_id)])
      .then(([g, f]) => { setGroups(g); setFriends(f); })
      .catch(() => setFailed(true))
      .finally(() => setLoading(false));
  }, [user.user_id]);

  useEffect(() => { setLoading(true); load(); }, [load]);

  const search = async () => {
    setNotice(null);
    try { setResults(await searchUsers(user.user_id, query)); }
    catch (e: any) { setResults(null); setNotice(e.message); }
  };

  const add = async (p: Person) => {
    try {
      await addFriend(user.user_id, p.handle);
      setNotice(`Added ${p.display_name}.`);
      setResults(null); setQuery(""); setPanel("none");
      await load();
    } catch (e: any) { setNotice(e.message); }
  };

  const makeGroup = async () => {
    setNotice(null);
    try {
      const g = await createGroup(user.user_id, groupName, picked);
      setGroupName(""); setPicked([]); setPanel("none");
      await load();
      onOpenGroup(g);
    } catch (e: any) { setNotice(e.message); }
  };

  const togglePick = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  return (
    <ScrollView style={styles.scroll} contentContainerStyle={styles.content} showsVerticalScrollIndicator={false}>
      <Text style={styles.kicker}>YOUR PEOPLE</Text>
      <Text style={styles.title}>Groups &amp; friends</Text>

      <View style={styles.actions}>
        <Pressable style={[styles.actionBtn, panel === "add" && styles.actionBtnOn]} onPress={() => { setPanel(panel === "add" ? "none" : "add"); setNotice(null); }}>
          <PlusIcon color={panel === "add" ? "#fff" : COLORS.primary} size={14} />
          <Text style={[styles.actionText, panel === "add" && { color: "#fff" }]}>Add friend</Text>
        </Pressable>
        <Pressable style={[styles.actionBtn, panel === "group" && styles.actionBtnOn]} onPress={() => { setPanel(panel === "group" ? "none" : "group"); setNotice(null); }}>
          <PlusIcon color={panel === "group" ? "#fff" : COLORS.primary} size={14} />
          <Text style={[styles.actionText, panel === "group" && { color: "#fff" }]}>New group</Text>
        </Pressable>
      </View>

      {!!notice && <Text style={styles.notice}>{notice}</Text>}

      {panel === "add" && (
        <View style={styles.panel}>
          <Text style={styles.panelHint}>Find a SeatAll member by @handle or exact email.</Text>
          <View style={styles.inputRow}>
            <TextInput style={styles.input} placeholder="@handle or email" value={query} onChangeText={setQuery}
              autoCapitalize="none" onSubmitEditing={search} placeholderTextColor={COLORS.faint} />
            <Pressable style={styles.goBtn} onPress={search}><Text style={styles.goText}>Search</Text></Pressable>
          </View>
          {results !== null && results.length === 0 && <Text style={styles.note}>No member found.</Text>}
          {(results || []).map((p) => (
            <View key={p.id} style={styles.personRow}>
              <Avatar name={p.display_name} size={40} tone={toneFor(p.display_name)} />
              <View style={styles.personBody}>
                <Text style={styles.personName}>{p.display_name}</Text>
                <Text style={styles.personMeta}>@{p.handle}</Text>
              </View>
              <Pressable style={styles.goBtn} onPress={() => add(p)}><Text style={styles.goText}>Add</Text></Pressable>
            </View>
          ))}
        </View>
      )}

      {panel === "group" && (
        <View style={styles.panel}>
          <Text style={styles.panelHint}>You'll be the group admin. Pick friends to add.</Text>
          <TextInput style={[styles.input, styles.inputBoxed]} placeholder="Group name" value={groupName}
            onChangeText={setGroupName} placeholderTextColor={COLORS.faint} />
          <View style={styles.pickWrap}>
            {friends.map((f) => (
              <Pressable key={f.id} onPress={() => togglePick(f.id)}>
                <Chip variant={picked.includes(f.id) ? "clay" : "ghost"}>{f.display_name}</Chip>
              </Pressable>
            ))}
          </View>
          <Pressable style={[styles.createBtn, (!groupName.trim() || picked.length === 0) && { opacity: 0.5 }]}
            disabled={!groupName.trim() || picked.length === 0} onPress={makeGroup}>
            <Text style={styles.createText}>Create group{picked.length ? ` with ${picked.length}` : ""}</Text>
          </Pressable>
        </View>
      )}

      {loading && <Text style={styles.note}>Loading your groups…</Text>}
      {failed && <Text style={styles.note}>Couldn't reach the server to load your groups.</Text>}

      {!loading && groups.length > 0 && (
        <View style={styles.section}>
          <SectionLabel>Your groups</SectionLabel>
          {groups.map((g) => (
            <Pressable key={g.id} style={styles.groupCard} onPress={() => onOpenGroup(g)}>
              <View style={styles.groupTop}>
                <View style={styles.avatarStack}>
                  {g.members.slice(0, 4).map((m, i) => (
                    <Avatar key={m.id} name={m.display_name} size={30} tone={toneFor(m.display_name)} ring
                      ringColor={COLORS.card} style={{ marginLeft: i > 0 ? -10 : 0 }} />
                  ))}
                </View>
                <ArrowRightIcon color={COLORS.primary} size={18} />
              </View>
              <Text style={styles.groupName}>{g.name}</Text>
              <Text style={styles.groupMeta}>{g.members.map((m) => m.display_name).join(", ")}</Text>
              <View style={styles.groupFooter}>
                <Chip variant="solid" size="sm">{g.members.length} members{g.is_admin ? " · admin" : ""}</Chip>
                <Text style={styles.planHint}>Open chat →</Text>
              </View>
            </Pressable>
          ))}
        </View>
      )}

      {!loading && friends.length > 0 && (
        <View style={styles.section}>
          <SectionLabel>Friends</SectionLabel>
          {friends.map((p) => (
            <View key={p.id} style={styles.personRow}>
              <Avatar name={p.display_name} size={44} tone={toneFor(p.display_name)} />
              <View style={styles.personBody}>
                <Text style={styles.personName}>{p.display_name}</Text>
                <Text style={styles.personMeta} numberOfLines={1}>@{p.handle}{p.via === "group" ? " · from your groups" : ""}</Text>
              </View>
            </View>
          ))}
        </View>
      )}

      {!loading && !failed && groups.length === 0 && friends.length === 0 && (
        <Text style={styles.note}>No groups or friends yet — add a friend to get started.</Text>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 18, paddingBottom: 96 },
  kicker: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.primary,
    letterSpacing: 1.4,
  },
  title: {
    fontFamily: FONT.display,
    fontSize: 32,
    color: COLORS.text,
    letterSpacing: -0.4,
    marginTop: 6,
    marginBottom: 4,
  },
  note: {
    fontFamily: FONT.regular,
    fontSize: 14,
    color: COLORS.muted,
    marginTop: 12,
  },


  actions: { flexDirection: "row", gap: 10, marginTop: 14 },
  actionBtn: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: COLORS.primary },
  actionBtnOn: { backgroundColor: COLORS.primary },
  actionText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary },
  notice: { fontFamily: FONT.medium, fontSize: 13, color: COLORS.primary, marginTop: 10 },
  panel: { backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14, marginTop: 12 },
  panelHint: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.muted, marginBottom: 10 },
  inputRow: { flexDirection: "row", gap: 8, alignItems: "center", marginBottom: 8 },
  input: { flex: 1, fontFamily: FONT.regular, fontSize: 14, color: COLORS.text, paddingVertical: 8, paddingHorizontal: 12, backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, borderRadius: 12 },
  inputBoxed: { flex: 0, marginBottom: 10 },
  goBtn: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, backgroundColor: COLORS.primary },
  goText: { fontFamily: FONT.bold, fontSize: 12.5, color: "#fff" },
  pickWrap: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginBottom: 12 },
  createBtn: { alignSelf: "flex-start", paddingHorizontal: 18, paddingVertical: 10, borderRadius: 999, backgroundColor: COLORS.primary },
  createText: { fontFamily: FONT.bold, fontSize: 13, color: "#fff" },

  section: { marginTop: 18 },
  sectionLabel: {
    fontFamily: FONT.bold,
    fontSize: 11,
    color: COLORS.muted,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    marginBottom: 10,
  },

  // Group card
  groupCard: {
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 22,
    padding: 16,
    marginBottom: 12,
  },
  groupTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  avatarStack: { flexDirection: "row", alignItems: "center" },
  groupName: {
    fontFamily: FONT.display,
    fontSize: 22,
    color: COLORS.text,
    letterSpacing: -0.3,
    marginTop: 12,
  },
  groupMeta: {
    fontFamily: FONT.regular,
    fontSize: 13,
    color: COLORS.muted,
    marginTop: 2,
  },
  groupFooter: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: 12,
  },
  planHint: { fontFamily: FONT.medium, fontSize: 12, color: COLORS.primary },

  // Person row
  personRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.card,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 18,
    padding: 12,
    marginBottom: 10,
  },
  personBody: { flex: 1, minWidth: 0 },
  personName: { fontFamily: FONT.semibold, fontSize: 15, color: COLORS.text },
  personMeta: {
    fontFamily: FONT.regular,
    fontSize: 12,
    color: COLORS.muted,
    marginTop: 2,
  },
});
