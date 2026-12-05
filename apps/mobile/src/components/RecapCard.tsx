// The recap card (decided with the recap branch): one funny cartoon picture and its caption for an outing, in the group's chat
// and on the plan's screen: a "preview" while a booked plan is still to come, a "recap" after the day (it replaces the preview).
// SeatAll draws it once per plan (POST /api/plans/{id}/recap); asking again shows the saved one.
// The picture route needs a sign-in; the browser sends the session cookie with the image request, like the venue photos.
// Share uses the phone's or browser's share sheet when there is one, else copies the caption; Save opens the picture to keep.

import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import React, { useEffect, useState } from "react";
import { ActivityIndicator, Linking, Platform, Pressable, Text, View } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { compareRecap, getRecap, getRecapCandidates, getRecapVideo, makeRecap, pickRecap, startRecapVideo } from "../services/chatApi";
import { useSession } from "../session";
import { PlanRecap, RecapCandidates, RecapVideo, User } from "../types";
import { Button } from "./ui";

export const recapImageUrl = (planId: string) => `${API_BASE_URL}/api/plans/${planId}/recap/image`;
const CHECK_EVERY_MS = 5000;

/** The card's clip: "Animate it" starts it once (about a minute), then it is checked every few seconds until it plays. */
function ClipBlock({ planId }: { planId: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const { user } = useSession();
  const [clip, setClip] = useState<RecapVideo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const uid = user?.user_id ?? "";
  useEffect(() => {                                           // what there is now (a clip made earlier, or one still being made)
    let live = true;
    if (uid) getRecapVideo(uid, planId).then((c) => live && setClip(c)).catch(() => {});
    return () => { live = false; };
  }, [uid, planId]);
  useEffect(() => {                                           // while it is being made, ask how it is going
    if (clip?.status !== "making" || !uid) return;
    const t = setInterval(() => { getRecapVideo(uid, planId).then(setClip).catch(() => {}); }, CHECK_EVERY_MS);
    return () => clearInterval(t);
  }, [clip?.status, uid, planId]);
  const start = async () => {
    setBusy(true); setError(null);
    try { setClip(await startRecapVideo(uid, planId)); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  if (!clip || !clip.enabled) return null;
  if (clip.status === "ready" && clip.url) {
    const src = `${API_BASE_URL}${clip.url}`;
    return Platform.OS === "web" ? (
      <View style={s.clip} testID="recap-clip">
        {React.createElement("video", { src, poster: recapImageUrl(planId), controls: true, muted: true, loop: true, playsInline: true,
          autoPlay: true, crossOrigin: "use-credentials", style: { width: "100%", aspectRatio: "16 / 9", display: "block", background: "#000" } })}
      </View>
    ) : (
      <Pressable onPress={() => Linking.openURL(src)} style={s.action} testID="recap-clip"><Feather name="play" size={15} color={colors.brandPrimary} />
        <Text style={s.actionText}>Watch the clip</Text></Pressable>
    );
  }
  if (clip.status === "making") {
    return (
      <View style={s.making} testID="recap-clip-making">
        <ActivityIndicator size="small" color={colors.brandPrimary} />
        <Text style={s.note}>Drawing the clip… about a minute. You can leave this screen.</Text>
      </View>
    );
  }
  return (
    <View style={{ gap: 4 }}>
      <Pressable onPress={start} disabled={busy} hitSlop={8} style={s.action} testID="recap-animate">
        <Feather name="film" size={15} color={colors.brandPrimary} />
        <Text style={s.actionText}>{busy ? "Starting…" : clip.status === "failed" ? "Try the clip again" : "Animate it"}</Text>
      </Pressable>
      {(clip.status === "failed" || !!error) && <Text style={s.error} testID="recap-clip-error">{error ?? "The clip didn't work this time."}</Text>}
    </View>
  );
}

export function RecapCard({ planId, caption, kind = "recap", testID }: { planId: string; caption: string; kind?: "preview" | "recap"; testID?: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [failed, setFailed] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const share = async () => {
    const nav: any = Platform.OS === "web" ? (globalThis as any).navigator : null;
    try {
      if (nav?.share) { await nav.share({ title: "SeatAll recap", text: caption }); return; }
      if (nav?.clipboard) { await nav.clipboard.writeText(caption); setNote("Caption copied"); return; }
    } catch { /* closing the share sheet is not an error */ }
  };
  return (
    <View style={s.card} testID={testID ?? "recap-card"}>
      {!failed ? (
        <Image source={{ uri: recapImageUrl(planId) }} style={s.picture} contentFit="cover" transition={150}
          onError={() => setFailed(true)} accessibilityLabel="The recap picture" />
      ) : (
        <View style={[s.picture, s.missing]}><Feather name="image" size={28} color={colors.muted} /></View>
      )}
      <View style={s.body}>
        <Text style={s.kicker}>{kind === "preview" ? "SEATALL PREVIEW" : "SEATALL RECAP"}</Text>
        <Text style={s.caption} testID="recap-caption">{caption}</Text>
        <View style={s.actions}>
          <Pressable onPress={share} hitSlop={8} style={s.action} testID="recap-share">
            <Feather name="share" size={15} color={colors.brandPrimary} /><Text style={s.actionText}>Share</Text>
          </Pressable>
          <Pressable onPress={() => Linking.openURL(recapImageUrl(planId))} hitSlop={8} style={s.action} testID="recap-save">
            <Feather name="download" size={15} color={colors.brandPrimary} /><Text style={s.actionText}>Save picture</Text>
          </Pressable>
          {!!note && <Text style={s.note}>{note}</Text>}
        </View>
        <ClipBlock planId={planId} />
      </View>
    </View>
  );
}

/** The card drawn both ways side by side: the person picks the one to keep (the other is thrown away). */
function ComparePicker({ cands, busy, onPick }: { cands: RecapCandidates; busy: string | null; onPick: (characters: string) => void }) {
  const s = useStyles();
  return (
    <View style={s.compare} testID="recap-compare">
      <Text style={s.askText}>Same night, two ways of drawing the friends. Neutral shows no gender cues; Original lets the model decide. Pick the one to keep.</Text>
      <View style={s.compareRow}>
        {cands.candidates.map((c) => (
          <View key={c.characters} style={s.compareCol} testID={`recap-candidate-${c.characters}`}>
            <Image source={{ uri: `${API_BASE_URL}${c.image_url}` }} style={s.picture} contentFit="cover" transition={150} accessibilityLabel={`${c.label} version`} />
            <Text style={s.compareLabel}>{c.label}{c.characters === cands.default ? " · default" : ""}</Text>
            <Button title={busy === c.characters ? "Keeping…" : "Use this one"} small icon="check" loading={busy === c.characters}
              disabled={!!busy} onPress={() => onPick(c.characters)} testID={`recap-pick-${c.characters}`} />
          </View>
        ))}
      </View>
    </View>
  );
}

/** On a booked plan still to come ("preview") or a past plan ("recap"): the saved card, or a button that has SeatAll make it (a few
 *  seconds). Nothing is made until someone asks. A preview that was saved before the day is replaced by the recap on the next ask. */
export function RecapSection({ user, planId, kind }: { user: User; planId: string; kind: "preview" | "recap" }) {
  const s = useStyles();
  const [recap, setRecap] = useState<PlanRecap | null | undefined>(undefined);   // undefined: still looking
  const [cands, setCands] = useState<RecapCandidates | null>(null);              // both ways drawn, waiting to be picked
  const [busy, setBusy] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [keeping, setKeeping] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getRecap(user.user_id, planId).then((r) => live && setRecap(r)).catch(() => live && setRecap(null));
    getRecapCandidates(user.user_id, planId).then((c) => live && setCands(c.candidates.length ? c : null)).catch(() => {});
    return () => { live = false; };
  }, [user.user_id, planId]);
  const make = async () => {
    setBusy(true); setError(null);
    try { setRecap(await makeRecap(user.user_id, planId)); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const compare = async () => {
    setDrawing(true); setError(null);
    try { setCands(await compareRecap(user.user_id, planId)); } catch (e: any) { setError(e.message); }
    setDrawing(false);
  };
  const pick = async (characters: string) => {
    setKeeping(characters); setError(null);
    try { setRecap(await pickRecap(user.user_id, planId, characters)); setCands(null); } catch (e: any) { setError(e.message); }
    setKeeping(null);
  };
  if (recap === undefined) return null;
  const word = kind === "preview" ? "preview" : "recap";
  const stale = !!recap && kind === "recap" && recap.kind === "preview";      // the night has happened: offer the recap
  const comparing = !!cands && cands.candidates.length > 0;
  return (
    <View style={{ gap: spacing.md }} testID="plan-recap">
      <Text style={s.section}>{kind === "preview" ? "Preview" : "Recap"}</Text>
      {recap && !comparing ? <RecapCard planId={planId} caption={recap.caption} kind={recap.kind} /> : null}
      {comparing ? <ComparePicker cands={cands!} busy={keeping} onPick={pick} /> : null}
      {!comparing && (!recap || stale) && (
        <View style={s.ask}>
          <Text style={s.askText}>
            {stale ? "The night has happened. Want a recap picture to replace the preview?"
              : kind === "preview" ? "Want a funny picture to get everyone ready? SeatAll draws one cartoon of the night to come."
                : "Want a funny picture of this night to share? SeatAll draws one cartoon for the whole group."}
          </Text>
          <Button title={busy ? "Drawing… a few seconds" : `Make a ${word}`} icon="image" onPress={make} loading={busy} disabled={drawing} testID="recap-make" />
        </View>
      )}
      {!comparing && (
        <Pressable onPress={compare} disabled={drawing || busy} hitSlop={8} style={s.action} testID="recap-compare-start">
          <Feather name="columns" size={15} color={s.actionText.color as string} />
          <Text style={s.actionText}>{drawing ? "Drawing both… about 10 seconds" : recap && !stale ? "Try another style (replaces this card)" : "Compare two styles"}</Text>
        </Pressable>
      )}
      {!!error && <Text style={s.error} testID="recap-error">{error}</Text>}
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  card: { borderRadius: radius.lg, overflow: "hidden", backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, maxWidth: 520 },
  picture: { width: "100%", aspectRatio: 16 / 9, backgroundColor: colors.paperDeep },
  missing: { alignItems: "center", justifyContent: "center" },
  body: { padding: spacing.md, gap: 6 },
  kicker: { fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1, color: colors.brandPrimary },
  caption: { fontFamily: fonts.display, fontSize: 19, lineHeight: 24, color: colors.onSurface },
  actions: { flexDirection: "row", alignItems: "center", gap: spacing.lg, marginTop: 4, flexWrap: "wrap" },
  action: { flexDirection: "row", alignItems: "center", gap: 6 },
  actionText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary },
  note: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  clip: { borderRadius: radius.md, overflow: "hidden", marginTop: 6 },
  making: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: 6 },
  section: { fontFamily: fonts.semibold, fontSize: 17, color: colors.onSurface },
  compare: { gap: spacing.md, padding: spacing.md, borderRadius: radius.lg, backgroundColor: colors.paperDeep },
  compareRow: { flexDirection: "row", flexWrap: "wrap", gap: spacing.md },
  compareCol: { flex: 1, minWidth: 240, gap: spacing.sm },
  compareLabel: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  ask: { gap: spacing.md, padding: spacing.md, borderRadius: radius.lg, backgroundColor: colors.paperDeep },
  askText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.onSurface },
  error: { fontFamily: fonts.regular, fontSize: 13, color: colors.error },
}));
