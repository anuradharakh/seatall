import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { MAX_PICKS, MIN_PICKS, MOOD_PICTURES, Mood, moodRequest, moodTitle, pictureFor, vibesOf } from "../moods";
import { choiceLabel } from "../prefs";
import { deleteMood, getMyMoods, saveMood, updateMood } from "../services/chatApi";
import { Button, Caption, EmptyState, Header, Sheet, Skeleton, useToast } from "./ui";

// Mood boards (the v2 design handoff, screen 17: collection → selection → context → result; UX refresh B5, decided
// 2026-10-30). The pictures are inspiration bundled with the app, never venues. "Find places" puts the mood's request
// in your private SeatAll chat for you to send: the agent and our ranking do the finding, not a keyword search here.
// The design's sample boards ("Late night intimate", 12 images) are not shown: only the moods you saved.

// Pick-screen tile heights: an odd-length pattern, so the two columns stagger instead of lining up.
const HEIGHTS = [230, 170, 200, 250, 180, 210, 160];

const savedOn = (iso: string) => `Saved ${new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" })}`;

/** The Moods tab: create a new mood, your saved ones, quick add. */
export function MoodsScreen({ userId, onNew, onOpen }: { userId: string; onNew: (picture?: string) => void; onOpen: (m: Mood) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [moods, setMoods] = useState<Mood[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    getMyMoods(userId).then(setMoods).catch((e) => setError(e.message));
  }, [userId]);
  useFocusEffect(load);

  return (
    <View style={s.root} testID="moods-screen">
      <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View>
          <Text style={s.pageTitle}>Inspiration Gallery</Text>
          <Text style={s.pageSub}>Set the mood for your next gathering by curating visual inspiration. Organize aesthetics, lighting, and textures to share with your group.</Text>
        </View>

        <Pressable onPress={() => onNew()} style={({ pressed }) => [s.create, pressed && { opacity: 0.85 }]} testID="moods-new"
          accessibilityRole="button" accessibilityLabel="Create new mood">
          <Feather name="plus-circle" size={20} color={colors.brandDeep} />
          <Text style={s.createText}>Create new mood</Text>
        </Pressable>

        <View style={{ gap: spacing.md }}>
          <View style={s.sectionHead}>
            <Text style={s.sectionTitle}>Your Moods</Text>
            {!!moods && <Text style={s.countText}>{moods.length} {moods.length === 1 ? "Board" : "Boards"}</Text>}
          </View>
          {error ? (
            <EmptyState icon="alert-circle" title="Couldn't load your moods" body={error} action="Try again" onAction={load} />
          ) : !moods ? (
            <Skeleton height={300} />
          ) : moods.length === 0 ? (
            <Text style={s.none}>No moods yet. Make one above: pick a few pictures that feel right.</Text>
          ) : (
            moods.map((m) => (
              <Pressable key={m.id} onPress={() => onOpen(m)} style={({ pressed }) => [s.board, pressed && { opacity: 0.92 }]} testID={`mood-${m.id}`}
                accessibilityRole="button" accessibilityLabel={`${m.title}, ${m.pictures.length} images`}>
                {!!pictureFor(m.pictures[0]) && <Image source={pictureFor(m.pictures[0])!.source} style={StyleSheet.absoluteFill} contentFit="cover" />}
                <LinearGradient colors={["rgba(28,21,18,0)", "rgba(28,21,18,0.85)"]} locations={[0.4, 1]} style={StyleSheet.absoluteFill} />
                <View style={s.boardFoot}>
                  <Text style={s.boardTitle} numberOfLines={1}>{m.title}</Text>
                  <View style={s.wrap}>
                    <Text style={s.boardChip}>{m.pictures.length} {m.pictures.length === 1 ? "image" : "images"}</Text>
                    {!!m.vibes[0] && <Text style={s.boardChip}>{choiceLabel("vibes", m.vibes[0])}</Text>}
                  </View>
                </View>
              </Pressable>
            ))
          )}
        </View>
      </ScrollView>
    </View>
  );
}

/** "Setting the mood": pick five to twelve pictures, then add a few words (or skip them). The vibes come from the pictures. */
export function MoodCreateScreen({ initial = [], editing = false, onBack, onDone }: {
  initial?: string[]; editing?: boolean; onBack: () => void;
  onDone: (pictures: string[], context: string, vibes: string[]) => void | Promise<void>;   // editing: the caller keeps the words
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [picked, setPicked] = useState<string[]>(initial.filter((k) => pictureFor(k)));
  const [ctxOpen, setCtxOpen] = useState(false);
  const [context, setContext] = useState("");
  const tiles = MOOD_PICTURES.map((p, i) => ({ ...p, h: HEIGHTS[i % HEIGHTS.length] }));
  const cols = [tiles.filter((_, i) => i % 2 === 0), tiles.filter((_, i) => i % 2 === 1)];
  const toggle = (k: string) => setPicked((p) => (p.includes(k) ? p.filter((x) => x !== k) : p.length < MAX_PICKS ? [...p, k] : p));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async (words: string) => {
    setCtxOpen(false); setBusy(true); setError(null);
    try { await onDone(picked, words.trim(), []); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  return (
    <View style={s.root} testID="mood-create-screen">
      <Header title={editing ? "Edit pictures" : "Setting the mood"} onBack={onBack} />
      <ScrollView contentContainerStyle={[s.content, { paddingTop: spacing.md, paddingBottom: 120 }]} showsVerticalScrollIndicator={false}>
        <View style={{ gap: 6 }}>
          <Text style={s.pickTitle}>Select images that capture the vibe you're looking for.</Text>
          <Text style={s.pickSub}>Choose at least {MIN_PICKS} images (up to {MAX_PICKS}) to help SeatAll curate your perfect atmosphere.</Text>
        </View>
        <View style={{ flexDirection: "row", gap: spacing.smd }}>
          {cols.map((col, ci) => (
            <View key={ci} style={{ flex: 1, gap: spacing.smd }}>
              {col.map((p) => {
                const on = picked.includes(p.key);
                return (
                  <Pressable key={p.key} onPress={() => toggle(p.key)} testID={`mood-pic-${p.key}`}
                    style={[s.tile, { height: p.h }, on && { borderColor: colors.brandPrimary }]}
                    accessibilityRole="checkbox" accessibilityState={{ checked: on }} accessibilityLabel={`${choiceLabel("vibes", p.vibe)} picture`}>
                    <Image source={p.source} style={StyleSheet.absoluteFill} contentFit="cover" transition={150} />
                    {on && <View style={[s.tick, { backgroundColor: colors.brandPrimary }]}><Feather name="check" size={14} color="#FFFFFF" /></View>}
                  </Pressable>
                );
              })}
            </View>
          ))}
        </View>
      </ScrollView>
      <View style={s.footer}>
        {!!error && <Text style={[s.err, { marginBottom: spacing.sm }]}>{error}</Text>}
        <Button title={picked.length < MIN_PICKS ? `${editing ? "Save changes" : "Generate Mood"} (${picked.length}/${MIN_PICKS})` : editing ? "Save changes" : "Generate Mood"}
          disabled={picked.length < MIN_PICKS} loading={busy} onPress={() => (editing ? go("") : setCtxOpen(true))} testID="mood-generate" />
      </View>
      <Sheet visible={ctxOpen} onClose={() => setCtxOpen(false)} testID="mood-context-sheet">
        <View style={{ gap: spacing.md }}>
          <Text style={s.sheetTitle}>Add Context</Text>
          <Text style={s.sheetSub}>Describe your vibe in a few words to help our AI concierge refine the atmosphere.</Text>
          <Text style={s.fieldLabel}>Atmosphere Vibe</Text>
          <View>
            <TextInput style={s.input} multiline maxLength={200} placeholder="e.g., moody jazz club, candlelit, hidden gem..."
              placeholderTextColor={colors.faint} value={context} onChangeText={setContext} testID="mood-context-input" />
            <View style={s.inputSpark} pointerEvents="none"><Feather name="star" size={16} color={colors.brandPrimary} /></View>
          </View>
          <Button title="Continue to Mood" icon="arrow-right" onPress={() => go(context)} testID="mood-context-continue" />
          <Pressable onPress={() => go("")} style={s.skip} testID="mood-context-skip" accessibilityRole="button">
            <Text style={s.skipText}>Skip</Text>
          </Pressable>
        </View>
      </Sheet>
    </View>
  );
}

/** "Your mood": a new one (save it) or a saved one (find places, or delete it). */
export function MoodResultScreen({ userId, pictures, context, chosenVibes = [], saved, onBack, onFindPlaces, onSaved, onEditPictures }: {
  userId: string; pictures: string[]; context: string; chosenVibes?: string[]; saved?: Mood | null;
  onBack: () => void; onFindPlaces: (request: string) => void; onSaved: () => void; onEditPictures?: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const keys = saved?.pictures ?? pictures;
  // the pictures' vibes first, then the ones picked in Add context; at most 5 (a plan's limit)
  const vibes = saved?.vibes ?? [...new Set([...vibesOf(pictures), ...chosenVibes])].slice(0, 5);
  const ctx = saved ? saved.context : context || null;
  const [title, setTitle] = useState(saved?.title ?? moodTitle(vibes));
  const [savedTitle, setSavedTitle] = useState(saved?.title);    // what the server has, for a saved mood
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const request = moodRequest({ pictures: keys, vibes, context: ctx });
  const pics = keys.map(pictureFor).filter(Boolean) as NonNullable<ReturnType<typeof pictureFor>>[];
  const mosaic = [0, 1, 2, 3].map((i) => pics[i % Math.max(pics.length, 1)]);

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what); setError(null);
    try { await fn(); } catch (e: any) { setError(e.message); }
    setBusy(null);
  };
  const save = () => run("save", async () => {
    await saveMood(userId, { title: title.trim() || moodTitle(vibes), pictures: keys, vibes, context: ctx });
    toast.show("Saved to your moods"); onSaved();
  });
  // a saved mood's title is saved when you leave the field; empty goes back to what it was
  const rename = () => {
    if (!saved) return;
    const next = title.trim();
    if (!next) { setTitle(savedTitle ?? saved.title); return; }
    if (next === savedTitle) return;
    run("rename", async () => {
      await updateMood(userId, saved.id, { title: next, pictures: saved.pictures, vibes: saved.vibes, context: saved.context });
      setSavedTitle(next); setTitle(next); toast.show("Renamed");
    });
  };
  const remove = () => run("delete", async () => { await deleteMood(userId, saved!.id); toast.show("Mood deleted"); onSaved(); });
  if (!pics.length) {
    return <View style={s.root}><Header title="Your mood" onBack={onBack} /><EmptyState icon="image" title="This mood isn't here any more" /></View>;
  }

  return (
    <View style={s.root} testID="mood-result-screen">
      <Header title="Your Mood" onBack={onBack} />
      <ScrollView contentContainerStyle={s.resultBody} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        <Text style={s.essence}>We've captured the essence of your selection.</Text>

        <View style={s.collage}>
          <Image source={mosaic[0]!.source} style={[s.collageImg, { flex: 1 }]} contentFit="cover" />
          <View style={{ flex: 1, gap: spacing.sm }}>
            <Image source={mosaic[1]!.source} style={[s.collageImg, { flex: 1.1 }]} contentFit="cover" />
            <View style={{ flex: 1, flexDirection: "row", gap: spacing.sm }}>
              <Image source={mosaic[2]!.source} style={[s.collageImg, { flex: 1 }]} contentFit="cover" />
              <Image source={mosaic[3]!.source} style={[s.collageImg, { flex: 1 }]} contentFit="cover" />
            </View>
          </View>
        </View>

        {saved && !!onEditPictures && (
          <Pressable onPress={onEditPictures} style={s.editLink} testID="mood-edit-pictures" accessibilityRole="button">
            <Feather name="image" size={15} color={colors.brandDeep} />
            <Text style={s.editLinkText}>Edit pictures</Text>
          </Pressable>
        )}

        <View style={s.profileCard}>
          <View style={{ flex: 1 }}>
            <Text style={s.profileLabel}>MOOD PROFILE</Text>
            <TextInput value={title} onChangeText={setTitle} onBlur={rename} onSubmitEditing={rename} maxLength={60}
              style={[s.profileTitle, s.titleInput]} testID="mood-title-input" accessibilityLabel="Mood title" />
          </View>
          <Feather name="edit-2" size={16} color={colors.muted} />
        </View>

        {!!error && <Text style={s.err}>{error}</Text>}
        {saved ? (
          <View style={{ gap: spacing.smd }}>
            <Button title="Find places with this mood" icon="search" onPress={() => onFindPlaces(request)} testID="mood-find" />
            <Caption style={s.credit}>It goes into your private chat; nothing is sent until you press send.</Caption>
            {confirmDelete ? (
              <View style={[s.wrap, { justifyContent: "center" }]}>
                <Button title="Delete this mood" variant="danger" small loading={busy === "delete"} onPress={remove} testID="mood-delete-confirm" />
                <Button title="Keep it" variant="outline" small onPress={() => setConfirmDelete(false)} />
              </View>
            ) : <Button title="Delete" variant="ghost" onPress={() => setConfirmDelete(true)} testID="mood-delete" />}
          </View>
        ) : (
          <View style={{ gap: spacing.smd }}>
            <Button title="Save to my moods" icon="bookmark" loading={busy === "save"} onPress={save} testID="mood-save" />
            <Caption style={s.credit}>Save it, then open it from your moods to find places that match this vibe.</Caption>
          </View>
        )}
        <Caption style={[s.credit, { color: colors.faint }]}>Inspiration photos, not the places SeatAll will suggest.</Caption>
      </ScrollView>
    </View>
  );
}

const CREAM = "#FAF0E0";

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surfaceDetail },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: 22, maxWidth: 760, width: "100%", alignSelf: "center" },
  pageTitle: { fontFamily: fonts.display, fontSize: 34, lineHeight: 37, color: colors.onSurface },
  pageSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.muted, marginTop: 4 },
  create: { height: 80, borderRadius: radius.xl, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#E3B9AE", flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  createText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.brandDeep },
  sectionHead: { flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" },
  sectionTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  countText: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  none: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.muted },
  board: { height: 340, borderRadius: radius.xl, overflow: "hidden", justifyContent: "flex-end", backgroundColor: colors.surfaceInverse },
  boardFoot: { padding: 18, gap: spacing.sm },
  boardTitle: { fontFamily: fonts.display, fontSize: 22, color: CREAM },
  boardChip: { height: 24, lineHeight: 22, paddingHorizontal: 10, borderRadius: radius.pill, overflow: "hidden", borderWidth: 1, borderColor: "rgba(255,255,255,0.55)", backgroundColor: "rgba(255,255,255,0.14)", color: "#FFFFFF", fontFamily: fonts.regular, fontSize: 12 },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  chip: { height: 38, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  chipOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  chipText: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.inkSoft },
  credit: { textAlign: "center" },
  tile: { borderRadius: 24, overflow: "hidden", borderWidth: 3, borderColor: "transparent", backgroundColor: colors.surfaceInverse },
  tick: { position: "absolute", top: 10, right: 10, width: 24, height: 24, borderRadius: 12, alignItems: "center", justifyContent: "center" },
  pickTitle: { fontFamily: fonts.display, fontSize: 19, lineHeight: 25, color: colors.onSurface },
  pickSub: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.muted },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: 20, backgroundColor: colors.surfaceDetail, borderTopWidth: 1, borderTopColor: colors.hairSoft },
  sheetTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  sheetSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft },
  fieldLabel: { fontFamily: fonts.medium, fontSize: 14, color: colors.onSurface },
  input: { minHeight: 120, borderRadius: 14, borderWidth: 1.5, borderColor: colors.brandPrimary, backgroundColor: colors.surfaceSecondary, paddingHorizontal: 16, paddingTop: 14, paddingBottom: 36, fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface, textAlignVertical: "top", outlineStyle: "none" } as any,
  inputSpark: { position: "absolute", right: 14, bottom: 12 },
  skip: { alignItems: "center", paddingVertical: spacing.sm },
  skipText: { fontFamily: fonts.regular, fontSize: 15, color: colors.muted },
  essence: { fontFamily: fonts.regular, fontSize: 14.5, color: colors.muted, textAlign: "center" },
  collage: { height: 340, flexDirection: "row", gap: spacing.sm },
  collageImg: { borderRadius: 20, backgroundColor: colors.surfaceInverse },
  profileCard: { flexDirection: "row", alignItems: "center", gap: spacing.md, borderRadius: 16, borderWidth: 1, borderColor: "#E9C8BD", backgroundColor: colors.surfaceSecondary, paddingHorizontal: 18, paddingVertical: 14 },
  profileLabel: { fontFamily: fonts.medium, fontSize: 11, letterSpacing: 1, color: colors.muted },
  profileTitle: { fontFamily: fonts.display, fontSize: 20, color: colors.onSurface, marginTop: 4 },
  editLink: { alignSelf: "center", flexDirection: "row", alignItems: "center", gap: 6, paddingVertical: 4 },
  editLinkText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandDeep },
  titleInput: { padding: 0, outlineStyle: "none" } as any,
  resultBody: { padding: spacing.lg, paddingBottom: spacing["2xl"], gap: 18, maxWidth: 760, width: "100%", alignSelf: "center" },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
}));
