import Feather from "@react-native-vector-icons/feather";
import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { AVOID_CHIPS, CUISINE_TILES, DIET_CHIPS, GRID_DAYS, GRID_PARTS, LOVE_GROUPS, Tile } from "../onboarding";
import { BUDGETS, PrefField, Prefs } from "../prefs";
import { CalendarStatus, disconnectCalendar, getCalendarStatus, startCalendarConnect } from "../services/calendarApi";
import { getMe, getMyPreferences, saveMyPreferences, updateMe } from "../services/chatApi";
import { ComingSoon, Skeleton } from "./ui";

// Onboarding (the v2 design handoff, screen 3; decision D4: follow it). Four steps:
//   1. profile: full name and @username (required, PUT /api/me), photo coming soon, optional Google Calendar;
//   2. your plate: dietary, cuisines you love (photo tiles), cuisines to avoid;
//   3. what you love to do (21 photo tiles -> activity ids) and your spending style;
//   4. when you're usually free: the week grid (per-day usual times, B-V3).
// Skip only after step 1. Each step saves what you touched when you continue (source "onboarding"); anything left
// untouched stays "never answered", so SeatAll can still ask in chat. Offered from Home and Profile, never at sign-up
// (there is none until S12).

const STEPS = 4;
const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();

export default function OnboardingScreen({ userId, userName, onDone }: { userId: string; userName?: string; onDone: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [step, setStep] = useState(1);
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // step 1
  const [name, setName] = useState("");
  const [handle, setHandle] = useState("");
  const [saved, setSaved] = useState({ name: "", handle: "" });
  const [cal, setCal] = useState<CalendarStatus | null>(null);
  const [calNote, setCalNote] = useState<string | null>(null);
  // steps 2-4 (values as saved), and which fields were touched
  const [diet, setDiet] = useState<string[]>([]);
  const [likes, setLikes] = useState<string[]>([]);
  const [avoid, setAvoid] = useState<string[]>([]);
  const [loves, setLoves] = useState<string[]>([]);
  const [budget, setBudget] = useState<number | null>(null);
  const [times, setTimes] = useState<string[]>([]);
  const [touched, setTouched] = useState<Set<PrefField>>(new Set());

  useEffect(() => {
    const answered = (p: Prefs, f: PrefField) => (p[f]?.state === "answered" ? p[f].value : null);
    Promise.all([getMe(userId), getMyPreferences(userId)]).then(([me, r]) => {
      const n = me.full_name || userName || "";
      setName(n); setHandle(me.handle ?? ""); setSaved({ name: n, handle: me.handle ?? "" });
      const p = r.fields;
      setDiet(answered(p, "dietary") ?? []); setLikes(answered(p, "cuisines_like") ?? []);
      setAvoid(answered(p, "cuisines_dislike") ?? []); setLoves((p as any).activity_interests?.state === "answered" ? (p as any).activity_interests.value : []);
      setBudget(answered(p, "budget_tier")); setTimes(answered(p, "preferred_times") ?? []);
      setReady(true);
    }).catch((e) => setLoadError(e.message));
    getCalendarStatus(userId).then(setCal).catch(() => setCal(null));
  }, [userId]);

  const touch = (f: PrefField | "activity_interests") => setTouched((t) => new Set(t).add(f as PrefField));
  const toggleIn = (list: string[], v: string) => (list.some((x) => same(x, v)) ? list.filter((x) => !same(x, v)) : [...list, v]);

  const saveStep = async (): Promise<boolean> => {
    setError(null);
    if (step === 1) {
      const change: { full_name?: string; handle?: string } = {};
      if (name.trim() !== saved.name) change.full_name = name.trim();
      if (handle.trim().replace(/^@/, "").toLowerCase() !== saved.handle) change.handle = handle.trim();
      if (!Object.keys(change).length) return true;
      const me = await updateMe(userId, change);
      setSaved({ name: me.full_name, handle: me.handle }); setHandle(me.handle);
      return true;
    }
    const fields: Record<number, string[]> = { 2: ["dietary", "cuisines_like", "cuisines_dislike"], 3: ["activity_interests", "budget_tier"], 4: ["preferred_times"] };
    const value: Record<string, unknown> = { dietary: diet, cuisines_like: likes, cuisines_dislike: avoid, activity_interests: loves, budget_tier: budget, preferred_times: times };
    const changes: Record<string, unknown> = {};
    for (const f of fields[step]) if (touched.has(f as PrefField) && value[f] != null) changes[f] = value[f];
    if (!Object.keys(changes).length) return true;
    await saveMyPreferences(userId, changes as any, [], "onboarding");
    return true;
  };
  const next = async () => {
    setBusy(true);
    try { if (await saveStep()) { if (step < STEPS) setStep(step + 1); else onDone(); } }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const back = () => { setError(null); step === 1 ? onDone() : setStep(step - 1); };
  const calToggle = async () => {
    setCalNote(null);
    if (cal?.connected) { await disconnectCalendar(userId).catch(() => {}); getCalendarStatus(userId).then(setCal).catch(() => {}); }
    else setCalNote(await startCalendarConnect(userId));
  };

  const needName = step === 1 && !(name.trim() && handle.trim().replace(/^@/, ""));
  const calOn = !!cal?.connected;

  return (
    <View style={s.root} testID="onboarding-screen">
      <View style={s.top}>
        <Pressable onPress={back} style={s.back} accessibilityLabel="Back" testID="onboarding-back"><Feather name="arrow-left" size={18} color={colors.onSurface} /></Pressable>
        <View style={{ flexDirection: "row", gap: 6 }}>
          {Array.from({ length: STEPS }, (_, i) => <View key={i} style={[s.dash, { backgroundColor: i < step ? colors.brandPrimary : colors.border }]} />)}
        </View>
        {step > 1 ? (
          <Pressable onPress={onDone} hitSlop={8} style={{ height: 44, justifyContent: "center", paddingHorizontal: 6 }} testID="onboarding-skip"><Text style={s.skip}>Skip</Text></Pressable>
        ) : <View style={{ width: 44 }} />}
      </View>

      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
        {loadError ? <Text style={s.err}>{loadError}</Text> : !ready ? <Skeleton height={300} /> : step === 1 ? (
          <>
            <View style={{ alignItems: "center", gap: 10 }}>
              <Text style={s.kicker}>Step 1 of 4</Text>
              <Text style={[s.title, { textAlign: "center" }]}>Let's set up your profile.</Text>
              <Text style={[s.lead, { textAlign: "center" }]}>So your friends know it's you.</Text>
              <View style={{ marginTop: 8, opacity: 0.6 }} accessibilityLabel="Add a photo, coming soon">
                <View style={s.photo}><Feather name="camera" size={30} color="#C9A47E" /></View>
                <View style={s.photoPlus}><Feather name="plus" size={16} color="#FFFFFF" /></View>
              </View>
              <ComingSoon inline />
            </View>
            <View style={{ gap: 14 }}>
              <View style={{ gap: 6 }}>
                <Text style={s.label}>Full name</Text>
                <TextInput value={name} onChangeText={setName} placeholder="e.g. Anu Sharma" placeholderTextColor={colors.faint}
                  style={s.input} maxLength={100} testID="onboarding-name" />
              </View>
              <View style={{ gap: 6 }}>
                <Text style={s.label}>Username</Text>
                <View style={[s.input, { flexDirection: "row", alignItems: "center", gap: 4 }]}>
                  <Text style={{ color: colors.faint, fontSize: 15, fontFamily: fonts.regular }}>@</Text>
                  <TextInput value={handle} onChangeText={(v) => setHandle(v.replace(/^@/, ""))} placeholder="anusharma" placeholderTextColor={colors.faint}
                    autoCapitalize="none" autoCorrect={false} maxLength={30} style={s.inputInner} testID="onboarding-handle" />
                </View>
                <Text style={s.help}>How friends find and tag you</Text>
              </View>
              <View style={[s.calCard, calOn && { borderColor: colors.success }]}>
                <View style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
                  <View style={[s.calIcon, { backgroundColor: calOn ? colors.successSoft : colors.surfaceTertiary }]}>
                    <Feather name="calendar" size={20} color={calOn ? colors.success : colors.brandPrimary} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                      <Text style={s.label}>Calendar sync</Text>
                      <Text style={s.optional}>Optional</Text>
                    </View>
                    <Text style={s.calText}>{calOn ? "Connected. SeatAll sees only when you're busy, never what you're doing."
                      : "Let SeatAll find the night everyone's free. Busy/free only, never event details."}</Text>
                  </View>
                </View>
                <Pressable onPress={calToggle} disabled={cal?.configured === false} testID="onboarding-calendar"
                  style={[s.calBtn, { backgroundColor: calOn ? colors.successSoft : colors.brandPrimary }, cal?.configured === false && { opacity: 0.45 }]}>
                  {calOn && <Feather name="check" size={16} color={colors.success} />}
                  <Text style={[s.calBtnText, { color: calOn ? colors.success : "#FFFFFF" }]}>
                    {calOn ? "Connected · tap to disconnect" : cal?.configured === false ? "Calendar sync isn't set up yet" : "Connect Google Calendar"}
                  </Text>
                </Pressable>
                {!!calNote && <Text style={s.err}>{calNote}</Text>}
              </View>
            </View>
          </>
        ) : step === 2 ? (
          <>
            <StepHead n={2} title="What's on your plate?" lead={'Only you see this. The group just hears "one vegetarian".'} />
            <Section label="Dietary needs">
              <View style={s.wrap}>
                {DIET_CHIPS.map(([label, v]) => {
                  const on = diet.includes(v);
                  return (
                    <Pressable key={v} onPress={() => { setDiet(toggleIn(diet, v)); touch("dietary"); }} testID={`ob-diet-${v}`}
                      style={[s.chip, { backgroundColor: on ? colors.brandPrimary : colors.surfaceTertiary, borderColor: on ? colors.brandPrimary : colors.border }]}>
                      <Text style={[s.chipText, { color: on ? "#FFFFFF" : colors.clayInk }]}>{label}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </Section>
            <Section label="Cuisines you love" right={`${likes.filter((l) => CUISINE_TILES.some((t) => same(t.value, l))).length} picked`}>
              <View style={s.grid}>
                {CUISINE_TILES.map((t) => (
                  <PhotoTile key={t.value} tile={t} height={118} on={likes.some((l) => same(l, t.value))}
                    onPress={() => { setLikes(toggleIn(likes, t.value)); setAvoid(avoid.filter((a) => !same(a, t.value))); touch("cuisines_like"); touch("cuisines_dislike"); }}
                    testID={`ob-cuisine-${t.value}`} />
                ))}
              </View>
            </Section>
            <Section label="Cuisines to avoid" right="Optional">
              <View style={s.wrap}>
                {AVOID_CHIPS.map(([label, v]) => {
                  const on = avoid.some((a) => same(a, v));
                  return (
                    <Pressable key={v} onPress={() => { setAvoid(toggleIn(avoid, v)); setLikes(likes.filter((l) => !same(l, v))); touch("cuisines_dislike"); touch("cuisines_like"); }}
                      testID={`ob-avoid-${v}`}
                      style={[s.chip, { paddingLeft: 10, flexDirection: "row", gap: 6, backgroundColor: on ? colors.onSurface : colors.surfaceSecondary, borderColor: on ? colors.onSurface : colors.border }]}>
                      <Feather name="slash" size={14} color={on ? "#FAF0E0" : colors.faint} />
                      <Text style={[s.chipText, { color: on ? "#FAF0E0" : colors.inkSoft }]}>{label}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </Section>
          </>
        ) : step === 3 ? (
          <>
            <StepHead n={3} title="What do you love to do?" lead="Pick as many as you like." />
            {LOVE_GROUPS.map((g) => (
              <Section key={g.label} label={g.label} right={g.hint}>
                <View style={s.grid}>
                  {g.tiles.map((t) => {
                    const on = t.ids.some((id) => loves.includes(id));
                    return (
                      <PhotoTile key={t.label} tile={t} height={104} on={on} small testID={`ob-love-${t.ids[0]}`}
                        onPress={() => { setLoves(on ? loves.filter((x) => !t.ids.includes(x)) : [...loves, ...t.ids.filter((x) => !loves.includes(x))]); touch("activity_interests"); }} />
                    );
                  })}
                </View>
              </Section>
            ))}
            <View style={{ gap: 10 }}>
              <Text style={s.subTitle}>Your usual spending style</Text>
              <View style={s.grid}>
                {BUDGETS.map((b) => {
                  const on = budget === b.tier;
                  return (
                    <Pressable key={b.tier} onPress={() => { setBudget(b.tier); touch("budget_tier"); }} testID={`ob-budget-${b.tier}`}
                      style={[s.budget, { borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.paperDeep : colors.surfaceSecondary }]}>
                      <Text style={s.budgetSign}>{b.sign}</Text>
                      <Text style={s.budgetLabel}>{b.label}</Text>
                    </Pressable>
                  );
                })}
              </View>
              <Text style={s.note}>You can change it for each plan.</Text>
            </View>
          </>
        ) : (
          <>
            <StepHead n={4} title="When are you usually free?"
              lead={calOn ? 'Your calendar does the heavy lifting. Add the habits it can\'t know, like "never Mondays".'
                : "No calendar needed. Tap when you're normally up for plans; SeatAll starts there and asks if unsure."} />
            {calOn && (
              <View style={s.calBanner}><Feather name="check-circle" size={16} color={colors.success} />
                <Text style={s.calBannerText}>Google Calendar connected. Tap below only to add habits.</Text></View>
            )}
            <View style={s.gridCard}>
              <View style={s.gridRow}>
                <View style={{ width: 64 }} />
                {GRID_DAYS.map((d, i) => <Text key={d} style={[s.dayHead, { color: i >= 5 ? colors.brandPrimary : colors.faint }]}>{d[0].toUpperCase()}</Text>)}
              </View>
              {GRID_PARTS.map(([part, label]) => (
                <View key={part} style={s.gridRow}>
                  <Text style={s.partLabel}>{label}</Text>
                  {GRID_DAYS.map((d) => {
                    const v = `${d}_${part}`, on = times.includes(v);
                    return (
                      <Pressable key={v} onPress={() => { setTimes(on ? times.filter((x) => x !== v) : [...times, v]); touch("preferred_times"); }}
                        accessibilityLabel={`${d} ${part}${on ? ", free" : ""}`} testID={`ob-time-${v}`}
                        style={[s.cell, { backgroundColor: on ? colors.brandPrimary : colors.soft }]}>
                        {on && <Feather name="check" size={14} color="#FFFFFF" />}
                      </Pressable>
                    );
                  })}
                </View>
              ))}
              <View style={{ flexDirection: "row", gap: 8, marginTop: 4, flexWrap: "wrap" }}>
                <Pressable style={s.quick} onPress={() => { setTimes([...new Set([...times, ...GRID_DAYS.slice(0, 5).map((d) => `${d}_evening`)])]); touch("preferred_times"); }} testID="ob-time-evenings">
                  <Text style={s.quickText}>Weekday evenings</Text></Pressable>
                <Pressable style={s.quick} onPress={() => { setTimes([...new Set([...times, ...["saturday", "sunday"].flatMap((d) => GRID_PARTS.map(([p]) => `${d}_${p}`))])]); touch("preferred_times"); }} testID="ob-time-weekends">
                  <Text style={s.quickText}>Weekends</Text></Pressable>
                <Pressable style={[s.quick, s.quickClear]} onPress={() => { setTimes([]); touch("preferred_times"); }} testID="ob-time-clear">
                  <Text style={[s.quickText, { color: colors.muted }]}>Clear</Text></Pressable>
              </View>
            </View>
            <Text style={s.summary}>
              {times.length ? `${times.length} slot${times.length > 1 ? "s" : ""} a week. You can change this any time in Profile.` : "Nothing picked: SeatAll will just ask you in chat."}
            </Text>
          </>
        )}
        {!!error && <Text style={s.err}>{error}</Text>}
      </ScrollView>

      <View style={s.footer}>
        <Pressable onPress={next} disabled={busy || !ready || needName} testID="onboarding-continue"
          style={[s.cta, (busy || !ready || needName) && { opacity: 0.45 }]}>
          <Text style={s.ctaText}>{busy ? "Saving…" : step < STEPS ? "Continue" : "Done — let's go"}</Text>
        </Pressable>
        {needName && ready && <Text style={[s.help, { textAlign: "center", marginTop: 6 }]}>Add your full name and a @username to continue.</Text>}
      </View>
    </View>
  );
}

function StepHead({ n, title, lead }: { n: number; title: string; lead: string }) {
  const s = useStyles();
  return (
    <View>
      <Text style={s.kicker}>Step {n} of 4</Text>
      <Text style={[s.title, { marginTop: 6 }]}>{title}</Text>
      <Text style={[s.lead, { marginTop: 6 }]}>{lead}</Text>
    </View>
  );
}

function Section({ label, right, children }: { label: string; right?: string; children: React.ReactNode }) {
  const s = useStyles();
  return (
    <View style={{ gap: 10 }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", gap: spacing.sm }}>
        <Text style={s.label}>{label}</Text>
        {!!right && <Text style={s.help} numberOfLines={1}>{right}</Text>}
      </View>
      {children}
    </View>
  );
}

// A photo tile: the picture, a dark fade at the bottom, the label, and a check; rust border when picked.
function PhotoTile({ tile, on, onPress, height, small, testID }: { tile: Tile; on: boolean; onPress: () => void; height: number; small?: boolean; testID?: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Pressable onPress={onPress} testID={testID} accessibilityRole="checkbox" accessibilityState={{ checked: on }} accessibilityLabel={tile.label}
      style={[s.tile, { height, backgroundColor: tile.bg, borderColor: on ? colors.brandPrimary : "transparent" }]}>
      <Image source={tile.source} style={StyleSheet.absoluteFill} contentFit="cover" transition={120} />
      <LinearGradient colors={["rgba(0,0,0,0)", "rgba(0,0,0,0.6)"]} locations={[small ? 0.35 : 0.4, 1]} style={StyleSheet.absoluteFill} />
      <View style={[s.check, { backgroundColor: on ? colors.brandPrimary : "rgba(255,255,255,0.45)" }]}>
        {on && <Feather name="check" size={13} color="#FFFFFF" />}
      </View>
      <Text style={[s.tileText, small && { fontSize: 13.5, lineHeight: 16 }]}>{tile.label}</Text>
    </Pressable>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  top: { paddingTop: spacing.lg, paddingHorizontal: spacing.xlg, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: 640, width: "100%", alignSelf: "center" },
  back: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  dash: { width: 26, height: 4, borderRadius: 2 },
  skip: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandPrimary },
  content: { paddingHorizontal: spacing.xlg, paddingTop: spacing.mdl, paddingBottom: spacing.xl, gap: spacing.xlg, maxWidth: 640, width: "100%", alignSelf: "center" },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.brandPrimary },
  title: { fontFamily: fonts.display, fontSize: 34, lineHeight: 36, color: colors.onSurface },
  subTitle: { fontFamily: fonts.display, fontSize: 24, lineHeight: 27, color: colors.onSurface },
  lead: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 21, color: colors.muted },
  label: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  help: { fontFamily: fonts.regular, fontSize: 12, color: colors.faint, flexShrink: 1 },
  note: { fontFamily: fonts.regular, fontSize: 12, color: colors.faint, fontStyle: "italic" },
  photo: { width: 112, height: 112, borderRadius: 56, backgroundColor: colors.cream, borderWidth: 2, borderStyle: "dashed", borderColor: "#E0B894", alignItems: "center", justifyContent: "center" },
  photoPlus: { position: "absolute", right: -2, bottom: 4, width: 36, height: 36, borderRadius: 18, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", borderWidth: 3, borderColor: colors.surface },
  input: { height: 50, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: spacing.mdl, fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface },
  inputInner: { flex: 1, fontFamily: fonts.regular, fontSize: 15, color: colors.onSurface, height: "100%" },
  calCard: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderRadius: 18, padding: spacing.mdl, gap: spacing.smd, marginTop: 4 },
  calIcon: { width: 42, height: 42, borderRadius: radius.md, alignItems: "center", justifyContent: "center" },
  optional: { fontFamily: fonts.regular, fontSize: 11, color: colors.faint, backgroundColor: colors.cream, paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.pill, overflow: "hidden" },
  calText: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.inkSoft, marginTop: 2 },
  calBtn: { height: 44, borderRadius: radius.md, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
  calBtnText: { fontFamily: fonts.semibold, fontSize: 14 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  chip: { height: 38, paddingHorizontal: spacing.lg, borderRadius: radius.pill, borderWidth: 1, alignItems: "center", justifyContent: "center" },
  chipText: { fontFamily: fonts.medium, fontSize: 13 },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: spacing.smd },
  tile: { width: "48%", flexGrow: 1, borderRadius: radius.mdl, borderWidth: 2.5, overflow: "hidden", justifyContent: "flex-end", padding: spacing.md },
  check: { position: "absolute", top: 10, right: 10, width: 22, height: 22, borderRadius: 11, alignItems: "center", justifyContent: "center" },
  tileText: { fontFamily: fonts.semibold, fontSize: 14, color: "#FFFFFF" },
  budget: { width: "48%", flexGrow: 1, height: 88, borderRadius: radius.mdl, borderWidth: 2, alignItems: "center", justifyContent: "center", gap: 4 },
  budgetSign: { fontFamily: fonts.bold, fontSize: 20, letterSpacing: 1, color: colors.brandPrimary },
  budgetLabel: { fontFamily: fonts.medium, fontSize: 14, color: colors.inkSoft },
  calBanner: { backgroundColor: colors.successSoft, borderRadius: radius.mdl, padding: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.smd },
  calBannerText: { flex: 1, fontFamily: fonts.semibold, fontSize: 13.5, color: colors.success },
  gridCard: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.lg, padding: spacing.mdl, gap: spacing.sm },
  gridRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  dayHead: { flex: 1, textAlign: "center", fontFamily: fonts.semibold, fontSize: 11 },
  partLabel: { width: 64, fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  cell: { flex: 1, height: 38, borderRadius: 9, alignItems: "center", justifyContent: "center" },
  quick: { height: 34, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, justifyContent: "center" },
  quickClear: { backgroundColor: "transparent", borderWidth: 1, borderColor: colors.border },
  quickText: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.clayInk },
  summary: { fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 19, color: colors.muted },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  footer: { paddingHorizontal: spacing.xlg, paddingTop: spacing.md, paddingBottom: spacing.xlg, borderTopWidth: 1, borderTopColor: colors.hairSoft, backgroundColor: colors.surface },
  cta: { height: 50, borderRadius: radius.mdl - 2, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", maxWidth: 600, width: "100%", alignSelf: "center" },
  ctaText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
}));
