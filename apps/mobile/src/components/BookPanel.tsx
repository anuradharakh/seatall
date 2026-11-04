import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useState } from "react";
import { View, Text, TextInput, Linking, ActivityIndicator, Pressable } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { BookOverrides, BookResult, bookPlan, calendarFileUrl, cancelBooking, cancelPlan } from "../services/chatApi";
import { Body, Button, Chip, Sheet, Title } from "./ui";
import { VenuePhoto } from "./VenuePhoto";

const LABEL: Record<string, string> = { phone: "Mobile number", party_size: "Party size", date: "Date (YYYY-MM-DD)", time_of_day: "Time (e.g. 6:30pm)" };

// "Table for 3 · Sat, Nov 8 · 7:00 PM" from the preview's own details (date YYYY-MM-DD, time HH:MM, in the venue's zone)
const headLine = (p: { party_size?: number; date?: string; time?: string }) => {
  const day = p.date ? new Date(`${p.date}T12:00:00`).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) : null;
  const clock = p.time ? (() => { const [h, m] = p.time.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; })() : null;
  return [p.party_size ? `Table for ${p.party_size}` : null, day, clock].filter(Boolean).join(" · ");
};

// The server's summary ends with "Heads up: …" when someone hasn't answered; shown apart so it isn't missed.
const splitHeadsUp = (summary?: string) => {
  const [main, ...rest] = (summary ?? "").split(" Heads up: ");
  return { main, headsUp: rest.join(" Heads up: ") || null };
};

/** The booking sheet (the v2 design handoff, screen 9): what will be booked, then the organizer's explicit
 * "Accept policy & book table". Same flow as before: a preview (POST /book without confirm) says exactly what would
 * be booked, or what's missing, or other times; only the click books. No holds, timers or card: the demo provider
 * takes no payment, so the sheet says "No charge today". SMS verification is coming soon. */
export function BookPanel({ userId, planId, optionId, venueName, onClose, onDone, placeId, organizerName }: {
  userId: string; planId: string; optionId: string; venueName: string; onClose: () => void; onDone: () => void;
  placeId?: string | null;      // the venue's Google place id, for its photo
  organizerName?: string;       // "Reservation under …"
}) {
  const s = useStyles();
  const { colors } = useTheme();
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
    if (typed.phone) next.phone = typed.phone.startsWith("+") ? typed.phone : `+1 ${typed.phone}`;
    if (typed.party_size) next.party_size = Number(typed.party_size);
    if (typed.date) next.date = typed.date;
    if (typed.time_of_day) next.time = typed.time_of_day;
    setOverrides(next);
    run(false, next);
  };
  const pickTime = (time: string) => { const next = { ...overrides, time }; setOverrides(next); run(false, next); };

  const reason = result?.reason;
  const missing = result?.missing ?? [];
  const ready = reason === "needs_confirmation";
  const failed = !!error || reason === "timeout";
  const walkIn = reason === "not_a_restaurant";
  const { main, headsUp } = splitHeadsUp(result?.confirmation?.summary);
  const params: any = (result?.confirmation as any)?.params ?? {};
  const policy = result?.cancellation_policy;
  const fee = policy ? `$${(policy.fee_cents / 100).toFixed(0)}` : null;

  return (
    <Sheet visible onClose={onClose} testID="book-sheet">
      <View style={{ gap: spacing.md }}>
        <View style={s.head}>
          <View style={s.thumb}><VenuePhoto placeId={placeId} width={160} /></View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.venue} numberOfLines={2}>{venueName}</Text>
            {ready && <Text style={s.headSub} numberOfLines={1}>{headLine(params)}</Text>}
          </View>
        </View>

        {busy && (
          <View style={s.checking} testID="book-checking">
            <View style={{ flexDirection: "row", gap: 3 }}>{[0, 1, 2].map((i) => <View key={i} style={s.dot} />)}</View>
            <Text style={s.checkingText}>Checking the table with the venue…</Text>
          </View>
        )}

        {!busy && result?.booked && (
          <View style={{ gap: spacing.md }} testID="book-done">
            <View style={{ alignItems: "center", gap: spacing.md, paddingVertical: spacing.sm }}>
              <View style={s.doneIcon}><Feather name="check" size={40} color={colors.success} /></View>
              <Text style={s.doneTitle}>Table booked</Text>
              <Text style={s.doneSub}>The group has been told.</Text>
            </View>
            <View style={s.codeCard}>
              <View style={s.rowBetween}><Text style={s.rowLabel}>Confirmation</Text><Text style={s.code}>{result.confirmation_code ?? "—"}</Text></View>
              {!!result.message && <Text style={s.rowValue}>{result.message}</Text>}
            </View>
            <Pressable onPress={onClose} style={s.primary} testID="book-close"><Text style={s.primaryText}>Done</Text></Pressable>
          </View>
        )}

        {!busy && !result?.booked && ready && (
          <View style={{ gap: spacing.md }} testID="book-ready">
            <View style={{ gap: spacing.smd }}>
              <Text style={s.label}>Cancellation policy</Text>
              <View style={s.timeline}>
                <View style={s.rail} />
                <View style={s.step}>
                  <View style={[s.stepDot, { backgroundColor: colors.success }]} />
                  <Text style={s.stepTitle}>{policy ? "Free cancellation window" : "Free to cancel"}</Text>
                  <Text style={s.stepSub}>{policy ? `Until ${policy.free_cancellation_hours} hours before · no penalty` : "Any time before the reservation"}</Text>
                </View>
                {!!policy && (
                  <View style={s.step}>
                    <View style={[s.stepDot, { backgroundColor: colors.warning }]} />
                    <Text style={s.stepTitle}>Inside {policy.free_cancellation_hours} hours</Text>
                    <Text style={s.stepSub}>{fee} fee · no card needed today</Text>
                  </View>
                )}
              </View>
            </View>
            {/* exactly what is confirmed: the server's own sentence */}
            <View style={s.rows}>
              <Text style={s.summary}>{main}</Text>
              {(!!organizerName || !!params.phone) && (
                <View style={s.rowBetween}><Text style={s.rowLabel}>Reservation under</Text>
                  <Text style={s.rowValue}>{[organizerName, params.phone].filter(Boolean).join(" · ")}</Text></View>
              )}
              <View style={s.rowBetween}><Text style={s.rowLabel}>Today</Text><Text style={[s.rowValue, { color: colors.success, fontFamily: fonts.semibold }]}>No charge</Text></View>
            </View>
            {!!headsUp && (
              <View style={s.headsUp}><Text style={s.headsUpText}><Text style={{ fontFamily: fonts.bold }}>Heads up: </Text>{headsUp}</Text></View>
            )}
            <Pressable onPress={() => run(true, overrides)} style={({ pressed }) => [s.primary, s.big, pressed && { backgroundColor: colors.brandSecondary }]} testID="book-confirm">
              <Text style={[s.primaryText, { fontSize: 16 }]}>{policy ? "Accept policy & book table" : "Book table"}</Text>
            </Pressable>
            <Pressable onPress={onClose} style={s.quiet} testID="book-not-yet"><Text style={s.quietText}>Not yet</Text></Pressable>
          </View>
        )}

        {!busy && !result?.booked && !ready && missing.includes("phone") && (
          <View style={{ gap: spacing.md }} testID="book-phone">
            <View style={s.rows}>
              <View style={s.rowBetween}><Text style={s.rowLabel}>Seating</Text><Text style={s.rowValue}>Standard</Text></View>
              <View style={s.rowBetween}><Text style={s.rowLabel}>Today</Text><Text style={[s.rowValue, { color: colors.success, fontFamily: fonts.semibold }]}>No charge</Text></View>
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm }}>
              <View style={s.sMark}><Text style={s.sMarkText}>S</Text></View>
              <Text style={s.secure}>Secure your reservation</Text>
            </View>
            <View style={{ gap: 6 }}>
              <Text style={s.label}>Phone number</Text>
              <View style={s.phoneBox}>
                <Text style={s.phoneCode}>🇺🇸 +1</Text>
                <TextInput style={s.phoneInput} placeholder="(555) 000-0000" placeholderTextColor={colors.faint} keyboardType="phone-pad"
                  value={typed.phone ?? ""} onChangeText={(v) => setTyped((x) => ({ ...x, phone: v }))} testID="book-phone-input" />
              </View>
              <Text style={s.help}>We'll only use this for your reservation.</Text>
            </View>
            {missing.filter((k) => k !== "phone").map((k) => (
              <TextInput key={k} style={s.input} placeholder={LABEL[k] || k} placeholderTextColor={colors.faint}
                value={typed[k] || ""} onChangeText={(v) => setTyped((x) => ({ ...x, [k]: v }))} />
            ))}
            <Pressable onPress={recheck} disabled={!typed.phone?.trim()} style={[s.primary, !typed.phone?.trim() && { opacity: 0.45 }]} testID="book-phone-continue">
              <Text style={s.primaryText}>Continue</Text>
            </Pressable>
            <Pressable onPress={onClose} style={s.quiet}><Text style={s.quietText}>Cancel</Text></Pressable>
          </View>
        )}

        {!busy && !result?.booked && walkIn && (
          <View style={{ gap: spacing.md }} testID="book-walk-in">
            <Text style={s.walkPill}>Walk-in & call-in only</Text>
            <Text style={s.body}>{venueName} doesn't take bookings through SeatAll. Call the host stand, or go early.</Text>
            <Pressable onPress={() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(venueName)}`)} style={s.outline}>
              <Feather name="phone" size={15} color={colors.onSurface} /><Text style={s.outlineText}>Find their number on Maps</Text>
            </Pressable>
            <Text style={s.help}>Need guaranteed seats? Ask @SeatAll in the chat for places you can book.</Text>
            <Pressable onPress={onClose} style={s.quiet}><Text style={s.quietText}>Close</Text></Pressable>
          </View>
        )}

        {!busy && failed && (
          <View style={{ gap: spacing.md }} testID="book-failed">
            <View style={s.headsUp}>
              <Text style={s.headsUpText}><Text style={{ fontFamily: fonts.bold }}>{reason === "timeout" ? "The booking system didn't respond." : error ?? result?.message}</Text> Nothing was booked and nothing was charged.</Text>
            </View>
            <View style={{ flexDirection: "row", gap: spacing.sm }}>
              <Pressable onPress={() => run(false, overrides)} style={[s.primary, { flex: 1 }]} testID="book-retry"><Text style={s.primaryText}>Try again</Text></Pressable>
              <Pressable onPress={onClose} style={[s.outline, { paddingHorizontal: spacing.lg }]}><Text style={s.outlineText}>Close</Text></Pressable>
            </View>
          </View>
        )}

        {!busy && !result?.booked && !ready && !missing.includes("phone") && !walkIn && !failed && !!result && (
          <View style={{ gap: spacing.md }} testID="book-other">
            <Text style={s.body}>{result.message}</Text>
            {missing.map((k) => (
              <TextInput key={k} style={s.input} placeholder={LABEL[k] || k} placeholderTextColor={colors.faint}
                value={typed[k] || ""} onChangeText={(v) => setTyped((x) => ({ ...x, [k]: v }))}
                keyboardType={k === "party_size" ? "phone-pad" : "default"} />
            ))}
            {!!result.alternatives?.length && (
              <View style={{ gap: spacing.sm }}>
                <Text style={s.label}>Other times</Text>
                <View style={s.chips}>
                  {result.alternatives.map((alt) => <Chip key={alt} label={alt} icon="clock" tone="white" onPress={() => pickTime(alt)} />)}
                </View>
              </View>
            )}
            {missing.length > 0 && <Pressable onPress={recheck} style={s.primary}><Text style={s.primaryText}>Check again</Text></Pressable>}
            <Pressable onPress={onClose} style={s.quiet}><Text style={s.quietText}>Close</Text></Pressable>
          </View>
        )}
      </View>
    </Sheet>
  );
}

/** The booking this plan has (v2 "Booking confirmed" card): the code, the party, Add to calendar and Directions,
 * the free-cancel window, and the organizer's Cancel booking (preview the fee, then table only or the whole plan). */
export function BookingBanner({ userId, planId, venueName, when, code, isOrganizer, onChanged, calendarUrl, partyLine, policyLine, mapsQuery, past }: {
  userId: string; planId: string; venueName: string; when: string; code: string | null; isOrganizer: boolean; onChanged: () => void;
  calendarUrl?: string | null;   // the plan's pre-filled Google Calendar link (only for an upcoming booking)
  partyLine?: string;            // "Table for 3 · under Anu"
  policyLine?: string;           // "Free to cancel until …, then $30."
  mapsQuery?: string;            // for Directions
  past?: boolean;                // the plan's day has gone by: a grey record (who, the code), nothing to act on
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const preview = async () => {
    setBusy(true); setError(null);
    try { setAsking((await cancelBooking(userId, planId, false)).message); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const confirm = async () => {
    setBusy(true); setError(null);
    try { await cancelBooking(userId, planId, true); setAsking(null); onChanged(); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  // the other thing "cancel" can mean: the whole plan, with its table (everyone is told)
  const endPlan = async () => {
    setBusy(true); setError(null);
    try { await cancelPlan(userId, planId, true); setAsking(null); onChanged(); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  if (past) {
    // A past booking (2026-11-03): no Directions, calendar, cancellation window or Cancel; the code stays, small
    return (
      <View style={[s.banner, s.pastBanner]} testID="booking-past">
        <View style={s.row}>
          <View style={s.pastDot}><Feather name="check" size={14} color={colors.muted} /></View>
          <Text style={s.pastKicker}>Booked</Text>
        </View>
        <Title style={s.venue}>{venueName}</Title>
        <Body style={s.body}>{[when, partyLine].filter(Boolean).join(" · ")}</Body>
        {!!code && <Text style={s.pastCode}>Confirmation code {code}</Text>}
      </View>
    );
  }

  return (
    <View style={s.banner} testID="booking-confirmed">
      <View style={s.row}>
        <View style={s.okDot}><Feather name="check" size={15} color="#FFFFFF" /></View>
        <Text style={s.okKicker}>Booking confirmed</Text>
      </View>
      <Title style={s.venue}>{venueName}</Title>
      <Body style={s.body}>{when}</Body>
      {!!code && (
        <View style={s.codeBox}>
          <Text style={s.codeLabel}>Confirmation code</Text>
          <Text style={s.code}>{code}</Text>
        </View>
      )}
      {!!partyLine && <Body style={s.body}>{partyLine}</Body>}
      <View style={s.pair}>
        {!!calendarUrl && (
          <Pressable style={s.pairBtn} onPress={() => Linking.openURL(calendarUrl)} testID="booking-calendar">
            <Feather name="calendar" size={14} color={colors.onSurface} /><Text style={s.pairText}>Add to calendar</Text>
          </Pressable>
        )}
        {!!mapsQuery && (
          <Pressable style={s.pairBtn} onPress={() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapsQuery)}`)}>
            <Feather name="navigation" size={14} color={colors.onSurface} /><Text style={s.pairText}>Directions</Text>
          </Pressable>
        )}
      </View>
      {!!calendarUrl && (
        <Pressable onPress={() => Linking.openURL(calendarFileUrl(userId, planId))} hitSlop={6}>
          <Text style={s.link}>Apple / Outlook calendar (.ics)</Text>
        </Pressable>
      )}
      {!!policyLine && <Text style={s.policy}>{policyLine}</Text>}
      {!!error && <Text style={s.err}>{error}</Text>}
      {isOrganizer && !asking && (
        <View style={s.row}><Button title="Cancel booking…" variant="secondary" small loading={busy} onPress={preview} /></View>
      )}
      {!!asking && (
        <View style={s.ask}>
          <Body style={s.body}>{asking}</Body>
          <Body style={s.body}>
            Cancel just the table and the plan stays on, so you can book again. Or cancel the whole plan: everyone is told.
          </Body>
          <View style={s.row}>
            <Button title="Cancel the table only" variant="danger" small disabled={busy} onPress={confirm} />
            <Button title="Cancel the whole plan" variant="danger" small disabled={busy} onPress={endPlan} />
            <Button title="Keep it" variant="outline" small onPress={() => setAsking(null)} />
          </View>
        </View>
      )}
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  head: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingBottom: 4 },
  thumb: { width: 56, height: 56, borderRadius: radius.mdl - 2, overflow: "hidden", backgroundColor: colors.surfaceInverse },
  headSub: { fontFamily: fonts.regular, fontSize: 13, color: colors.bodyWarm, marginTop: 2 },
  checking: { flexDirection: "row", alignItems: "center", gap: spacing.smd, paddingVertical: spacing.sm },
  dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.brandPrimary, opacity: 0.7 },
  checkingText: { fontFamily: fonts.regular, fontSize: 14, color: colors.muted },
  doneIcon: { width: 84, height: 84, borderRadius: 42, backgroundColor: colors.successSoft, alignItems: "center", justifyContent: "center" },
  doneTitle: { fontFamily: fonts.display, fontSize: 34, lineHeight: 36, color: colors.inkDeep },
  doneSub: { fontFamily: fonts.regular, fontSize: 14, color: colors.bodyWarm, textAlign: "center" },
  codeCard: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.mdl, padding: spacing.mdl, gap: spacing.sm },
  rowBetween: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: spacing.sm },
  rowLabel: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.bodyWarm },
  rowValue: { fontFamily: fonts.regular, fontSize: 13.5, color: colors.inkDeep, flexShrink: 1, textAlign: "right" },
  rows: { backgroundColor: colors.soft, borderRadius: radius.mdl - 2, paddingVertical: spacing.md, paddingHorizontal: spacing.mdl, gap: 6 },
  summary: { fontFamily: fonts.medium, fontSize: 14, lineHeight: 20, color: colors.inkDeep, marginBottom: 4 },
  label: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 1, textTransform: "uppercase", color: colors.bodyWarm },
  timeline: { paddingLeft: 22, gap: spacing.mdl },
  rail: { position: "absolute", left: 6, top: 8, bottom: 8, width: 2, backgroundColor: colors.border },
  step: { gap: 2 },
  stepDot: { position: "absolute", left: -22, top: 3, width: 14, height: 14, borderRadius: 7, borderWidth: 3, borderColor: colors.paperDeep },
  stepTitle: { fontFamily: fonts.semibold, fontSize: 14, color: colors.inkDeep },
  stepSub: { fontFamily: fonts.regular, fontSize: 13, color: colors.bodyWarm },
  headsUpText: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 19, color: colors.onSurface },
  primary: { height: 52, borderRadius: radius.mdl, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  big: { height: 56 },
  primaryText: { fontFamily: fonts.semibold, fontSize: 15, color: "#FFFFFF" },
  quiet: { height: 44, alignItems: "center", justifyContent: "center" },
  quietText: { fontFamily: fonts.medium, fontSize: 14, color: colors.muted },
  outline: { height: 46, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: spacing.sm },
  outlineText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onSurface },
  sMark: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" },
  sMarkText: { fontFamily: fonts.displayItalic, fontSize: 16, color: "#FFFFFF" },
  secure: { fontFamily: fonts.display, fontSize: 22, color: colors.inkDeep },
  phoneBox: { flexDirection: "row", alignItems: "center", height: 52, borderRadius: radius.mdl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: spacing.mdl, gap: spacing.smd },
  phoneCode: { fontFamily: fonts.regular, fontSize: 15, color: colors.bodyWarm },
  phoneInput: { flex: 1, fontFamily: fonts.regular, fontSize: 16, color: colors.onSurface, height: "100%" },
  help: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted },
  walkPill: { alignSelf: "flex-start", height: 26, lineHeight: 26, paddingHorizontal: spacing.smd, borderRadius: radius.pill, overflow: "hidden", backgroundColor: colors.warningSoft, color: colors.warning, fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.6, textTransform: "uppercase" },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  banner: { marginTop: spacing.sm, gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1.5, borderColor: colors.success, borderRadius: 22, padding: 18 },
  okDot: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.success, alignItems: "center", justifyContent: "center" },
  pastBanner: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.soft, gap: spacing.sm },
  pastDot: { width: 26, height: 26, borderRadius: 13, borderWidth: 1.5, borderColor: colors.faint, alignItems: "center", justifyContent: "center" },
  pastKicker: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  pastCode: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted, letterSpacing: 0.4 },
  okKicker: { fontFamily: fonts.bold, fontSize: 12, letterSpacing: 1.2, textTransform: "uppercase", color: colors.success },
  codeBox: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", backgroundColor: colors.soft, borderRadius: radius.mdl - 2, paddingVertical: spacing.md, paddingHorizontal: spacing.mdl },
  codeLabel: { fontFamily: fonts.regular, fontSize: 13, color: colors.bodyWarm },
  code: { fontFamily: fonts.display, fontSize: 24, letterSpacing: 2, color: colors.inkDeep },
  pair: { flexDirection: "row", gap: spacing.sm },
  pairBtn: { flex: 1, height: 42, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6 },
  pairText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.onSurface },
  link: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.brandPrimary },
  policy: { fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 19, color: colors.muted },
  venue: { fontFamily: fonts.display, fontSize: 22, lineHeight: 26 },
  body: { fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  bold: { fontFamily: fonts.semibold, color: colors.onSurface },
  done: { fontFamily: fonts.display, fontSize: 22, color: colors.success },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  headsUp: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.warningSoft },
  ask: { gap: spacing.sm, paddingTop: spacing.sm, borderTopWidth: 1, borderTopColor: colors.hairSoft },
  input: {
    backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderRadius: radius.md,
    paddingHorizontal: spacing.md, paddingVertical: 10, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface,
  },
}));
