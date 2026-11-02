import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useState } from "react";
import { View, Text, TextInput, Linking, ActivityIndicator, Pressable } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { BookOverrides, BookResult, bookPlan, calendarFileUrl, cancelBooking, cancelPlan } from "../services/chatApi";
import { Body, Button, Card, Chip, Kicker, Title } from "./ui";

const LABEL: Record<string, string> = { phone: "Mobile number", party_size: "Party size", date: "Date (YYYY-MM-DD)", time_of_day: "Time (e.g. 6:30pm)" };

// The server's summary ends with "Heads up: …" when someone hasn't answered; shown apart so it isn't missed.
const splitHeadsUp = (summary?: string) => {
  const [main, ...rest] = (summary ?? "").split(" Heads up: ");
  return { main, headsUp: rest.join(" Heads up: ") || null };
};

/** Book a venue for the plan: shows exactly what will be booked (and any fee), then books on the organizer's click. */
export function BookPanel({ userId, planId, optionId, venueName, onClose, onDone }: {
  userId: string; planId: string; optionId: string; venueName: string; onClose: () => void; onDone: () => void;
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
  const { main, headsUp } = splitHeadsUp(result?.confirmation?.summary);

  return (
    <Card style={s.panel}>
      <Kicker style={{ color: colors.brandPrimary }}>Review & book</Kicker>
      <Title style={s.venue}>{venueName}</Title>
      {busy && (
        <View style={s.row}><ActivityIndicator color={colors.brandPrimary} /><Body muted>Checking the table…</Body></View>
      )}
      {!!error && <Text style={s.err}>{error}</Text>}

      {!busy && result?.booked && (
        <>
          <View style={s.row}><Feather name="check-circle" size={20} color={colors.success} /><Text style={s.done}>Booked ✓</Text></View>
          <Body style={s.body}>{result.message}</Body>
          <View style={s.row}><Button title="Close" variant="outline" small onPress={onClose} /></View>
        </>
      )}

      {!busy && !result?.booked && ready && (
        <>
          <View style={s.summary}>
            <Feather name="calendar" size={16} color={colors.brandPrimary} />
            <Body style={[s.body, { flex: 1 }]}>{main}</Body>
          </View>
          {!!headsUp && (
            <View style={s.headsUp}>
              <Feather name="alert-circle" size={15} color={colors.warning} />
              <Body style={[s.body, { flex: 1 }]}><Text style={s.bold}>Heads up: </Text>{headsUp}</Body>
            </View>
          )}
          <View style={s.row}>
            <Button title="Confirm booking" icon="check" small onPress={() => run(true, overrides)} />
            <Button title="Not now" variant="outline" small onPress={onClose} />
          </View>
        </>
      )}

      {!busy && !result?.booked && !ready && !!result && (
        <>
          <Body style={s.body}>{result.message}</Body>
          {missing.map((k) => (
            <TextInput key={k} style={s.input} placeholder={LABEL[k] || k} placeholderTextColor={colors.faint}
              value={typed[k] || ""} onChangeText={(v) => setTyped((t) => ({ ...t, [k]: v }))}
              keyboardType={k === "phone" || k === "party_size" ? "phone-pad" : "default"} />
          ))}
          {!!result.alternatives?.length && (
            <View style={s.row}>
              {result.alternatives.map((t) => <Chip key={t} label={t} icon="clock" tone="white" onPress={() => pickTime(t)} />)}
            </View>
          )}
          <View style={s.row}>
            {missing.length > 0 && <Button title="Check again" small onPress={recheck} />}
            <Button title="Close" variant="outline" small onPress={onClose} />
          </View>
        </>
      )}
      {!busy && !!error && <View style={s.row}><Button title="Close" variant="outline" small onPress={onClose} /></View>}
    </Card>
  );
}

/** The booking this plan has (v2 "Booking confirmed" card): the code, the party, Add to calendar and Directions,
 * the free-cancel window, and the organizer's Cancel booking (preview the fee, then table only or the whole plan). */
export function BookingBanner({ userId, planId, venueName, when, code, isOrganizer, onChanged, calendarUrl, partyLine, policyLine, mapsQuery }: {
  userId: string; planId: string; venueName: string; when: string; code: string | null; isOrganizer: boolean; onChanged: () => void;
  calendarUrl?: string | null;   // the plan's pre-filled Google Calendar link (only for an upcoming booking)
  partyLine?: string;            // "Table for 3 · under Anu"
  policyLine?: string;           // "Free to cancel until …, then $30."
  mapsQuery?: string;            // for Directions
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
  panel: { marginTop: spacing.sm, gap: spacing.sm, backgroundColor: colors.paperDeep, borderColor: colors.border },
  banner: { marginTop: spacing.sm, gap: spacing.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1.5, borderColor: colors.success, borderRadius: 22, padding: 18 },
  okDot: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.success, alignItems: "center", justifyContent: "center" },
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
  summary: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  headsUp: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.warningSoft },
  ask: { gap: spacing.sm, paddingTop: spacing.sm, borderTopWidth: 1, borderTopColor: colors.hairSoft },
  input: {
    backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderRadius: radius.md,
    paddingHorizontal: spacing.md, paddingVertical: 10, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface,
  },
}));
