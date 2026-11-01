import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { FreeTime, getFreeTimes, getPlan, reschedulePlan, suggestChange } from "../services/chatApi";
import { PlanView, User } from "../types";
import { Body, Button, Caption, Card, Display, FeatherName, Header, Kicker, useToast } from "./ui";

// "Suggest a change" (the prototype's change / time / place screens) on our own endpoints:
// a suggestion goes to the organizer, who accepts or declines it on the plan screen (plan_suggestions).
// The organizer's own time picker (mode "move") moves the plan straight away, after a confirm.
// Places come from the plan's current options only (decision Q3); the counts from /free-times (B2).

const MAX_NOTE = 500;   // plan_suggestions.MAX_NOTE

function usePlan(userId: string, planId: string) {
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(() => {
    getPlan(userId, planId).then((p) => { setPlan(p); setError(null); }).catch((e) => setError(e.message));
  }, [userId, planId]);
  useEffect(() => { refresh(); }, [refresh]);
  return { plan, error, refresh };
}

// The place the plan is about now: the booked one, else the chosen one, else the top option.
export const currentPlaceId = (plan: PlanView) =>
  (plan.bookings ?? []).find((b) => b.status === "held" || b.status === "confirmed")?.option_id
  ?? plan.selected_option_id ?? plan.options?.[0]?.id ?? null;

const isBooked = (plan: PlanView) => plan.status === "booked";

const fmt = (iso: string, tz: string | undefined, o: Intl.DateTimeFormatOptions) => new Date(iso).toLocaleString([], { ...o, timeZone: tz });
const dayKey = (iso: string, tz?: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: tz });

function Loading({ error, onRetry }: { error: string | null; onRetry: () => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ padding: spacing.xl, alignItems: "center", gap: spacing.sm }}>
      {error ? <><Body muted style={{ textAlign: "center" }}>{error}</Body><Button title="Try again" variant="secondary" small onPress={onRetry} /></>
        : <ActivityIndicator color={colors.brandPrimary} />}
    </View>
  );
}

function NoteInput({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <TextInput style={s.input} placeholder={placeholder} placeholderTextColor={colors.faint} value={value}
      onChangeText={onChange} maxLength={MAX_NOTE} multiline />
  );
}

/** What would you like to change: a time, a place (one of the plan's other options), or something else (a note). */
export function SuggestChangeScreen({ user, planId, onBack, onPick }: {
  user: User; planId: string; onBack: () => void; onPick: (step: "time" | "place") => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const { plan, error, refresh } = usePlan(user.user_id, planId);
  const [other, setOther] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  if (!plan) return <View style={s.root}><Header title="Suggest a change" onBack={onBack} /><Loading error={error} onRetry={refresh} /></View>;

  const here = currentPlaceId(plan);
  const others = (plan.options ?? []).filter((o) => o.id !== here);
  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "The organizer";
  const send = async () => {
    setBusy(true); setSendError(null);
    try { await suggestChange(user.user_id, plan.id, { kind: "other", note: note.trim() }); toast.show(`Sent to ${organizer}`); onBack(); }
    catch (e: any) { setSendError(e.message); }
    setBusy(false);
  };

  const big = (icon: FeatherName, title: string, body: string, onPress?: () => void, testID?: string) => (
    <Pressable testID={testID} onPress={onPress} disabled={!onPress} style={[s.big, !onPress && { opacity: 0.55 }]}>
      <View style={s.bigIcon}><Feather name={icon} size={22} color={colors.brandPrimary} /></View>
      <Text style={s.bigTitle}>{title}</Text>
      <Body muted style={{ fontSize: 14 }}>{body}</Body>
    </Pressable>
  );

  return (
    <View style={s.root} testID="suggest-change-screen">
      <Header title="Suggest a change" subtitle={plan.title ?? undefined} onBack={onBack} />
      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
        <Display style={{ fontSize: 34 }}>Suggest a change</Display>
        <Body muted>What would you like to adjust? {organizer} decides, and everyone is told.</Body>
        {isBooked(plan) && (
          <View style={s.info}>
            <Feather name="info" size={16} color={colors.brandPrimary} />
            <Caption style={{ flex: 1, fontSize: 13 }}>
              This plan is booked. {organizer} would have to cancel the table before a new time or place can be accepted.
            </Caption>
          </View>
        )}
        {big("clock", "Suggest a different time", "Keep the place, find a time that suits more people.", () => onPick("time"), "change-time-card")}
        {big("map-pin", "Suggest a different place",
          others.length ? `The time works, but ${others.length === 1 ? others[0].name : `one of the ${others.length} other options`} might be better.`
            : "There are no other places in this plan yet. Ask @SeatAll in the chat to find more.",
          others.length ? () => onPick("place") : undefined, "change-place-card")}
        {big("edit-3", "Something else", "Anything that isn't a time or a place: say it in a note.", () => setOther(true), "change-other-card")}
        {other && (
          <Card style={{ gap: spacing.sm }}>
            <NoteInput value={note} onChange={setNote} placeholder="What would you like to change?" />
            {!!sendError && <Text style={s.err}>{sendError}</Text>}
            <View style={s.row}>
              <Button title={`Send to ${organizer}`} small icon="send" disabled={!note.trim()} loading={busy} onPress={send} testID="other-submit" />
              <Button title="Never mind" variant="outline" small onPress={() => { setOther(false); setNote(""); }} />
            </View>
          </Card>
        )}
      </ScrollView>
    </View>
  );
}

const countText = (t: FreeTime) => {
  const parts = [];
  if (t.of) parts.push(`${t.free}/${t.of} free`);
  if (t.of_usual) parts.push(`${t.fits_usual_times}/${t.of_usual} usual`);
  return parts.join(" · ") || "No times shared";
};
const allFit = (t: FreeTime) => (t.of + t.of_usual) > 0 && t.free === t.of && t.fits_usual_times === t.of_usual;

/** Pick a day (the next two weeks) and a start time, with how many people are free at each.
 * mode "suggest": a time suggestion (with an optional reason) for the organizer. mode "move": the organizer moves the
 * plan; a confirm first, because everyone is asked again. */
export function TimePickerScreen({ user, planId, mode, onBack, onDone }: {
  user: User; planId: string; mode: "suggest" | "move"; onBack: () => void; onDone: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const { plan, error, refresh } = usePlan(user.user_id, planId);
  const [data, setData] = useState<{ times: FreeTime[]; people: number; unknown: number } | null>(null);
  const [countsError, setCountsError] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [pick, setPick] = useState<FreeTime | null>(null);
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const loadCounts = useCallback(() => {
    setCountsError(null);
    getFreeTimes(user.user_id, planId).then(setData).catch((e) => setCountsError(e.message));
  }, [user.user_id, planId]);
  useEffect(() => { loadCounts(); }, [loadCounts]);

  const tz = plan?.timezone;
  const days = useMemo(() => {
    const out: { key: string; times: FreeTime[] }[] = [];
    for (const t of data?.times ?? []) {
      const k = dayKey(t.start, tz);
      if (out[out.length - 1]?.key !== k) out.push({ key: k, times: [] });
      out[out.length - 1].times.push(t);
    }
    return out;
  }, [data, tz]);
  const title = mode === "move" ? "Change the time" : "Suggest a time";

  if (!plan || (!data && !countsError)) {
    return <View style={s.root}><Header title={title} onBack={onBack} /><Loading error={error} onRetry={refresh} /></View>;
  }
  const current = plan.start_at ? new Date(plan.start_at).getTime() : null;
  const shown = days.find((d) => d.key === day) ?? days[0];
  const pickLabel = pick ? fmt(pick.start, tz, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : null;
  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "the organizer";

  const send = async () => {
    if (!pick) return;
    setBusy(true); setSendError(null);
    try {
      if (mode === "move") { await reschedulePlan(user.user_id, plan.id, pick.start, plan.version); toast.show(`Moved to ${pickLabel}`); }
      else { await suggestChange(user.user_id, plan.id, { kind: "time", proposed_start_at: pick.start, note: note.trim() || undefined }); toast.show(`Sent to ${organizer}`); }
      onDone();
    } catch (e: any) { setSendError(e.message); refresh(); }
    setBusy(false);
  };

  return (
    <View style={s.root} testID="time-picker-screen">
      <Header title={title} subtitle={plan.title ?? undefined} onBack={onBack} />
      <ScrollView contentContainerStyle={[s.content, { paddingBottom: 140 }]} keyboardShouldPersistTaps="handled">
        {countsError ? (
          <Card style={{ gap: spacing.sm, alignItems: "flex-start" }}>
            <Body muted>{countsError}</Body>
            <Button title="Try again" variant="secondary" small onPress={loadCounts} />
          </Card>
        ) : (
          <>
            <View style={s.cal}>
              <Kicker style={{ marginBottom: spacing.sm }}>Next two weeks</Kicker>
              <View style={s.grid}>
                {days.map((d) => {
                  const on = d.key === shown?.key;
                  const first = d.times[0].start;
                  const dot = d.times.some(allFit) ? colors.success : d.times.some((t) => t.of + t.of_usual > 0) ? colors.warning : null;
                  return (
                    <Pressable key={d.key} testID={`cal-day-${d.key}`} style={s.cell} onPress={() => { setDay(d.key); setPick(null); setConfirming(false); }}>
                      <Text style={s.dow}>{fmt(first, tz, { weekday: "narrow" })}</Text>
                      <View style={[s.dayCircle, on && { backgroundColor: colors.brandPrimary }]}>
                        <Text style={[s.dayText, on && { color: colors.onBrandPrimary }]}>{fmt(first, tz, { day: "numeric" })}</Text>
                      </View>
                      <View style={[s.availDot, { backgroundColor: dot ?? "transparent" }]} />
                    </Pressable>
                  );
                })}
              </View>
            </View>
            {!!shown && (
              <>
                <Text style={s.dayTitle}>{fmt(shown.times[0].start, tz, { weekday: "long", month: "short", day: "numeric" })}</Text>
                <View style={s.slots}>
                  {shown.times.map((t) => {
                    const on = pick?.start === t.start;
                    const isNow = current === new Date(t.start).getTime();
                    return (
                      <Pressable key={t.start} testID={`slot-${t.start}`} disabled={isNow}
                        onPress={() => { setPick(t); setConfirming(false); }}
                        style={[s.slot, on && { borderColor: colors.brandPrimary, backgroundColor: colors.surfaceTertiary }, isNow && { opacity: 0.5 }]}>
                        <Text style={s.slotTime}>{fmt(t.start, tz, { hour: "numeric", minute: "2-digit" })}</Text>
                        <Caption style={{ color: isNow ? colors.muted : allFit(t) ? colors.success : colors.warning }}>
                          {isNow ? "Current time" : countText(t)}
                        </Caption>
                      </Pressable>
                    );
                  })}
                </View>
              </>
            )}
            <View style={s.info}>
              <Feather name="info" size={16} color={colors.brandPrimary} />
              <Caption style={{ flex: 1, fontSize: 13 }}>
                "Free" comes from calendars and times people entered. "Usual" only means it fits someone's usual times.
                {data && data.unknown > 0 ? ` ${data.unknown} of ${data.people} haven't shared any times.` : ""}
                {mode === "move" ? " Moving the plan asks everyone again." : ` ${organizer} decides; if it's accepted, everyone is asked again.`}
              </Caption>
            </View>
            {mode === "suggest" && <NoteInput value={note} onChange={setNote} placeholder="Add a reason (optional)" />}
          </>
        )}
      </ScrollView>
      <View style={s.footer}>
        {!!sendError && <Text style={s.err}>{sendError}</Text>}
        {confirming && pick ? (
          <>
            <Body style={{ fontSize: 14 }}>Move the plan to {pickLabel}? Everyone is asked again whether they can come.</Body>
            <View style={s.row}>
              <Button title="Yes, move it" small loading={busy} onPress={send} testID="time-confirm" />
              <Button title="Keep the time" variant="outline" small onPress={() => setConfirming(false)} />
            </View>
          </>
        ) : (
          <Button testID="time-submit" disabled={!pick} loading={busy}
            title={!pick ? "Pick a time" : mode === "move" ? `Move to ${pickLabel}` : `Suggest ${pickLabel}`}
            onPress={() => (mode === "move" ? setConfirming(true) : send())} />
        )}
      </View>
    </View>
  );
}

const PRICE = (tier?: number | null) => (tier ? "$".repeat(tier) : null);

/** Suggest one of the plan's other options instead of the current place (decision Q3: current options only). */
export function PlacePickerScreen({ user, planId, onBack, onDone }: { user: User; planId: string; onBack: () => void; onDone: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const { plan, error, refresh } = usePlan(user.user_id, planId);
  const [pick, setPick] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  if (!plan) return <View style={s.root}><Header title="Suggest a place" onBack={onBack} /><Loading error={error} onRetry={refresh} /></View>;
  const here = currentPlaceId(plan);
  const hereName = plan.options?.find((o) => o.id === here)?.name;
  const others = (plan.options ?? []).filter((o) => o.id !== here);
  const votes = (id: string) => plan.votes?.options.find((o) => o.option_id === id)?.votes ?? 0;
  const chosen = others.find((o) => o.id === pick);
  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "the organizer";

  const send = async () => {
    if (!chosen) return;
    setBusy(true); setSendError(null);
    try {
      await suggestChange(user.user_id, plan.id, { kind: "venue", proposed_option_id: chosen.id, note: note.trim() || undefined });
      toast.show(`Sent to ${organizer}`); onDone();
    } catch (e: any) { setSendError(e.message); }
    setBusy(false);
  };

  return (
    <View style={s.root} testID="place-picker-screen">
      <Header title="Suggest a place" subtitle={hereName ? `Instead of ${hereName}` : undefined} onBack={onBack} />
      <ScrollView contentContainerStyle={[s.content, { paddingBottom: 140 }]} keyboardShouldPersistTaps="handled">
        <View style={s.row}><Feather name="star" size={13} color={colors.brandPrimary} /><Kicker style={{ color: colors.brandPrimary }}>The plan's other options</Kicker></View>
        {others.length === 0 && <Body muted>There are no other places in this plan yet. Ask @SeatAll in the chat to find more.</Body>}
        {others.map((o) => {
          const on = o.id === pick;
          const n = votes(o.id);
          return (
            <Pressable key={o.id} testID={`place-${o.id}`} onPress={() => setPick(o.id)}
              style={[s.place, on && { borderColor: colors.brandPrimary, backgroundColor: colors.surfaceTertiary }]}>
              <View style={s.placeIcon}><Feather name="map-pin" size={20} color={colors.brandPrimary} /></View>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={s.placeName} numberOfLines={1}>{o.name}</Text>
                <Caption>{[PRICE(o.price_tier), o.area].filter(Boolean).join(" · ") || " "}</Caption>
                <Caption style={{ color: colors.muted }}>{n === 1 ? "1 vote" : `${n} votes`}</Caption>
                {!!o.venue_cancelled_at && <Caption style={{ color: colors.warning }}>The restaurant cancelled a table here</Caption>}
              </View>
              <Feather name={on ? "check-circle" : "circle"} size={20} color={on ? colors.brandPrimary : colors.faint} />
            </Pressable>
          );
        })}
        {!!chosen && <NoteInput value={note} onChange={setNote} placeholder="Add a reason (optional)" />}
      </ScrollView>
      <View style={s.footer}>
        {!!sendError && <Text style={s.err}>{sendError}</Text>}
        <Button testID="place-submit" disabled={!chosen} loading={busy} title={chosen ? `Suggest ${chosen.name}` : "Pick a place"} onPress={send} />
      </View>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  root: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, gap: spacing.md, maxWidth: 640, width: "100%", alignSelf: "center" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  big: { padding: spacing.lg, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, gap: spacing.sm },
  bigIcon: { width: 48, height: 48, borderRadius: 24, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  bigTitle: { fontFamily: fonts.display, fontSize: 22, color: colors.onSurface },
  info: { flexDirection: "row", gap: spacing.sm, alignItems: "center", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary },
  input: {
    minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary,
    paddingHorizontal: spacing.lg, paddingVertical: 12, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface,
  },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  cal: { padding: spacing.lg, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  grid: { flexDirection: "row", flexWrap: "wrap" },
  cell: { width: `${100 / 7}%`, alignItems: "center", paddingVertical: 4 },
  dow: { fontFamily: fonts.bold, fontSize: 11, color: colors.muted, marginBottom: 2 },
  dayCircle: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" },
  dayText: { fontFamily: fonts.medium, fontSize: 14, color: colors.onSurface },
  availDot: { width: 5, height: 5, borderRadius: 3, marginTop: 2 },
  dayTitle: { fontFamily: fonts.semibold, fontSize: 16, color: colors.onSurface },
  slots: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  slot: { width: "31%", flexGrow: 1, paddingVertical: spacing.md, paddingHorizontal: spacing.xs, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary, alignItems: "center", gap: 2 },
  slotTime: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  place: { flexDirection: "row", gap: spacing.md, alignItems: "center", padding: spacing.md, borderRadius: radius.lg, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  placeIcon: { width: 52, height: 52, borderRadius: radius.md, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" },
  placeName: { fontFamily: fonts.display, fontSize: 20, color: colors.onSurface },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.md, gap: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));
