import Feather from "@react-native-vector-icons/feather";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { addFriend, createGroup, getFriends, searchUsers } from "../services/chatApi";
import { FriendPerson, MyGroup, Person, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Caption, Card, Display, Header, Kicker, toneFor, useToast } from "./ui";

// Find friends and Create group (the prototype's screens) on our rules (UX refresh step 11):
// - search is an exact @handle or exact email, never browsing names (social.service.search_users);
// - adding is one-sided, with no request to accept (team decision);
// - a group is made from your friends only, and you are its admin (social.service.create_group).

const MAX_GROUP_NAME = 100;       // social.service.MAX_GROUP_NAME
const IDEAS = ["Wine Thursday", "Brunch Club", "Foodie Explorers", "Game Night Crew"];

/** Find someone by @handle or exact email and add them. */
export function AddFriendScreen({ user, onBack }: { user: User; onBack: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Person[] | null>(null);
  const [mine, setMine] = useState<FriendPerson[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { getFriends(user.user_id).then(setMine).catch(() => {}); }, [user.user_id]);

  const search = async () => {
    if (!q.trim()) return;
    setError(null);
    try { setResults(await searchUsers(user.user_id, q.trim())); }
    catch (e: any) { setResults(null); setError(e.message); }
  };
  const add = async (p: Person) => {
    setBusy(p.id); setError(null);
    try {
      await addFriend(user.user_id, p.handle);
      setMine(await getFriends(user.user_id));
      toast.show(`Added ${p.display_name}`);
    } catch (e: any) { setError(e.message); }
    setBusy(null);
  };
  const status = (id: string) => mine.find((f) => f.id === id)?.via;

  return (
    <View style={s.root} testID="add-friend-screen">
      <Header title="Find friends" subtitle="Adding is one-sided: no requests to wait on" onBack={onBack} />
      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
        <View style={s.search}>
          <Feather name="search" size={16} color={colors.muted} />
          <TextInput style={s.searchInput} placeholder="@handle or exact email" placeholderTextColor={colors.faint}
            autoCapitalize="none" autoCorrect={false} value={q} onChangeText={(t) => { setQ(t); setResults(null); }}
            onSubmitEditing={search} returnKeyType="search" testID="add-friend-input" />
          <Button title="Search" small disabled={!q.trim()} onPress={search} testID="add-friend-search" />
        </View>
        {!q && (
          <Card style={{ gap: spacing.sm }}>
            <Kicker>How it works</Kicker>
            <Body muted style={{ fontSize: 13 }}>
              Type someone's @handle or the exact email they signed up with. They don't get a request: once added, you can
              put them in a group. People you share a group with are already in your friends.
            </Body>
          </Card>
        )}
        {!!error && <Text style={s.err}>{error}</Text>}
        {results?.length === 0 && <Body muted>No SeatAll member with that handle or email.</Body>}
        {(results ?? []).map((p) => {
          const via = status(p.id);
          return (
            <Card key={p.id} style={s.person} testID={`add-friend-result-${p.id}`}>
              <Avatar name={p.display_name} tone={toneFor(p.display_name)} size={42} />
              <View style={{ flex: 1 }}><Text style={s.name}>{p.display_name}</Text><Caption>@{p.handle}</Caption></View>
              {via === "friend" ? <Caption style={{ color: colors.success }}>Friends</Caption> : (
                <Button title="Add" small icon="user-plus" loading={busy === p.id} onPress={() => add(p)} testID={`add-friend-${p.id}`} />
              )}
            </Card>
          );
        })}
      </ScrollView>
    </View>
  );
}

/** Create group in three steps: a name, then friends, then done (you're the admin). */
export function NewGroupScreen({ user, preselected, onBack, onOpenChat }: {
  user: User; preselected?: string[]; onBack: () => void; onOpenChat: (g: MyGroup, prefill?: string) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [name, setName] = useState("");
  const [q, setQ] = useState("");
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [picked, setPicked] = useState<FriendPerson[]>([]);
  const [created, setCreated] = useState<MyGroup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getFriends(user.user_id).then((f) => {
      setFriends(f);
      if (preselected?.length) setPicked(f.filter((x) => preselected.includes(x.id)));
    }).catch((e) => setError(e.message));
  }, [user.user_id]);

  const list = (friends ?? []).filter((f) => !q || f.display_name.toLowerCase().includes(q.toLowerCase()) || f.handle.includes(q.toLowerCase().replace("@", "")));
  const toggle = (f: FriendPerson) => setPicked((p) => (p.some((x) => x.id === f.id) ? p.filter((x) => x.id !== f.id) : [...p, f]));
  const faces = picked.map((p) => ({ name: p.display_name, avatar_tone: toneFor(p.display_name) }));
  const create = async () => {
    setBusy(true); setError(null);
    try { setCreated(await createGroup(user.user_id, name.trim(), picked.map((p) => p.id))); setStep(3); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  if (step === 3 && created) {
    const n = created.members.length;
    return (
      <View style={s.root} testID="group-created-screen">
        <ScrollView contentContainerStyle={[s.content, { alignItems: "center", paddingTop: spacing["3xl"] }]}>
          <View style={s.doneIcon}><Feather name="check" size={34} color={colors.onBrandPrimary} /></View>
          <Kicker style={{ color: colors.brandPrimary }}>Group created</Kicker>
          <Display style={{ fontSize: 38, textAlign: "center" }}>{created.name} is ready</Display>
          <Body muted style={{ textAlign: "center" }}>You're the admin. Everyone can chat here and tag @SeatAll to plan together.</Body>
          <View style={[s.preview, { alignSelf: "stretch" }]}>
            <AvatarStack people={created.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={40} max={5} />
            <Text style={s.name}>{n} members</Text>
            <Caption>{picked.map((p) => p.display_name).join(", ")} and you</Caption>
          </View>
        </ScrollView>
        <View style={s.footer}>
          <Button title="Plan your first gathering" icon="coffee" testID="group-plan-first"
            onPress={() => onOpenChat(created, `@SeatAll dinner this Friday for the ${n} of us`)} />
          <Button title="Open group chat" icon="message-circle" variant="secondary" onPress={() => onOpenChat(created)} />
          <Button title="Done" variant="ghost" onPress={onBack} />
        </View>
      </View>
    );
  }

  return (
    <View style={s.root} testID="new-group-screen">
      <Header title="Create group" subtitle={`Step ${step} of 3`} onBack={() => (step === 2 ? setStep(1) : onBack())} />
      <View style={s.progress}><View style={[s.fill, { width: `${(step / 3) * 100}%` }]} /></View>
      <ScrollView contentContainerStyle={[s.content, { paddingBottom: 140 }]} keyboardShouldPersistTaps="handled">
        {step === 1 ? (
          <>
            <Display style={{ fontSize: 34 }}>Name your circle</Display>
            <Body muted>A name everyone will recognise.</Body>
            <TextInput style={[s.input, { height: 56, fontSize: 18 }]} placeholder="e.g. Wine Thursday" placeholderTextColor={colors.faint}
              value={name} onChangeText={setName} maxLength={MAX_GROUP_NAME} autoFocus testID="new-group-name" />
            <Caption>{name.length}/{MAX_GROUP_NAME}</Caption>
            <Kicker>Ideas</Kicker>
            <View style={s.wrap}>
              {IDEAS.map((i) => <Pressable key={i} onPress={() => setName(i)} style={s.idea}><Text style={s.ideaText}>{i}</Text></Pressable>)}
            </View>
          </>
        ) : (
          <>
            <View style={s.preview}>
              {faces.length ? <AvatarStack people={faces} size={34} max={5} /> : null}
              <Display style={{ fontSize: 24 }}>{name}</Display>
              <Caption>{picked.length ? `${picked.length + 1} members including you` : "Pick friends below"}</Caption>
            </View>
            <View style={s.search}>
              <Feather name="search" size={16} color={colors.muted} />
              <TextInput style={s.searchInput} placeholder="Search your friends" placeholderTextColor={colors.faint} value={q} onChangeText={setQ} />
            </View>
            {picked.length > 0 && (
              <View style={s.wrap}>
                {picked.map((p) => (
                  <Pressable key={p.id} onPress={() => toggle(p)} style={s.pickChip} accessibilityLabel={`Remove ${p.display_name}`}>
                    <Avatar name={p.display_name} tone={toneFor(p.display_name)} size={22} />
                    <Text style={s.ideaText}>{p.display_name}</Text>
                    <Feather name="x" size={12} color={colors.clayInk} />
                  </Pressable>
                ))}
              </View>
            )}
            <Kicker>Your friends · {list.length}</Kicker>
            {list.map((f) => {
              const on = picked.some((p) => p.id === f.id);
              return (
                <Pressable key={f.id} onPress={() => toggle(f)} testID={`new-group-member-${f.handle}`}
                  style={[s.row, on && { borderColor: colors.brandPrimary, backgroundColor: colors.surfaceTertiary }]}>
                  <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={42} />
                  <View style={{ flex: 1 }}><Text style={s.name}>{f.display_name}</Text><Caption>@{f.handle}</Caption></View>
                  <View style={[s.check, on && { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary }]}>
                    {on && <Feather name="check" size={13} color={colors.onBrandPrimary} />}
                  </View>
                </Pressable>
              );
            })}
            {friends?.length === 0 && <Body muted>Add friends first: a group is made from your friends.</Body>}
          </>
        )}
        {!!error && <Text style={s.err}>{error}</Text>}
      </ScrollView>
      <View style={s.footer}>
        {step === 1
          ? <Button title="Next: add friends" icon="arrow-right" disabled={!name.trim()} onPress={() => setStep(2)} testID="new-group-next" />
          : <Button title={`Create group${picked.length ? ` · ${picked.length + 1} people` : ""}`} disabled={!picked.length} loading={busy}
              onPress={create} testID="new-group-create" />}
      </View>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, gap: spacing.lg, maxWidth: 640, width: "100%", alignSelf: "center" },
  search: { flexDirection: "row", gap: spacing.sm, alignItems: "center", minHeight: 48, paddingHorizontal: spacing.md, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface },
  input: { borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: spacing.lg, fontFamily: fonts.regular, color: colors.onSurface },
  person: { padding: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.md },
  name: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  progress: { height: 4, backgroundColor: colors.hairSoft },
  fill: { height: 4, backgroundColor: colors.brandPrimary },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  idea: { paddingHorizontal: spacing.md, height: 34, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, justifyContent: "center" },
  ideaText: { fontFamily: fonts.medium, fontSize: 13, color: colors.clayInk },
  preview: { padding: spacing.lg, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, gap: spacing.sm, alignItems: "center" },
  pickChip: { flexDirection: "row", alignItems: "center", gap: 6, paddingLeft: 4, paddingRight: spacing.md, height: 32, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  check: { width: 24, height: 24, borderRadius: 12, borderWidth: 1.5, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  doneIcon: { width: 72, height: 72, borderRadius: 36, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.md, gap: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));
