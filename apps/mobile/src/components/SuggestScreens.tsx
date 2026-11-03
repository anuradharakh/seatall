import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { FreeTime, NearbyPlace, getFreeTimes, getNearby, getPlan, pickNearby, reschedulePlan, suggestChange } from "../services/chatApi";
import { tableLine } from "../planDisplay";
import { PlanView, User } from "../types";
import { Body, Button, Caption, Card, Display, FeatherName, Header, IconButton, Kicker, useToast } from "./ui";
import { VenuePhoto } from "./VenuePhoto";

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
// The plan's place, the same rule as every other screen (readiness plan A10): booked, else chosen, else the vote
// leader, else none yet (the first-ranked option is not the plan's place).
export const currentPlaceId = (plan: PlanView) =>
  (plan.bookings ?? []).find((b) => b.status === "held" || b.status === "confirmed")?.option_id
  ?? plan.selected_option_id ?? ((plan.votes?.voted ?? 0) > 0 ? plan.votes?.leading_option_ids?.[0] : undefined) ?? null;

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

// the month grid around the bookable days (the next two weeks, from /free-times): Sunday first, like the design
const DOW = ["S", "M", "T", "W", "T", "F", "S"];
function monthCells(month: string) {             // "2026-11" -> [null…, "2026-11-01", …]
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1).getDay(), days = new Date(y, m, 0).getDate();
  return [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`)];
}
const monthName = (month: string) => new Date(`${month}-15T12:00:00`).toLocaleDateString([], { month: "long", year: "numeric" });

const PRICE = (tier?: number | null) => (tier ? "$".repeat(tier) : null);

/** Suggest alternative (the v2 design handoff, screen 10): one screen with Different time / Different place.
 * Time: a month calendar (only the next two weeks can be picked; green dot = a time that fits everyone known), the
 * day's start times with how many are free (/free-times, B2). Place: the plan's other options only (decision Q3).
 * mode "move" is the organizer's "Change the time": the time half only, a confirm first (everyone is asked again). */
export function SuggestAlternativeScreen({ user, planId, mode, initialTab, onBack, onDone }: {
  user: User; planId: string; mode: "suggest" | "move"; initialTab: "time" | "place"; onBack: () => void; onDone: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const { plan, error, refresh } = usePlan(user.user_id, planId);
  const [tab, setTab] = useState<"time" | "place">(mode === "move" ? "time" : initialTab);
  const [data, setData] = useState<{ times: FreeTime[]; people: number; unknown: number } | null>(null);
  const [countsError, setCountsError] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [month, setMonth] = useState<string | null>(null);
  const [pick, setPick] = useState<FreeTime | null>(null);
  const [place, setPlace] = useState<string | null>(null);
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
    const out = new Map<string, FreeTime[]>();
    for (const t of data?.times ?? []) {
      const k = dayKey(t.start, tz);
      out.set(k, [...(out.get(k) ?? []), t]);
    }
    return out;
  }, [data, tz]);
  const dayKeys = [...days.keys()];
  const months = [...new Set(dayKeys.map((k) => k.slice(0, 7)))];
  const title = mode === "move" ? "Change the time" : "Suggest alternative";

  if (!plan) return <View style={s.root}><Header title={title} onBack={onBack} /><Loading error={error} onRetry={refresh} /></View>;

  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "the organizer";
  const current = plan.start_at ? new Date(plan.start_at).getTime() : null;
  const shownDay = day ?? dayKeys[0] ?? null;
  const shownMonth = month ?? months[0] ?? null;
  const times = shownDay ? days.get(shownDay) ?? [] : [];
  const fits = times.filter(allFit).length;
  const pickLabel = pick ? fmt(pick.start, tz, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : null;
  const here = currentPlaceId(plan);
  const others = (plan.options ?? []).filter((o) => o.id !== here);
  const votes = (id: string) => plan.votes?.options.find((o) => o.option_id === id)?.votes ?? 0;
  const chosen = others.find((o) => o.id === place);
  const ready = tab === "time" ? !!pick : !!chosen;

  const send = async () => {
    setBusy(true); setSendError(null);
    try {
      if (tab === "time" && pick) {
        if (mode === "move") { await reschedulePlan(user.user_id, plan.id, pick.start, plan.version); toast.show(`Moved to ${pickLabel}`); }
        else { await suggestChange(user.user_id, plan.id, { kind: "time", proposed_start_at: pick.start, note: note.trim() || undefined }); toast.show(`Sent to ${organizer}`); }
      } else if (chosen) {
        await suggestChange(user.user_id, plan.id, { kind: "venue", proposed_option_id: chosen.id, note: note.trim() || undefined });
        toast.show(`Sent to ${organizer}`);
      }
      onDone();
    } catch (e: any) { setSendError(e.message); refresh(); }
    setBusy(false);
  };

  return (
    <View style={s.root} testID={tab === "time" ? "time-picker-screen" : "place-picker-screen"}>
      <View style={s.vTop}>
        <IconButton icon="arrow-left" onPress={onBack} testID="suggest-back" />
        <Text style={s.vTitle}>{title}</Text>
      </View>
      <ScrollView style={{ backgroundColor: colors.surfaceDetail }} contentContainerStyle={[s.content, { paddingBottom: 150 }]} keyboardShouldPersistTaps="handled">
        {mode === "suggest" && (
          <View style={s.segment}>
            {(["time", "place"] as const).map((k) => (
              <Pressable key={k} onPress={() => { setTab(k); setSendError(null); }} testID={`suggest-tab-${k}`}
                style={[s.segBtn, tab === k && { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary }]}>
                <Text style={[s.segText, tab === k && { color: "#FFFFFF" }]}>{k === "time" ? "Different time" : "Different place"}</Text>
              </Pressable>
            ))}
          </View>
        )}
        {isBooked(plan) && mode === "suggest" && (
          <View style={s.info}><Feather name="info" size={16} color={colors.brandPrimary} />
            <Caption style={{ flex: 1, fontSize: 13 }}>This plan is booked. {organizer} would have to cancel the table before a new time or place can be accepted.</Caption></View>
        )}

        {tab === "time" ? (countsError ? (
          <Card style={{ gap: spacing.sm, alignItems: "flex-start" }}>
            <Body muted>{countsError}</Body>
            <Button title="Try again" variant="secondary" small onPress={loadCounts} />
          </Card>
        ) : !data ? <Loading error={null} onRetry={loadCounts} /> : (
          <>
            <View style={s.calCard}>
              <View style={s.calHead}>
                <Text style={s.month}>{shownMonth ? monthName(shownMonth) : ""}</Text>
                <View style={{ flexDirection: "row", gap: 4 }}>
                  {(["prev", "next"] as const).map((dir) => {
                    const i = months.indexOf(shownMonth ?? ""), to = months[dir === "prev" ? i - 1 : i + 1];
                    return (
                      <Pressable key={dir} disabled={!to} onPress={() => to && setMonth(to)} style={[s.monthBtn, !to && { opacity: 0.3 }]}
                        accessibilityLabel={dir === "prev" ? "Previous month" : "Next month"}>
                        <Feather name={dir === "prev" ? "chevron-left" : "chevron-right"} size={20} color={colors.onSurface} />
                      </Pressable>
                    );
                  })}
                </View>
              </View>
              <View style={s.calGrid}>
                {DOW.map((d, i) => <Text key={`h${i}`} style={s.calDow}>{d}</Text>)}
                {shownMonth && monthCells(shownMonth).map((k, i) => {
                  if (!k) return <View key={`e${i}`} style={s.calCell} />;
                  const open = days.has(k), on = k === shownDay;
                  const ts = days.get(k) ?? [];
                  const dot = ts.some(allFit) ? colors.success : ts.some((t) => t.of + t.of_usual > 0) ? colors.warning : "transparent";
                  return (
                    <Pressable key={k} disabled={!open} onPress={() => { setDay(k); setPick(null); setConfirming(false); }} testID={`cal-day-${k}`}
                      style={s.calCell} accessibilityState={{ selected: on, disabled: !open }}>
                      <View style={[s.calDay, on && { backgroundColor: colors.brandPrimary }]}>
                        <Text style={[s.calNum, !open && { color: colors.faint }, on && { color: "#FFFFFF" }]}>{Number(k.slice(8))}</Text>
                      </View>
                      <View style={[s.calDot, { backgroundColor: open ? dot : "transparent" }]} />
                    </Pressable>
                  );
                })}
              </View>
              <Caption>Only the next two weeks can be picked.</Caption>
            </View>
            {!!shownDay && times.length > 0 && (
              <>
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" }}>
                  <Text style={s.dayLabel}>{fmt(times[0].start, tz, { weekday: "long", month: "short", day: "numeric" })}</Text>
                  <Text style={s.dayAvail}>{fits ? `${fits} ${fits === 1 ? "time fits" : "times fit"} everyone` : "No time fits everyone"}</Text>
                </View>
                <View style={s.tiles}>
                  {times.map((t) => {
                    const on = pick?.start === t.start;
                    const isNow = current === new Date(t.start).getTime();
                    return (
                      <Pressable key={t.start} testID={`slot-${t.start}`} disabled={isNow} onPress={() => { setPick(t); setConfirming(false); }}
                        style={[s.tile, on && { borderColor: colors.brandPrimary, backgroundColor: colors.surfaceTertiary }, isNow && { opacity: 0.5 }]}>
                        <Text style={[s.tileTime, on && { color: colors.brandPrimary }]}>{fmt(t.start, tz, { hour: "numeric", minute: "2-digit" })}</Text>
                        <Text style={[s.tileSub, { color: isNow ? colors.muted : allFit(t) ? colors.success : colors.warning }]}>{isNow ? "Current time" : countText(t)}</Text>
                      </Pressable>
                    );
                  })}
                </View>
              </>
            )}
            <View style={s.peach}>
              <Feather name="info" size={16} color={colors.brandPrimary} />
              <Text style={s.peachText}>
                {mode === "move" ? "Moving the plan asks everyone again whether they can come."
                  : `Suggesting a time asks ${organizer} to decide and shows up in the chat. You keep your seat either way.`}
                {"\n"}<Text style={s.peachSmall}>"Free" is from calendars and times people entered; "usual" only means it fits someone's usual times.
                  {data.unknown > 0 ? ` ${data.unknown} of ${data.people} haven't shared any times.` : ""}</Text>
              </Text>
            </View>
          </>
        )) : (
          <>
            <Text style={s.kicker}>Already in this plan</Text>
            {others.length === 0 && <Body muted>There are no other places in this plan yet.</Body>}
            {others.map((o) => {
              const on = o.id === place, n = votes(o.id);
              return (
                <Pressable key={o.id} onPress={() => setPlace(o.id)} testID={`place-${o.id}`}
                  style={[s.placeCard, on && { borderColor: colors.brandPrimary }]}>
                  <View style={s.placePhoto}><VenuePhoto placeId={o.place_id} width={200} /></View>
                  <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                    <Text style={s.placeName} numberOfLines={1}>{o.name}</Text>
                    <Text style={s.placeMeta} numberOfLines={1}>{[PRICE(o.price_tier), o.area?.split(",")[0]].filter(Boolean).join(" · ") || " "}</Text>
                    <Text style={s.placeVotes}>{n === 1 ? "1 vote" : `${n} votes`}{o.venue_cancelled_at ? " · the restaurant cancelled a table here" : ""}</Text>
                  </View>
                  <View style={[s.radio, on && { borderColor: colors.brandPrimary, backgroundColor: colors.brandPrimary }]}>
                    {on && <Feather name="check" size={13} color="#FFFFFF" />}
                  </View>
                </Pressable>
              );
            })}
            <NearbyPlaces user={user} planId={plan.id} isOrganizer={plan.organizer_id === user.user_id} organizer={organizer}
              onAdded={(suggested) => { if (suggested) onDone(); else refresh(); }} />
          </>
        )}
        {mode === "suggest" && <NoteInput value={note} onChange={setNote} placeholder={`A note for ${organizer} (optional)`} />}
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
          <Pressable disabled={!ready || busy} onPress={() => (mode === "move" ? setConfirming(true) : send())} testID="suggest-submit"
            style={[s.cta, (!ready || busy) && { opacity: 0.45 }]}>
            <Text style={s.ctaText}>
              {busy ? "Sending…" : mode === "move" ? (pick ? `Move to ${pickLabel}` : "Pick a time")
                : !ready ? (tab === "time" ? "Pick a time" : "Pick a place") : `Suggest to ${organizer}`}
            </Text>
          </Pressable>
        )}
      </View>
    </View>
  );
}

/** The time route: Suggest alternative on its time tab (or the organizer's Change the time). */
// Nearby places with a table (readiness plan C14): the agent's own search and table check, run when asked (each
// search costs a Places call); nothing is saved until a place is picked. The organizer's pick joins the plan's
// places; a guest's also goes to the organizer as a suggestion.
function NearbyPlaces({ user, planId, isOrganizer, organizer, onAdded }: {
  user: User; planId: string; isOrganizer: boolean; organizer: string; onAdded: (suggested: boolean) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const [state, setState] = useState<"idle" | "loading" | "done">("idle");
  const [found, setFound] = useState<{ venues: NearbyPlace[]; message?: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const look = () => {
    setState("loading"); setErr(null);
    getNearby(user.user_id, planId).then((r) => { setFound(r); setState("done"); })
      .catch((e) => { setErr(e.message); setState("idle"); });
  };
  const add = async (v: NearbyPlace) => {
    setAdding(v.place_id); setErr(null);
    try {
      const r = await pickNearby(user.user_id, planId, v.place_id);
      toast.show(r.suggested ? `${v.name} sent to ${organizer}` : `${v.name} added to the plan`);
      setFound((f) => f && { ...f, venues: f.venues.filter((x) => x.place_id !== v.place_id) });
      onAdded(r.suggested);
    } catch (e: any) { setErr(e.message); }
    setAdding(null);
  };
  return (
    <View style={{ gap: spacing.sm, marginTop: spacing.sm }} testID="nearby">
      <Text style={s.kicker}>Nearby places with a table</Text>
      {state === "idle" && (
        <Button title="Find places nearby" variant="secondary" onPress={look} testID="nearby-find" />
      )}
      {state === "loading" && <View style={s.row}><ActivityIndicator color={colors.brandPrimary} /><Caption>Checking tables…</Caption></View>}
      {!!err && <Caption style={{ color: "#B23B3B" }}>{err}</Caption>}
      {state === "done" && found && (found.venues.length === 0 ? (
        <Body muted>{found.message || "No other place nearby has a table then. Try another time, or ask @SeatAll in the chat."}</Body>
      ) : found.venues.map((v) => {
        const line = tableLine(v.table_check);
        return (
          <View key={v.place_id} style={s.placeCard} testID={`nearby-${v.place_id}`}>
            <View style={s.placePhoto}><VenuePhoto placeId={v.place_id} width={200} /></View>
            <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
              <Text style={s.placeName} numberOfLines={1}>{v.name}</Text>
              <Text style={s.placeMeta} numberOfLines={1}>{[v.rating ? `${v.rating.toFixed(1)}★` : null, v.address?.split(",")[0]].filter(Boolean).join(" · ") || " "}</Text>
              {!!line && <Text style={[s.placeVotes, { color: line[1] }]} numberOfLines={1}>{line[0]}</Text>}
            </View>
            <Button title={isOrganizer ? "Add" : "Suggest"} variant="secondary" disabled={!!adding}
              onPress={() => add(v)} testID={`nearby-add-${v.place_id}`} />
          </View>
        );
      }))}
    </View>
  );
}

export function TimePickerScreen(p: { user: User; planId: string; mode: "suggest" | "move"; onBack: () => void; onDone: () => void }) {
  return <SuggestAlternativeScreen {...p} initialTab="time" />;
}
/** The place route: Suggest alternative on its place tab. */
export function PlacePickerScreen(p: { user: User; planId: string; onBack: () => void; onDone: () => void }) {
  return <SuggestAlternativeScreen {...p} mode="suggest" initialTab="place" />;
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
  vTop: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingHorizontal: spacing.lg, paddingVertical: spacing.smd, backgroundColor: colors.paperDeep, borderBottomWidth: 1, borderBottomColor: colors.hairSoft },
  vTitle: { fontFamily: fonts.display, fontSize: 22, color: colors.brandPrimary },
  segment: { flexDirection: "row", gap: spacing.sm },
  segBtn: { flex: 1, height: 42, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  segText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  calCard: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.xl, padding: spacing.xlg, gap: spacing.md, ...{ shadowColor: "#000", shadowOpacity: 0.05, shadowRadius: 24, shadowOffset: { width: 0, height: 4 } } },
  calHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  month: { fontFamily: fonts.display, fontSize: 28, color: colors.inkDeep },
  monthBtn: { width: 36, height: 36, alignItems: "center", justifyContent: "center" },
  calGrid: { flexDirection: "row", flexWrap: "wrap", rowGap: 4 },
  calDow: { width: `${100 / 7}%`, textAlign: "center", fontFamily: fonts.regular, fontSize: 12, color: colors.faint, paddingVertical: 4 },
  calCell: { width: `${100 / 7}%`, alignItems: "center", height: 48, justifyContent: "center" },
  calDay: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  calNum: { fontFamily: fonts.regular, fontSize: 16, color: colors.inkDeep },
  calDot: { width: 5, height: 5, borderRadius: 3, marginTop: -4 },
  dayLabel: { fontFamily: fonts.regular, fontSize: 17, color: colors.bodyWarm },
  dayAvail: { fontFamily: fonts.regular, fontSize: 14, color: colors.brandPrimary },
  tiles: { flexDirection: "row", flexWrap: "wrap", gap: spacing.smd },
  tile: { width: "31%", flexGrow: 1, height: 72, borderRadius: radius.mdl, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center", gap: 2, paddingHorizontal: 4 },
  tileTime: { fontFamily: fonts.regular, fontSize: 17, color: colors.inkDeep },
  tileSub: { fontFamily: fonts.regular, fontSize: 11.5, textAlign: "center" },
  peach: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start", padding: spacing.mdl, borderRadius: radius.mdl, backgroundColor: colors.surfaceTertiary },
  peachText: { flex: 1, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  peachSmall: { fontSize: 12, color: colors.muted },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  placeCard: { flexDirection: "row", gap: spacing.md, alignItems: "center", padding: spacing.smd, borderRadius: 18, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  placePhoto: { width: 68, height: 68, borderRadius: radius.mdl - 2, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  placeName: { fontFamily: fonts.display, fontSize: 19, color: colors.inkDeep },
  placeMeta: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.mutedCool },
  placeVotes: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  radio: { width: 24, height: 24, borderRadius: 12, borderWidth: 2, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  cta: { height: 54, borderRadius: radius.mdl, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", maxWidth: 600, width: "100%", alignSelf: "center" },
  ctaText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  footer: { position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, paddingTop: spacing.md, gap: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.hairSoft },
}));
