import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { useFocusEffect } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { MIN_PICKS, MOOD_PICTURES, Mood, moodEventRequest, moodRequest, moodTitle, pictureFor, vibesOf } from "../moods";
import { choiceLabel } from "../prefs";
import { deleteMood, getMyMoods, getMyPreferences, saveMood, saveMyPreferences } from "../services/chatApi";
import { AgentAvatar, Button, Caption, EmptyState, Header, Sheet, Skeleton, useToast } from "./ui";

// Mood boards (the v2 design handoff, screen 17: collection → selection → context → result; UX refresh B5, decided
// 2026-10-30). The pictures are inspiration bundled with the app, never venues. "Find places" puts the mood's request
// in your private SeatAll chat for you to send: the agent and our ranking do the finding, not a keyword search here.
// The design's sample boards ("Late night intimate", 12 images) are not shown: only the moods you saved.

const HERO = "candlelit-dinner";
// Quick add: a word, and the picture Create mood opens with already picked.
const QUICK: [string, string][] = [["Date night", "candlelit-dinner"], ["Big group", "burgers-friends"], ["Outdoor", "terrace"],
  ["Live music", "live-jazz"], ["Cozy", "tapas-wine"]];
// The context sheet's vibes (the design's Quiet / Lively / Romantic / Casual / Fancy / Outdoorsy, in our words).
const CONTEXT_VIBES = ["quiet", "lively", "romantic", "casual", "upscale", "outdoor"];
const HEIGHTS = [170, 130, 150, 130, 170, 150, 130, 150, 170, 130];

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
          <Text style={s.pageTitle}>Mood boards</Text>
          <Text style={s.pageSub}>Pick the feeling; SeatAll finds the place.</Text>
        </View>

        <Pressable onPress={() => onNew()} style={({ pressed }) => [s.hero, pressed && { opacity: 0.92 }]} testID="moods-new"
          accessibilityRole="button" accessibilityLabel="Create new mood">
          <Image source={pictureFor(HERO)!.source} style={StyleSheet.absoluteFill} contentFit="cover" />
          <LinearGradient colors={["rgba(28,21,18,0.1)", "rgba(28,21,18,0.9)"]} locations={[0.2, 1]} style={StyleSheet.absoluteFill} />
          <Text style={s.heroPill}>Inspiration gallery</Text>
          <View style={s.heroFoot}>
            <Text style={s.heroTitle}>Create new mood</Text>
            <View style={s.heroArrow}><Feather name="arrow-right" size={20} color="#FFFFFF" /></View>
          </View>
        </Pressable>

        <View style={{ gap: spacing.md }}>
          <View style={s.sectionHead}>
            <Text style={s.sectionTitle}>Your moods</Text>
            {!!moods && <View style={s.countPill}><Text style={s.countText}>{moods.length} {moods.length === 1 ? "board" : "boards"}</Text></View>}
          </View>
          {error ? (
            <EmptyState icon="alert-circle" title="Couldn't load your moods" body={error} action="Try again" onAction={load} />
          ) : !moods ? (
            <View style={s.gridRow}><View style={{ flex: 1 }}><Skeleton height={200} /></View><View style={{ flex: 1 }}><Skeleton height={200} /></View></View>
          ) : moods.length === 0 ? (
            <Text style={s.none}>No moods yet. Make one above: pick a few pictures that feel right.</Text>
          ) : (
            rows(moods).map((row, i) => (
              <View key={i} style={s.gridRow}>
                {row.map((m) => (
                  <Pressable key={m.id} onPress={() => onOpen(m)} style={({ pressed }) => [s.board, pressed && { opacity: 0.9 }]} testID={`mood-${m.id}`}>
                    <View style={s.boardImg}>
                      {!!pictureFor(m.pictures[0]) && <Image source={pictureFor(m.pictures[0])!.source} style={StyleSheet.absoluteFill} contentFit="cover" />}
                      <Text style={s.boardCount}>{m.pictures.length} images</Text>
                    </View>
                    <View>
                      <Text style={s.boardTitle} numberOfLines={1}>{m.title}</Text>
                      <Text style={s.boardSub} numberOfLines={1}>{savedOn(m.created_at)}</Text>
                    </View>
                  </Pressable>
                ))}
                {row.length === 1 && <View style={{ flex: 1 }} />}
              </View>
            ))
          )}
        </View>

        <View style={{ gap: spacing.md }}>
          <Text style={s.kicker}>Quick add</Text>
          <View style={s.wrap}>
            {QUICK.map(([label, pic]) => (
              <Pressable key={label} onPress={() => onNew(pic)} style={s.chip} testID={`moods-quick-${pic}`}>
                <Text style={s.chipText}>{label}</Text>
              </Pressable>
            ))}
          </View>
        </View>
        <Caption style={[s.credit, { color: colors.faint }]}>Inspiration photos from Unsplash. They aren't the places SeatAll suggests.</Caption>
      </ScrollView>
    </View>
  );
}

const rows = <T,>(xs: T[]) => xs.reduce<T[][]>((out, x, i) => { if (i % 2 === 0) out.push([x]); else out[out.length - 1].push(x); return out; }, []);

/** "Create mood": pick at least three pictures, then a vibe or two and a few words (or neither). */
export function MoodCreateScreen({ initial = [], onBack, onDone }: {
  initial?: string[]; onBack: () => void; onDone: (pictures: string[], context: string, vibes: string[]) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [picked, setPicked] = useState<string[]>(initial.filter((k) => pictureFor(k)));
  const [ctxOpen, setCtxOpen] = useState(false);
  const [context, setContext] = useState("");
  const [vibes, setVibes] = useState<string[]>([]);
  const tiles = MOOD_PICTURES.map((p, i) => ({ ...p, h: HEIGHTS[i % HEIGHTS.length] }));
  const cols = [tiles.filter((_, i) => i % 2 === 0), tiles.filter((_, i) => i % 2 === 1)];
  const toggle = (k: string) => setPicked((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]));
  const flip = (v: string) => setVibes((p) => (p.includes(v) ? p.filter((x) => x !== v) : [...p, v]));
  const go = () => { setCtxOpen(false); onDone(picked, context.trim(), vibes); };
  const count = picked.length ? `${picked.length} picked${picked.length < MIN_PICKS ? ` of ${MIN_PICKS}` : ""}` : `pick at least ${MIN_PICKS}`;

  return (
    <View style={s.root} testID="mood-create-screen">
      <Header title="Create mood" subtitle={`Tap what feels right · ${count}`} onBack={onBack} />
      <ScrollView contentContainerStyle={[s.content, { paddingTop: spacing.sm, paddingBottom: 120 }]} showsVerticalScrollIndicator={false}>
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
                    <LinearGradient colors={["rgba(0,0,0,0)", "rgba(0,0,0,0.6)"]} locations={[0.45, 1]} style={StyleSheet.absoluteFill} />
                    <View style={[s.tick, { backgroundColor: on ? colors.brandPrimary : "rgba(255,255,255,0.45)" }]}>
                      {on && <Feather name="check" size={14} color="#FFFFFF" />}
                    </View>
                    <Text style={s.tileLabel}>{choiceLabel("vibes", p.vibe)}{p.words ? ` · ${p.words}` : ""}</Text>
                  </Pressable>
                );
              })}
            </View>
          ))}
        </View>
      </ScrollView>
      <View style={s.footer}>
        <Button title="Continue" disabled={picked.length < MIN_PICKS} onPress={() => setCtxOpen(true)} testID="mood-generate" />
      </View>
      <Sheet visible={ctxOpen} onClose={() => setCtxOpen(false)} testID="mood-context-sheet">
        <View style={{ gap: spacing.md }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.smd }}>
            <AgentAvatar size={32} />
            <Text style={s.sheetTitle}>Add context</Text>
          </View>
          <Text style={s.sheetSub}>A word or two helps SeatAll read the vibe.</Text>
          <Text style={s.kicker}>Atmosphere vibe</Text>
          <View style={s.wrap}>
            {CONTEXT_VIBES.map((v) => {
              const on = vibes.includes(v);
              return (
                <Pressable key={v} onPress={() => flip(v)} style={[s.chip, on && s.chipOn]} testID={`mood-vibe-${v}`}
                  accessibilityRole="checkbox" accessibilityState={{ checked: on }}>
                  <Text style={[s.chipText, on && { color: "#FFFFFF" }]}>{choiceLabel("vibes", v)}</Text>
                </Pressable>
              );
            })}
          </View>
          <TextInput style={s.input} maxLength={200} placeholder="Anything else? e.g. quiet enough to talk" placeholderTextColor={colors.faint}
            value={context} onChangeText={setContext} onSubmitEditing={go} testID="mood-context-input" />
          <Button title="Show my mood" onPress={go} testID="mood-context-continue" />
        </View>
      </Sheet>
    </View>
  );
}

/** "Your mood": a new one (save it) or a saved one (delete it); both can find places or add their vibes to your profile. */
export function MoodResultScreen({ userId, pictures, context, chosenVibes = [], saved, onBack, onFindPlaces, onSaved, onDone }: {
  userId: string; pictures: string[]; context: string; chosenVibes?: string[]; saved?: Mood | null;
  onBack: () => void; onFindPlaces: (request: string) => void; onSaved: () => void; onDone: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const keys = saved?.pictures ?? pictures;
  // the pictures' vibes first, then the ones picked in Add context; at most 5 (a plan's limit)
  const vibes = saved?.vibes ?? [...new Set([...vibesOf(pictures), ...chosenVibes])].slice(0, 5);
  const ctx = saved ? saved.context : context || null;
  const [title, setTitle] = useState(saved?.title ?? moodTitle(vibes));
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const request = moodRequest({ pictures: keys, vibes, context: ctx });
  const eventRequest = moodEventRequest({ pictures: keys, vibes, context: ctx });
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

  if (!pics.length) {
    return <View style={s.root}><Header title="Your mood" onBack={onBack} /><EmptyState icon="image" title="This mood isn't here any more" /></View>;
  }

  return (
    <View style={s.root} testID="mood-result-screen">
      <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        <View style={s.mosaic}>
          <View style={s.mosaicRow}>
            <Image source={mosaic[0]!.source} style={s.mosaicImg} contentFit="cover" />
            <Image source={mosaic[1]!.source} style={s.mosaicImg} contentFit="cover" />
          </View>
          <View style={s.mosaicRow}>
            <Image source={mosaic[2]!.source} style={s.mosaicImg} contentFit="cover" />
            <Image source={mosaic[3]!.source} style={s.mosaicImg} contentFit="cover" />
          </View>
          <LinearGradient colors={["rgba(28,21,18,0.35)", "rgba(28,21,18,0)", "rgba(28,21,18,0.92)"]} locations={[0, 0.3, 1]}
            style={StyleSheet.absoluteFill} pointerEvents="none" />
          <View style={s.mosaicTop}>
            <Pressable onPress={onBack} style={s.glassRound} accessibilityLabel="Back" testID="mood-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
            <Pressable onPress={onDone} style={s.glassPill} testID="mood-done"><Text style={s.glassText}>Done</Text></Pressable>
          </View>
          <View style={s.mosaicFoot}>
            <Text style={s.mosaicKicker}>Mood profile</Text>
            {saved ? <Text style={s.mosaicTitle}>{saved.title}</Text> : (
              <TextInput value={title} onChangeText={setTitle} maxLength={60} style={[s.mosaicTitle, s.titleInput]}
                testID="mood-title-input" accessibilityLabel="Mood title" />
            )}
            <Text style={s.mosaicSub}>{saved ? savedOn(saved.created_at) : "From the pictures you picked. Tap the title to rename it."}</Text>
          </View>
        </View>

        <View style={s.resultBody}>
          {vibes.length > 0 && (
            <View style={s.wrap}>
              {vibes.map((v) => <View key={v} style={s.tag}><Text style={s.tagText}>{choiceLabel("vibes", v)}</Text></View>)}
              {!!ctx && <View style={s.tag}><Text style={s.tagText}>"{ctx}"</Text></View>}
            </View>
          )}
          <View style={s.ask}>
            <AgentAvatar size={34} />
            <View style={{ flex: 1 }}>
              <Text style={s.askKicker}>SEATALL</Text>
              <Text style={s.askText}>Here's what I'll ask for: "{request}"</Text>
              <Caption style={{ marginTop: 4 }}>It goes into your private chat; nothing is sent until you press send. Add who, when or where there.</Caption>
            </View>
          </View>
          {!!error && <Text style={s.err}>{error}</Text>}
          <Button title="Find places with this mood" onPress={() => onFindPlaces(request)} testID="mood-find" />
          <Button title="Find events with this mood" variant="secondary" onPress={() => onFindPlaces(eventRequest)} testID="mood-find-events" />
          {!saved && <Button title="Save to my moods" variant="outline" loading={busy === "save"} onPress={save} testID="mood-save" />}
          {vibes.length > 0 && (
            <Button title="Add these vibes to my profile" variant="ghost" loading={busy === "profile"} onPress={addToProfile} testID="mood-to-profile" />
          )}
          {saved && (confirmDelete ? (
            <View style={[s.wrap, { justifyContent: "center" }]}>
              <Button title="Delete this mood" variant="danger" small loading={busy === "delete"} onPress={remove} testID="mood-delete-confirm" />
              <Button title="Keep it" variant="outline" small onPress={() => setConfirmDelete(false)} />
            </View>
          ) : <Button title="Delete" variant="ghost" onPress={() => setConfirmDelete(true)} testID="mood-delete" />)}
          <Caption style={[s.credit, { color: colors.faint }]}>Inspiration photos, not the places SeatAll will suggest.</Caption>
        </View>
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
  hero: { height: 200, borderRadius: radius.xl, overflow: "hidden", justifyContent: "flex-end", backgroundColor: colors.surfaceInverse },
  heroPill: { position: "absolute", top: 14, left: 14, height: 26, lineHeight: 26, paddingHorizontal: spacing.smd, borderRadius: radius.pill, overflow: "hidden", backgroundColor: "rgba(255,255,255,0.9)", color: colors.brandDeep, fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase" },
  heroFoot: { padding: 18, flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  heroTitle: { fontFamily: fonts.display, fontSize: 26, color: CREAM },
  heroArrow: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  sectionHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  sectionTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  countPill: { height: 32, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: "#EAE7E7", justifyContent: "center" },
  countText: { fontFamily: fonts.regular, fontSize: 13, color: colors.inkSoft },
  none: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.muted },
  gridRow: { flexDirection: "row", gap: spacing.md },
  board: { flex: 1, flexBasis: 0, gap: spacing.sm },
  boardImg: { height: 160, borderRadius: 18, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  boardCount: { position: "absolute", right: 8, bottom: 8, height: 22, lineHeight: 22, paddingHorizontal: spacing.sm, borderRadius: radius.pill, overflow: "hidden", backgroundColor: "rgba(28,21,18,0.75)", color: "#FFFFFF", fontFamily: fonts.regular, fontSize: 11 },
  boardTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  boardSub: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  chip: { height: 38, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  chipOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  chipText: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.inkSoft },
  credit: { textAlign: "center" },
  tile: { borderRadius: 18, overflow: "hidden", borderWidth: 3, borderColor: "transparent", justifyContent: "flex-end", padding: spacing.md, backgroundColor: colors.surfaceInverse },
  tick: { position: "absolute", top: 10, right: 10, width: 24, height: 24, borderRadius: 12, alignItems: "center", justifyContent: "center" },
  tileLabel: { fontFamily: fonts.semibold, fontSize: 13.5, color: "#FFFFFF" },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: 20, backgroundColor: colors.surfaceDetail, borderTopWidth: 1, borderTopColor: colors.hairSoft },
  sheetTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  sheetSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft },
  input: { height: 50, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: 14, fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface },
  mosaic: { height: 360, gap: 3, backgroundColor: colors.surfaceInverse },
  mosaicRow: { flex: 1, flexDirection: "row", gap: 3 },
  mosaicImg: { flex: 1, backgroundColor: "#2a1b14" },
  mosaicTop: { position: "absolute", top: spacing.lg, left: spacing.lg, right: spacing.lg, flexDirection: "row", justifyContent: "space-between" },
  glassRound: { width: 40, height: 40, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", alignItems: "center", justifyContent: "center" },
  glassPill: { height: 40, paddingHorizontal: spacing.lg, borderRadius: 20, backgroundColor: "rgba(255,255,255,0.9)", justifyContent: "center" },
  glassText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  mosaicFoot: { position: "absolute", left: 20, right: 20, bottom: 20, gap: 6 },
  mosaicKicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: "#F1C6A8" },
  mosaicTitle: { fontFamily: fonts.display, fontSize: 36, lineHeight: 38, color: CREAM },
  titleInput: { padding: 0, borderBottomWidth: 1, borderBottomColor: "rgba(250,240,224,0.35)", outlineStyle: "none" } as any,
  mosaicSub: { fontFamily: fonts.regular, fontSize: 14, color: "rgba(250,240,224,0.8)" },
  resultBody: { padding: spacing.lg, paddingTop: 20, paddingBottom: 28, gap: 18, maxWidth: 760, width: "100%", alignSelf: "center" },
  tag: { height: 32, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, justifyContent: "center" },
  tagText: { fontFamily: fonts.medium, fontSize: 13, color: colors.brandDeep },
  ask: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start", backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: 18, padding: 14 },
  askKicker: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.6, color: colors.brandPrimary },
  askText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 21, color: colors.inkSoft, marginTop: 3 },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
}));
