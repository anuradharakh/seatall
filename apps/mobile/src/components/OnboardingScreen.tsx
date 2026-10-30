import Feather from "@react-native-vector-icons/feather";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { PREF_META, PrefField, Prefs, prefSummary } from "../prefs";
import { CalendarStatus, getCalendarStatus, startCalendarConnect } from "../services/calendarApi";
import { getMyPreferences, saveMyPreferences } from "../services/chatApi";
import { Choices, PrefPicker } from "./PreferencesPanel";
import { Body, Button, Caption, Chip, Display, Kicker, Skeleton } from "./ui";

// Onboarding (the prototype's four steps) on our preference model (UX refresh B4b). Offered, never forced:
// every step can be skipped, and a skipped or untouched field stays "never answered", so the agent can still ask.
// "None" is an answer of its own (a chip). Each step saves what you touched when you continue (source
// "onboarding"), so leaving halfway keeps it. "Prefer not to say" lives on the Profile.

const STEPS: { title: string; body: string; fields: PrefField[] }[] = [
  { title: "Any dietary needs?", body: "So every place works for everyone at the table.", fields: ["dietary", "cuisines_like", "cuisines_dislike"] },
  { title: "What's your style?", body: "A hint when SeatAll balances the group, never shared by name.", fields: ["budget_tier", "vibes"] },
  { title: "Where and when?", body: "Only you see these. SeatAll uses them for \"closer to me\" and to suggest times.", fields: ["home_area", "preferred_times"] },
];
const LISTS: PrefField[] = ["dietary", "cuisines_like", "cuisines_dislike", "vibes", "preferred_times"];

export default function OnboardingScreen({ userId, userName, onDone }: { userId: string; userName?: string; onDone: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [choices, setChoices] = useState<Choices>({ dietary: [], preferred_times: [] });
  const [loadError, setLoadError] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Partial<Record<PrefField, any>>>({});
  const [none, setNone] = useState<Set<PrefField>>(new Set());
  const [touched, setTouched] = useState<Set<PrefField>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calNote, setCalNote] = useState<string | null>(null);

  useEffect(() => {
    getMyPreferences(userId).then((r) => {
      setPrefs(r.fields); setChoices(r.choices);
      // start from what you already answered, so coming back doesn't lose it
      const start: Partial<Record<PrefField, any>> = {};
      const nones = new Set<PrefField>();
      for (const [f, e] of Object.entries(r.fields) as [PrefField, Prefs[PrefField]][]) {
        if (e.state !== "answered") continue;
        if (Array.isArray(e.value) && e.value.length === 0) nones.add(f); else start[f] = e.value;
      }
      setDraft(start); setNone(nones);
    }).catch((e) => setLoadError(e.message));
    getCalendarStatus(userId).then(setCal).catch(() => setCal(null));
  }, [userId]);

  const change = (f: PrefField, v: any) => {
    setDraft((d) => ({ ...d, [f]: v }));
    setNone((n) => { const x = new Set(n); x.delete(f); return x; });
    setTouched((t) => new Set(t).add(f));
  };
  const chooseNone = (f: PrefField) => {
    setDraft((d) => ({ ...d, [f]: [] }));
    setNone((n) => new Set(n).add(f));
    setTouched((t) => new Set(t).add(f));
  };

  const last = step === STEPS.length;
  const saveStep = async () => {
    const changes: Partial<Record<PrefField, any>> = {};
    for (const f of STEPS[step].fields) {
      if (!touched.has(f)) continue;
      if (none.has(f)) changes[f] = [];
      else if (draft[f] != null && !(Array.isArray(draft[f]) && draft[f].length === 0)) changes[f] = draft[f];
    }
    if (!Object.keys(changes).length) return true;
    setBusy(true); setError(null);
    try { const r = await saveMyPreferences(userId, changes, [], "onboarding"); setPrefs(r.fields); return true; }
    catch (e: any) { setError(e.message); return false; }
    finally { setBusy(false); }
  };
  const next = async () => { if (await saveStep()) { setError(null); setStep(step + 1); } };
  const connect = async () => setCalNote(await startCalendarConnect(userId));

  return (
    <View style={s.root} testID="onboarding-screen">
      <View style={s.top}>
        <Pressable onPress={() => (step ? setStep(step - 1) : onDone())} hitSlop={8} accessibilityLabel="Back">
          <Feather name="arrow-left" size={22} color={colors.onSurface} />
        </Pressable>
        <View style={s.progress}>
          {[...STEPS, null].map((_, i) => <View key={i} style={[s.bar, i <= step && { backgroundColor: colors.brandPrimary }]} />)}
        </View>
        {!last ? (
          <Pressable onPress={() => { setError(null); setStep(step + 1); }} hitSlop={8} testID="onboarding-skip">
            <Text style={s.skip}>Skip</Text>
          </Pressable>
        ) : <View style={{ width: 30 }} />}
      </View>

      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
        <Kicker style={{ color: colors.brandPrimary }}>Step {step + 1} of {STEPS.length + 1}</Kicker>
        {loadError ? <Body muted>{loadError}</Body> : !prefs ? <Skeleton height={260} /> : !last ? (
          <>
            <Display style={s.title}>{STEPS[step].title}</Display>
            <Body muted>{STEPS[step].body}</Body>
            {STEPS[step].fields.map((f) => (
              <View key={f} style={{ gap: spacing.md }}>
                <Kicker>{PREF_META[f].title}</Kicker>
                {LISTS.includes(f) && (
                  <View style={{ alignSelf: "flex-start" }}>
                    <Chip label={PREF_META[f].none} icon="minus-circle" selected={none.has(f)} onPress={() => chooseNone(f)} testID={`onboarding-none-${f}`} />
                  </View>
                )}
                <PrefPicker field={f} value={none.has(f) ? [] : draft[f] ?? (LISTS.includes(f) ? [] : null)} onChange={(v) => change(f, v)} choices={choices} />
              </View>
            ))}
          </>
        ) : (
          <>
            <Display style={s.title}>You're almost set{userName ? `, ${userName}` : ""}.</Display>
            <Body muted>This is what SeatAll knows now. Change any of it on your Profile; anything left open, SeatAll may ask about in chat.</Body>
            <View style={s.summary}>
              {(Object.keys(PREF_META) as PrefField[]).map((f) => (
                <View key={f} style={s.sumRow}>
                  <Caption style={{ width: 130 }}>{PREF_META[f].title}</Caption>
                  <Text style={[s.sumValue, prefs[f].state !== "answered" && { color: colors.muted }]} numberOfLines={2}>{prefSummary(f, prefs[f])}</Text>
                </View>
              ))}
            </View>
            <Pressable onPress={cal?.connected ? undefined : connect} style={s.setup} testID="onboarding-calendar">
              <View style={s.setupIcon}><Feather name="calendar" size={18} color={colors.brandPrimary} /></View>
              <View style={{ flex: 1 }}>
                <Text style={s.setupTitle}>Calendar</Text>
                <Caption>{cal?.connected ? "Google Calendar connected" : "Connect Google so SeatAll finds times when everyone is free"}</Caption>
              </View>
              <Feather name={cal?.connected ? "check-circle" : "chevron-right"} size={18} color={cal?.connected ? colors.success : colors.faint} />
            </Pressable>
            {!!calNote && <Caption style={{ color: colors.error }}>{calNote}</Caption>}
          </>
        )}
        {!!error && <Text style={s.err}>{error}</Text>}
      </ScrollView>

      <View style={s.footer}>
        <Button testID="onboarding-continue" title={last ? "Done" : "Continue"} icon={last ? "check" : "arrow-right"} loading={busy}
          disabled={!prefs} onPress={() => (last ? onDone() : next())} />
      </View>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  top: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingHorizontal: spacing.lg, paddingVertical: spacing.md, maxWidth: 640, width: "100%", alignSelf: "center" },
  progress: { flex: 1, flexDirection: "row", gap: 6 },
  bar: { flex: 1, height: 4, borderRadius: 2, backgroundColor: colors.hairSoft },
  skip: { fontFamily: fonts.semibold, fontSize: 14, color: colors.muted },
  content: { padding: spacing.lg, paddingBottom: 140, gap: spacing.lg, maxWidth: 640, width: "100%", alignSelf: "center" },
  title: { fontSize: 34, lineHeight: 38 },
  summary: { padding: spacing.lg, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, gap: spacing.sm },
  sumRow: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start" },
  sumValue: { flex: 1, fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  setup: { flexDirection: "row", gap: spacing.md, alignItems: "center", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  setupIcon: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  setupTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.md, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));
