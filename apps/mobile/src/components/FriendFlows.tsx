import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { addFriend, createGroup, getFriends, searchUsers } from "../services/chatApi";
import { FriendPerson, MyGroup, Person, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Caption, Card, Header, Kicker, toneFor, useToast } from "./ui";

// Find friends and Create group (the prototype's screens) on our rules (UX refresh step 11):
// - search is an exact @handle or exact email, never browsing names (social.service.search_users);
// - adding is one-sided, with no request to accept (team decision);
// - a group is made from your friends only, and you are its admin (social.service.create_group).

const MAX_GROUP_NAME = 100;       // social.service.MAX_GROUP_NAME
const IDEAS = ["Weekend Explorers", "Brunch Crew", "Wine Wednesday", "Game Night Gang"];   // the v2 suggestions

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

/** Create group in three steps (the v2 design handoff, screen 15): a name, then friends, then done (you're the admin).
 *  Only friends and group mates can be picked (social.service.create_group); "Add friend" brings someone in first and
 *  the list re-reads on coming back. Done offers "Plan something" (the group chat with a request ready, not sent). */
export function NewGroupScreen({ user, preselected, planText, moodId, onBack, onAddFriend, onOpenChat }: {
  user: User; preselected?: string[]; planText?: string; moodId?: string;   // planText: what "Plan something" types in (a mood's request)
  onBack: () => void; onAddFriend?: () => void; onOpenChat: (g: MyGroup, prefill?: string, moodId?: string) => void;
}) {
  const s = useGroupStyles();
  const { colors } = useTheme();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [name, setName] = useState("");
  const [q, setQ] = useState("");
  const [friends, setFriends] = useState<FriendPerson[] | null>(null);
  const [picked, setPicked] = useState<FriendPerson[]>([]);
  const [created, setCreated] = useState<MyGroup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seeded = useRef(false);

  // also on coming back from Add friend
  useFocusEffect(useCallback(() => {
    getFriends(user.user_id).then((f) => {
      setFriends(f);
      if (!seeded.current && preselected?.length) setPicked(f.filter((x) => preselected.includes(x.id)));
      seeded.current = true;
    }).catch((e) => setError(e.message));
  }, [user.user_id]));

  const list = (friends ?? []).filter((f) => !q || f.display_name.toLowerCase().includes(q.toLowerCase()) || f.handle.includes(q.toLowerCase().replace("@", "")));
  const toggle = (f: FriendPerson) => setPicked((p) => (p.some((x) => x.id === f.id) ? p.filter((x) => x.id !== f.id) : [...p, f]));
  const create = async () => {
    setBusy(true); setError(null);
    try { setCreated(await createGroup(user.user_id, name.trim(), picked.map((p) => p.id))); setStep(3); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const shownName = name.trim() || "your group";
  const back = () => (step === 2 ? setStep(1) : onBack());

  return (
    <View style={s.root} testID={step === 3 ? "group-created-screen" : "new-group-screen"}>
      <Header title="Create Group" onBack={step === 3 ? undefined : back}
        right={<Text style={s.stepLabel}>Step {step} of 3</Text>} />
      <View style={s.progress}><View style={[s.fill, { width: `${(step / 3) * 100}%` }]} /></View>
      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
        {step === 1 && (
          <>
            <View style={s.hero}>
              <View style={[s.heroIcon, { backgroundColor: colors.surfaceTertiary }]}><Feather name="users" size={36} color={colors.brandPrimary} /></View>
              <Text style={s.heroTitle}>Name your group</Text>
            </View>
            <TextInput style={s.nameInput} placeholder="e.g. Weekend Explorers" placeholderTextColor={colors.faint}
              value={name} onChangeText={setName} maxLength={MAX_GROUP_NAME} autoFocus testID="new-group-name"
              onSubmitEditing={() => name.trim() && setStep(2)} />
            <View style={{ gap: spacing.smd }}>
              <Text style={s.kicker}>Suggestions</Text>
              <View style={s.wrap}>
                {IDEAS.map((i) => <Pressable key={i} onPress={() => setName(i)} style={s.idea}><Text style={s.ideaText}>{i}</Text></Pressable>)}
              </View>
            </View>
          </>
        )}

        {step === 2 && (
          <>
            <Text style={s.title}>Who's in {shownName}?</Text>
            <View style={s.search}>
              <Feather name="search" size={16} color={colors.faint} />
              <TextInput style={s.searchInput} placeholder="Search friends…" placeholderTextColor={colors.faint} value={q} onChangeText={setQ} />
            </View>
            {picked.length > 0 && (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 14, paddingVertical: 4, paddingRight: 4 }}>
                {picked.map((p) => (
                  <Pressable key={p.id} onPress={() => toggle(p)} style={s.pick} accessibilityLabel={`Remove ${p.display_name}`}>
                    <View>
                      <View style={s.pickRing}><Avatar name={p.display_name} tone={toneFor(p.display_name)} size={56} /></View>
                      <View style={s.pickX}><Feather name="x" size={11} color="#FFFFFF" /></View>
                    </View>
                    <Text style={s.pickName} numberOfLines={1}>{p.display_name.split(" ")[0]}</Text>
                  </Pressable>
                ))}
              </ScrollView>
            )}
            <Text style={s.kicker}>Existing SeatAll friends</Text>
            <View style={{ gap: spacing.smd }}>
              {list.map((f) => {
                const on = picked.some((p) => p.id === f.id);
                return (
                  <Pressable key={f.id} onPress={() => toggle(f)} testID={`new-group-member-${f.handle}`}
                    style={[s.row, on && { borderColor: colors.brandPrimary }]} accessibilityRole="checkbox" accessibilityState={{ checked: on }}>
                    <Avatar name={f.display_name} tone={toneFor(f.display_name)} size={48} />
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Text style={s.rowName} numberOfLines={1}>{f.display_name}</Text>
                      <Text style={s.rowHandle} numberOfLines={1}>@{f.handle}</Text>
                    </View>
                    <View style={[s.check, on && { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary }]}>
                      {on && <Feather name="check" size={14} color={colors.onBrandPrimary} />}
                    </View>
                  </Pressable>
                );
              })}
              {friends?.length === 0 && <Body muted>Add friends first: a group is made from your friends.</Body>}
              {!!friends?.length && !list.length && <Body muted>No friend matches "{q}".</Body>}
            </View>
            {!!onAddFriend && (
              <View style={s.invite}>
                <View style={{ flex: 1 }}>
                  <Text style={s.inviteTitle}>Can't find someone?</Text>
                  <Text style={s.inviteSub}>Add them by @handle or email first</Text>
                </View>
                <Pressable onPress={onAddFriend} style={s.inviteBtn} testID="new-group-add-friend"><Text style={s.inviteBtnText}>Add friend</Text></Pressable>
              </View>
            )}
          </>
        )}

        {step === 3 && created && (
          <>
            <View style={s.hero}>
              <View style={[s.doneIcon, { backgroundColor: colors.successSoft }]}><Feather name="check" size={42} color={colors.success} /></View>
              <Text style={[s.kicker, { color: colors.success }]}>Step 3 of 3 · confirmed</Text>
              <Text style={[s.heroTitle, { fontSize: 36 }]}>Group Created!</Text>
            </View>
            <View style={s.card}>
              <View>
                <Text style={s.kicker}>Group name</Text>
                <Text style={s.cardName}>{created.name}</Text>
              </View>
              <View style={{ gap: spacing.smd }}>
                <Text style={s.kicker}>Members ({created.members.length})</Text>
                <AvatarStack people={created.members.map((m) => ({ name: m.display_name, avatar_tone: toneFor(m.display_name) }))} size={48} max={6} />
              </View>
              <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
                <View style={s.readyDot} /><Text style={s.ready}>You're the admin · ready for your first plan</Text>
              </View>
            </View>
            <Text style={s.ask}>Plan something with this group?</Text>
          </>
        )}
        {!!error && <Text style={s.err}>{error}</Text>}
      </ScrollView>

      <View style={s.footer}>
        {step === 1 && <Button title="Continue to Members" disabled={!name.trim()} onPress={() => setStep(2)} testID="new-group-next" />}
        {step === 2 && (
          <Button title={`Create group${picked.length ? ` · ${picked.length + 1} members` : ""}`} disabled={!picked.length} loading={busy}
            onPress={create} testID="new-group-create" />
        )}
        {step === 3 && created && (
          <>
            <Button title="Plan something" testID="group-plan-first"
              onPress={() => onOpenChat(created, planText ?? `@SeatAll dinner this Friday for the ${created.members.length} of us`, planText ? moodId : undefined)} />
            <Pressable onPress={onBack} style={s.later} testID="group-maybe-later"><Text style={s.laterText}>Maybe later</Text></Pressable>
          </>
        )}
      </View>
    </View>
  );
}

const useGroupStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingTop: 20, paddingBottom: 160, gap: 20, maxWidth: 640, width: "100%", alignSelf: "center" },
  stepLabel: { fontFamily: fonts.medium, fontSize: 12, color: colors.inkSoft },
  progress: { marginHorizontal: spacing.lg, height: 4, borderRadius: 2, backgroundColor: "#EAE7E7", overflow: "hidden" },
  fill: { height: 4, borderRadius: 2, backgroundColor: colors.brandDeep },
  hero: { alignItems: "center", gap: 14, paddingTop: spacing.sm },
  heroIcon: { width: 88, height: 88, borderRadius: 44, alignItems: "center", justifyContent: "center" },
  doneIcon: { width: 96, height: 96, borderRadius: 48, alignItems: "center", justifyContent: "center" },
  heroTitle: { fontFamily: fonts.display, fontSize: 32, lineHeight: 34, color: colors.onSurface, textAlign: "center" },
  title: { fontFamily: fonts.display, fontSize: 30, lineHeight: 32, color: colors.onSurface },
  nameInput: { height: 56, borderRadius: radius.mdl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: 18, fontFamily: fonts.regular, fontSize: 17, color: colors.onSurface, textAlign: "center" },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  idea: { height: 38, paddingHorizontal: spacing.lg, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  ideaText: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft },
  search: { height: 46, flexDirection: "row", alignItems: "center", gap: spacing.smd, paddingHorizontal: 14, borderRadius: radius.md + 2, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface, outlineStyle: "none" } as any,
  pick: { width: 64, alignItems: "center", gap: 6 },
  pickRing: { borderRadius: 30, borderWidth: 2, borderColor: colors.brandPrimary, padding: 0 },
  pickX: { position: "absolute", top: -4, right: -4, width: 20, height: 20, borderRadius: 10, backgroundColor: colors.onSurface, borderWidth: 2, borderColor: colors.surfaceDetail, alignItems: "center", justifyContent: "center" },
  pickName: { maxWidth: 64, fontFamily: fonts.regular, fontSize: 11.5, color: colors.inkSoft },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingVertical: spacing.md, paddingHorizontal: 14, borderRadius: radius.mdl, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  rowName: { fontFamily: fonts.regular, fontSize: 16, color: colors.onSurface },
  rowHandle: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.muted },
  check: { width: 26, height: 26, borderRadius: 13, borderWidth: 2, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  invite: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: 14, paddingHorizontal: spacing.lg, borderRadius: radius.mdl, backgroundColor: "#F6F3F2" },
  inviteTitle: { fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface },
  inviteSub: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  inviteBtn: { height: 38, paddingHorizontal: spacing.lg, borderRadius: 10, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  inviteBtnText: { fontFamily: fonts.semibold, fontSize: 13.5, color: colors.brandPrimary },
  card: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.lg, padding: 18, gap: spacing.lg },
  cardName: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface, marginTop: 4 },
  readyDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: "#22C55E" },
  ready: { fontFamily: fonts.regular, fontSize: 14, color: colors.success },
  ask: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft, textAlign: "center" },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  later: { height: 44, alignItems: "center", justifyContent: "center" },
  laterText: { fontFamily: fonts.medium, fontSize: 14, color: colors.muted },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: 20, gap: spacing.sm, backgroundColor: colors.surfaceDetail, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, gap: spacing.lg, maxWidth: 640, width: "100%", alignSelf: "center" },
  search: { flexDirection: "row", gap: spacing.sm, alignItems: "center", minHeight: 48, paddingHorizontal: spacing.md, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface },
  input: { borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: spacing.lg, fontFamily: fonts.regular, color: colors.onSurface },
  person: { padding: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.md },
  name: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.md, gap: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));
