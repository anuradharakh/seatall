import React, { useCallback, useEffect, useState } from "react";
import { View, Text, TextInput, Pressable, StyleSheet, Image } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { API_BASE_URL } from "../constants/api";
import { PlaceGalleryModal } from "./PlaceGallery";
import { BookOverrides, BookResult, StreetCam, bookPlan, cancelBooking, getStreetCams } from "../services/chatApi";

const LABEL: Record<string, string> = { phone: "Mobile number", party_size: "Party size", date: "Date (YYYY-MM-DD)", time_of_day: "Time (e.g. 6:30pm)" };

/** Book a venue for the plan: shows exactly what will be booked (and any fee), then books on the organizer's click. */
export function BookPanel({ userId, planId, optionId, venueName, onClose, onDone }: {
  userId: string; planId: string; optionId: string; venueName: string; onClose: () => void; onDone: () => void;
}) {
  const [result, setResult] = useState<BookResult | null>(null);
  const [overrides, setOverrides] = useState<BookOverrides>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async (confirm: boolean, o: BookOverrides) => {
    setBusy(true); setError(null);
    try {
      const r = await bookPlan(userId, planId, optionId, confirm, o);
      setResult(r);
      if (r.booked) onDone();
    } catch (e: any) { setError(e.message || "Couldn't reach the booking system."); }
    setBusy(false);
  }, [userId, planId, optionId, onDone]);

  useEffect(() => { run(false, {}); }, [run]);

  const recheck = () => {
    const next: BookOverrides = { ...overrides };
    if (typed.phone) next.phone = typed.phone;
    if (typed.party_size) next.party_size = Number(typed.party_size);
    if (typed.date) next.date = typed.date;
    if (typed.time_of_day) next.time = typed.time_of_day;
    setOverrides(next);
    run(false, next);
  };
  const pickTime = (t: string) => { const next = { ...overrides, time: t }; setOverrides(next); run(false, next); };

  const missing = result?.missing ?? [];
  const ready = result?.reason === "needs_confirmation";

  return (
    <View style={styles.panel}>
      <Text style={styles.kicker}>BOOK {venueName.toUpperCase()}</Text>
      {busy && <Text style={styles.body}>Checking the table…</Text>}
      {!!error && <Text style={styles.err}>{error}</Text>}

      {!busy && result?.booked && (
        <>
          <Text style={styles.done}>Booked ✓</Text>
          <Text style={styles.body}>{result.message}</Text>
          <Pressable onPress={onClose} style={styles.ghost}><Text style={styles.ghostText}>Close</Text></Pressable>
        </>
      )}

      {!busy && !result?.booked && ready && (
        <>
          <Text style={styles.body}>{result?.confirmation?.summary}</Text>
          <View style={styles.row}>
            <Pressable onPress={() => run(true, overrides)} style={styles.go}><Text style={styles.goText}>Confirm booking</Text></Pressable>
            <Pressable onPress={onClose} style={styles.ghost}><Text style={styles.ghostText}>Not now</Text></Pressable>
          </View>
        </>
      )}

      {!busy && !result?.booked && !ready && !!result && (
        <>
          <Text style={styles.body}>{result.message}</Text>
          {missing.map((k) => (
            <TextInput key={k} style={styles.input} placeholder={LABEL[k] || k} placeholderTextColor={COLORS.faint}
              value={typed[k] || ""} onChangeText={(v) => setTyped((t) => ({ ...t, [k]: v }))}
              keyboardType={k === "phone" || k === "party_size" ? "phone-pad" : "default"} />
          ))}
          {!!result.alternatives?.length && (
            <View style={styles.row}>
              {result.alternatives.map((t) => (
                <Pressable key={t} onPress={() => pickTime(t)} style={styles.chip}><Text style={styles.chipText}>{t}</Text></Pressable>
              ))}
            </View>
          )}
          <View style={styles.row}>
            {missing.length > 0 && <Pressable onPress={recheck} style={styles.go}><Text style={styles.goText}>Check again</Text></Pressable>}
            <Pressable onPress={onClose} style={styles.ghost}><Text style={styles.ghostText}>Close</Text></Pressable>
          </View>
        </>
      )}
      {!busy && !!error && <Pressable onPress={onClose} style={styles.ghost}><Text style={styles.ghostText}>Close</Text></Pressable>}
    </View>
  );
}

/** Public traffic cameras near the venue: street, weather and foot-traffic context (never the dining room). */
function StreetCams({ userId, planId }: { userId: string; planId: string }) {
  const [cams, setCams] = useState<StreetCam[]>([]);
  useEffect(() => { getStreetCams(userId, planId).then(setCams).catch(() => setCams([])); }, [userId, planId]);
  if (!cams.length) return null;
  const dist = (m: number) => (m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1609).toFixed(1)} mi`);
  return (
    <View style={styles.cams}>
      <Text style={styles.kicker}>AROUND THE RESTAURANT · LIVE</Text>
      <View style={styles.row}>
        {cams.map((c) => (
          <View key={c.image_path} style={styles.cam}>
            <Image source={{ uri: `${API_BASE_URL}${c.image_path}` }} style={styles.camImg} resizeMode="cover" />
            <Text style={styles.camLabel} numberOfLines={1}>{c.label}</Text>
            <Text style={styles.camMeta}>{dist(c.distance_m)} away · {c.age_min} min ago</Text>
          </View>
        ))}
      </View>
      <Text style={styles.camNote}>Public traffic cameras show the street, not the dining room.</Text>
    </View>
  );
}

/** The booking this plan has, with the organizer's Cancel button (preview the fee, then confirm). */
export function BookingBanner({ userId, planId, optionId, venueName, when, code, isOrganizer, onChanged }: {
  userId: string; planId: string; optionId: string; venueName: string; when: string; code: string | null; isOrganizer: boolean; onChanged: () => void;
}) {
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [gallery, setGallery] = useState(false);

  const preview = async () => {
    setBusy(true); setError(null);
    try { setAsking((await cancelBooking(userId, planId, false)).message.replace(/ Ask the user.*$/, "")); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const confirm = async () => {
    setBusy(true); setError(null);
    try { await cancelBooking(userId, planId, true); setAsking(null); onChanged(); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  return (
    <View style={styles.banner}>
      <Text style={styles.kicker}>BOOKED ✓</Text>
      <Text style={styles.bannerTitle}>{venueName}</Text>
      <Text style={styles.body}>{when}{code ? ` · ${code}` : ""}</Text>
      {!!error && <Text style={styles.err}>{error}</Text>}
      <StreetCams userId={userId} planId={planId} />
      <Pressable onPress={() => setGallery(true)} style={styles.ghost}><Text style={styles.ghostText}>Photos & live cameras</Text></Pressable>
      {gallery && <PlaceGalleryModal userId={userId} planId={planId} optionId={optionId} name={venueName} onClose={() => setGallery(false)} />}
      {isOrganizer && !asking && (
        <Pressable disabled={busy} onPress={preview} style={styles.ghost}><Text style={styles.ghostText}>Cancel booking</Text></Pressable>
      )}
      {!!asking && (
        <>
          <Text style={styles.body}>{asking}</Text>
          <View style={styles.row}>
            <Pressable disabled={busy} onPress={confirm} style={styles.danger}><Text style={styles.goText}>Yes, cancel booking</Text></Pressable>
            <Pressable onPress={() => setAsking(null)} style={styles.ghost}><Text style={styles.ghostText}>Keep it</Text></Pressable>
          </View>
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  panel: { marginTop: 10, backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.border, borderRadius: 18, padding: 14, gap: 8 },
  banner: { marginTop: 10, backgroundColor: COLORS.paperDeep, borderWidth: 2, borderColor: COLORS.good, borderRadius: 18, padding: 14, gap: 6 },
  kicker: { fontFamily: FONT.bold, fontSize: 10.5, color: COLORS.primary, letterSpacing: 1.2 },
  bannerTitle: { fontFamily: FONT.display, fontSize: 20, color: COLORS.text },
  body: { fontFamily: FONT.regular, fontSize: 14, lineHeight: 20, color: COLORS.text },
  done: { fontFamily: FONT.display, fontSize: 20, color: COLORS.good },
  err: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.primary },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center", marginTop: 4 },
  go: { paddingHorizontal: 16, paddingVertical: 9, borderRadius: 999, backgroundColor: COLORS.good },
  danger: { paddingHorizontal: 16, paddingVertical: 9, borderRadius: 999, backgroundColor: COLORS.primary },
  goText: { fontFamily: FONT.bold, fontSize: 13, color: "#fff" },
  ghost: { alignSelf: "flex-start", paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  ghostText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.muted },
  cams: { marginTop: 4, gap: 6 },
  cam: { width: 150, gap: 2 },
  camImg: { width: 150, height: 100, borderRadius: 10, backgroundColor: COLORS.border },
  camLabel: { fontFamily: FONT.semibold, fontSize: 12.5, color: COLORS.text },
  camMeta: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.muted },
  camNote: { fontFamily: FONT.regular, fontSize: 11.5, color: COLORS.faint },
  chip: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, borderWidth: 1, borderColor: COLORS.primary },
  chipText: { fontFamily: FONT.semibold, fontSize: 12.5, color: COLORS.primary },
  input: { backgroundColor: COLORS.card, borderWidth: 1, borderColor: COLORS.border, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 8, fontFamily: FONT.regular, fontSize: 14, color: COLORS.text },
});
