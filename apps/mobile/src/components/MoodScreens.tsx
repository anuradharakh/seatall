import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { MIN_PICKS, MOOD_PICTURES, Mood, moodEventRequest, moodRequest, moodTitle, pictureFor, vibesOf } from "../moods";
import { choiceLabel } from "../prefs";
import { deleteMood, getMyMoods, getMyPreferences, saveMood, saveMyPreferences } from "../services/chatApi";
import { Body, Button, Caption, Chip, Display, EmptyState, Header, Kicker, Sheet, Skeleton, useToast } from "./ui";

// Mood boards (the prototype's Moods tab, "Setting the mood" and "Your mood"; UX refresh B5, decided 2026-10-30).
// The pictures are inspiration bundled with the app, never venues. "Find places" puts the mood's request in your
// private SeatAll chat for you to send: the agent and our ranking do the finding, not a keyword search here.

function Collage({ keys, height = 220 }: { keys: string[]; height?: number }) {
  const s = useStyles();
  const pics = keys.map(pictureFor).filter(Boolean) as NonNullable<ReturnType<typeof pictureFor>>[];
  const at = (i: number) => pics[i] ?? pics[0];
  if (!pics.length) return <View style={[s.cImg, { height }]} />;
  return (
    <View style={[s.collage, { height }]}>
      <Image source={at(0).source} style={[s.cImg, { flex: 1 }]} contentFit="cover" />
      {pics.length > 1 && (
        <View style={{ flex: 1, gap: 6 }}>
          <Image source={at(1).source} style={[s.cImg, { flex: 1 }]} contentFit="cover" />
          {pics.length > 2 && (
            <View style={{ flex: 1, flexDirection: "row", gap: 6 }}>
              <Image source={at(2).source} style={[s.cImg, { flex: 1 }]} contentFit="cover" />
              {pics.length > 3 && <Image source={at(3).source} style={[s.cImg, { flex: 1 }]} contentFit="cover" />}
            </View>
          )}
        </View>
      )}
    </View>
  );
}

const vibeChips = (vibes: string[]) => vibes.map((v) => <Chip key={v} label={choiceLabel("vibes", v)} tone="white" />);

/** The Moods tab: your saved moods, and a new one. */
export function MoodsScreen({ userId, onNew, onOpen }: { userId: string; onNew: () => void; onOpen: (m: Mood) => void }) {
  const s = useStyles();
  const [moods, setMoods] = useState<Mood[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    getMyMoods(userId).then(setMoods).catch((e) => setError(e.message));
  }, [userId]);
  useFocusEffect(load);

  return (
    <View style={s.root} testID="moods-screen">
      <Header title="Moods" subtitle="Pick pictures that feel right; SeatAll finds places to match"
        right={<Button title="New mood" icon="plus" small onPress={onNew} testID="moods-new" />} />
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        {error ? (
          <EmptyState icon="alert-circle" title="Couldn't load your moods" body={error} action="Try again" onAction={load} />
        ) : !moods ? [1, 2].map((i) => <Skeleton key={i} height={260} />) : moods.length === 0 ? (
          <EmptyState icon="image" title="No moods yet" body="Pick a few pictures that capture the vibe you want, and SeatAll turns them into a request."
            action="Set the mood" onAction={onNew} />
        ) : (
          <View style={s.grid}>
            {moods.map((m) => (
              <Pressable key={m.id} onPress={() => onOpen(m)} style={({ pressed }) => [s.card, pressed && { opacity: 0.9 }]} testID={`mood-${m.id}`}>
                <Collage keys={m.pictures} height={180} />
                <Text style={s.cardTitle} numberOfLines={1}>{m.title}</Text>
                <Caption numberOfLines={1}>{m.vibes.map((v) => choiceLabel("vibes", v)).join(" · ") || "No vibes"}</Caption>
              </Pressable>
            ))}
          </View>
        )}
        <Caption style={s.credit}>Inspiration photos from Unsplash. They aren't the places SeatAll suggests.</Caption>
      </ScrollView>
    </View>
  );
}

/** "Setting the mood": pick at least three pictures, then add a few words (or skip). */
export function MoodCreateScreen({ onBack, onDone }: { onBack: () => void; onDone: (pictures: string[], context: string) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [picked, setPicked] = useState<string[]>([]);
  const [ctxOpen, setCtxOpen] = useState(false);
  const [context, setContext] = useState("");
  const cols = [MOOD_PICTURES.filter((_, i) => i % 2 === 0), MOOD_PICTURES.filter((_, i) => i % 2 === 1)];
  const toggle = (k: string) => setPicked((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]));
  const go = (ctx: string) => { setCtxOpen(false); onDone(picked, ctx.trim()); };

  return (
    <View style={s.root} testID="mood-create-screen">
      <Header title="Setting the mood" onBack={onBack} />
      <ScrollView contentContainerStyle={[s.content, { paddingBottom: 150 }]} showsVerticalScrollIndicator={false}>
        <Display style={{ fontSize: 28, lineHeight: 32 }}>Pick pictures that capture the vibe you want.</Display>
        <Body muted>Choose at least {MIN_PICKS}. They're inspiration, not places: SeatAll reads the vibe and finds real ones.</Body>
        <View style={{ flexDirection: "row", gap: spacing.md }}>
          {cols.map((col, ci) => (
            <View key={ci} style={{ flex: 1, gap: spacing.md }}>
              {col.map((p) => {
                const idx = picked.indexOf(p.key);
                return (
                  <Pressable key={p.key} onPress={() => toggle(p.key)} testID={`mood-pic-${p.key}`}
                    style={[s.pic, { height: p.tall ? 260 : 190 }, idx >= 0 && { borderColor: colors.brandPrimary }]}
                    accessibilityLabel={`${choiceLabel("vibes", p.vibe)} picture${idx >= 0 ? ", picked" : ""}`}>
                    <Image source={p.source} style={{ width: "100%", height: "100%" }} contentFit="cover" transition={150} />
                    {idx >= 0 && <View style={s.badge}><Text style={s.badgeText}>{idx + 1}</Text></View>}
                  </Pressable>
                );
              })}
            </View>
          ))}
        </View>
      </ScrollView>
      <View style={s.footer}>
        <Caption style={{ textAlign: "center" }}>{picked.length} of {MIN_PICKS} picked{picked.length >= MIN_PICKS ? ` · ${vibesOf(picked).map((v) => choiceLabel("vibes", v)).join(", ")}` : ""}</Caption>
        <Button title="Set the mood" icon="star" disabled={picked.length < MIN_PICKS} onPress={() => setCtxOpen(true)} testID="mood-generate" />
      </View>
      <Sheet visible={ctxOpen} onClose={() => setCtxOpen(false)} title="Add a few words" testID="mood-context-sheet">
        <Body muted style={{ fontSize: 14 }}>Anything the pictures don't say: "candlelit", "hidden gem", "somewhere we can talk".</Body>
        <TextInput style={s.input} multiline maxLength={200} placeholder="e.g. moody jazz club, candlelit, hidden gem" placeholderTextColor={colors.faint}
          value={context} onChangeText={setContext} testID="mood-context-input" />
        <Button title="Continue" icon="arrow-right" style={{ marginTop: spacing.lg }} onPress={() => go(context)} testID="mood-context-continue" />
        <Button title="Skip" variant="ghost" onPress={() => go("")} />
      </Sheet>
    </View>
  );
}

/** "Your mood": a new one (save it) or a saved one (delete it); both can find places or add their vibes to your profile. */
export function MoodResultScreen({ userId, pictures, context, saved, onBack, onFindPlaces, onSaved }: {
  userId: string; pictures: string[]; context: string; saved?: Mood | null;
  onBack: () => void; onFindPlaces: (request: string) => void; onSaved: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const keys = saved?.pictures ?? pictures;
  const vibes = saved?.vibes ?? vibesOf(pictures);
  const ctx = saved ? saved.context : context || null;
  const [title, setTitle] = useState(saved?.title ?? moodTitle(vibes));
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const request = moodRequest({ pictures: keys, vibes, context: ctx });
  const eventRequest = moodEventRequest({ pictures: keys, vibes, context: ctx });

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what); setError(null);
    try { await fn(); } catch (e: any) { setError(e.message); }
    setBusy(null);
  };
  const save = () => run("save", async () => {
    await saveMood(userId, { title: title.trim() || moodTitle(vibes), pictures: keys, vibes, context: ctx });
    toast.show("Saved to your moods"); onSaved();
  });
  const remove = () => run("delete", async () => { await deleteMood(userId, saved!.id); toast.show("Mood deleted"); onSaved(); });
  // adds to the Profile's Vibe (never replaces it); answering takes Vibe out of "prefer not to say"
  const addToProfile = () => run("profile", async () => {
    const cur = (await getMyPreferences(userId)).fields.vibes;
    const have: string[] = cur.state === "answered" ? cur.value ?? [] : [];
    const next = [...have, ...vibes.filter((v) => !have.includes(v))];
    if (next.length === have.length) { toast.show("Already in your profile"); return; }
    await saveMyPreferences(userId, { vibes: next }, [], "profile");
    toast.show("Added to your profile");
  });

  if (!keys.length) {
    return <View style={s.root}><Header title="Your mood" onBack={onBack} /><EmptyState icon="image" title="This mood isn't here any more" /></View>;
  }

  return (
    <View style={s.root} testID="mood-result-screen">
      <Header title="Your mood" onBack={onBack} />
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        <Collage keys={keys} height={280} />
        <Caption style={s.credit}>Inspiration photos, not the places SeatAll will suggest.</Caption>
        <View style={s.profile}>
          <Kicker>Mood</Kicker>
          {saved ? <Text style={s.title}>{saved.title}</Text> : (
            <TextInput value={title} onChangeText={setTitle} maxLength={60} style={s.titleInput} testID="mood-title-input" accessibilityLabel="Mood title" />
          )}
          <View style={s.wrap}>{vibeChips(vibes)}</View>
          {!!ctx && <Body muted style={{ fontSize: 14 }}>"{ctx}"</Body>}
        </View>
        <View style={s.ask}>
          <Kicker style={{ color: colors.brandPrimary }}>What SeatAll will be asked</Kicker>
          <Body style={{ fontSize: 14 }}>{request}</Body>
          <Caption>It goes into your private chat; nothing is sent until you press send. Add who, when or where there.</Caption>
        </View>
        {!!error && <Text style={s.err}>{error}</Text>}
        <Button title="Find places with this mood" icon="search" onPress={() => onFindPlaces(request)} testID="mood-find" />
        <Button title="Find events with this mood" icon="calendar" variant="secondary" onPress={() => onFindPlaces(eventRequest)} testID="mood-find-events" />
        {!saved && <Button title="Save to my moods" icon="bookmark" variant="secondary" loading={busy === "save"} onPress={save} testID="mood-save" />}
        {vibes.length > 0 && (
          <Button title="Add these vibes to my profile" icon="user-check" variant="outline" loading={busy === "profile"} onPress={addToProfile} testID="mood-to-profile" />
        )}
        {saved && (confirmDelete ? (
          <View style={s.wrap}>
            <Button title="Delete this mood" variant="danger" small loading={busy === "delete"} onPress={remove} testID="mood-delete-confirm" />
            <Button title="Keep it" variant="outline" small onPress={() => setConfirmDelete(false)} />
          </View>
        ) : <Button title="Delete" variant="ghost" onPress={() => setConfirmDelete(true)} testID="mood-delete" />)}
      </ScrollView>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.lg, maxWidth: 760, width: "100%", alignSelf: "center" },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: spacing.md },
  card: { width: "47%", flexGrow: 1, gap: 4 },
  cardTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface, marginTop: spacing.sm },
  collage: { flexDirection: "row", gap: 6, padding: 6, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary },
  cImg: { borderRadius: radius.md, backgroundColor: colors.brandTertiary },
  credit: { textAlign: "center", color: colors.faint },
  pic: { borderRadius: radius.lg, overflow: "hidden", borderWidth: 3, borderColor: "transparent", backgroundColor: colors.brandTertiary },
  badge: { position: "absolute", top: spacing.sm, right: spacing.sm, width: 28, height: 28, borderRadius: 14, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", borderWidth: 2, borderColor: colors.onBrandPrimary },
  badgeText: { fontFamily: fonts.bold, fontSize: 12, color: colors.onBrandPrimary },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.sm, gap: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
  input: { minHeight: 100, marginTop: spacing.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.brandSecondary, backgroundColor: colors.surfaceSecondary, padding: spacing.md, fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface, textAlignVertical: "top" },
  profile: { gap: spacing.sm, padding: spacing.lg, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary },
  title: { fontFamily: fonts.display, fontSize: 24, color: colors.onSurface },
  titleInput: { fontFamily: fonts.display, fontSize: 24, color: colors.onSurface, padding: 0, borderBottomWidth: 1, borderBottomColor: colors.hairSoft },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  ask: { gap: spacing.sm, padding: spacing.lg, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
}));
