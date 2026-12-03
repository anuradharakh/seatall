// The recap card (decided with the recap branch): one funny cartoon picture and its caption for an outing, in the group's chat
// and on the plan's screen: a "preview" while a booked plan is still to come, a "recap" after the day (it replaces the preview).
// SeatAll draws it once per plan (POST /api/plans/{id}/recap); asking again shows the saved one.
// The picture route needs a sign-in; the browser sends the session cookie with the image request, like the venue photos.
// Share uses the phone's or browser's share sheet when there is one, else copies the caption; Save opens the picture to keep.

import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import React, { useEffect, useState } from "react";
import { Linking, Platform, Pressable, Text, View } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getRecap, makeRecap } from "../services/chatApi";
import { PlanRecap, User } from "../types";
import { Button } from "./ui";

export const recapImageUrl = (planId: string) => `${API_BASE_URL}/api/plans/${planId}/recap/image`;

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
      </View>
    </View>
  );
}

/** On a booked plan still to come ("preview") or a past plan ("recap"): the saved card, or a button that has SeatAll make it (a few
 *  seconds). Nothing is made until someone asks. A preview that was saved before the day is replaced by the recap on the next ask. */
export function RecapSection({ user, planId, kind }: { user: User; planId: string; kind: "preview" | "recap" }) {
  const s = useStyles();
  const [recap, setRecap] = useState<PlanRecap | null | undefined>(undefined);   // undefined: still looking
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getRecap(user.user_id, planId).then((r) => live && setRecap(r)).catch(() => live && setRecap(null));
    return () => { live = false; };
  }, [user.user_id, planId]);
  const make = async () => {
    setBusy(true); setError(null);
    try { setRecap(await makeRecap(user.user_id, planId)); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  if (recap === undefined) return null;
  const word = kind === "preview" ? "preview" : "recap";
  const stale = !!recap && kind === "recap" && recap.kind === "preview";      // the night has happened: offer the recap
  return (
    <View style={{ gap: spacing.md }} testID="plan-recap">
      <Text style={s.section}>{kind === "preview" ? "Preview" : "Recap"}</Text>
      {recap ? <RecapCard planId={planId} caption={recap.caption} kind={recap.kind} /> : null}
      {(!recap || stale) && (
        <View style={s.ask}>
          <Text style={s.askText}>
            {stale ? "The night has happened. Want a recap picture to replace the preview?"
              : kind === "preview" ? "Want a funny picture to get everyone ready? SeatAll draws one cartoon of the night to come."
                : "Want a funny picture of this night to share? SeatAll draws one cartoon for the whole group."}
          </Text>
          <Button title={busy ? "Drawing… a few seconds" : `Make a ${word}`} icon="image" onPress={make} loading={busy} testID="recap-make" />
          {!!error && <Text style={s.error} testID="recap-error">{error}</Text>}
        </View>
      )}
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
  section: { fontFamily: fonts.semibold, fontSize: 17, color: colors.onSurface },
  ask: { gap: spacing.md, padding: spacing.md, borderRadius: radius.lg, backgroundColor: colors.paperDeep },
  askText: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.onSurface },
  error: { fontFamily: fonts.regular, fontSize: 13, color: colors.error },
}));
