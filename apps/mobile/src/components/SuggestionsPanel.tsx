import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { PlanSuggestion, decideSuggestion, getPlanSuggestions } from "../services/chatApi";
import { PlanView } from "../types";
import { Body, Button, Caption, Card, FeatherName, SectionLabel } from "./ui";

// The plan's open suggestions (plan_suggestions). The organizer accepts or declines; everyone else sees what is
// waiting. A booked plan can't take a new time or place until the table is cancelled (decided 2026-10-29), so
// there the organizer only gets Decline for those; a note ("other") can still be accepted.

const OPEN = ["draft", "planning", "ready_to_book", "booked"];

/** Who gets "Suggest a change": people in the plan who haven't declined, not the organizer (they decide), on a
 * plan that is still on. */
export const canSuggest = (plan: PlanView, userId: string) => {
  const me = plan.participants?.find((p) => p.user_id === userId);
  return !!me && !me.is_organizer && me.response_status !== "declined" && OPEN.includes(plan.status) && !plan.is_past;
};

const ICON: Record<PlanSuggestion["kind"], FeatherName> = { time: "clock", venue: "map-pin", other: "edit-3" };

export function SuggestionsPanel({ userId, plan, isOrganizer, onChanged }: {
  userId: string; plan: PlanView; isOrganizer: boolean; onChanged: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [items, setItems] = useState<PlanSuggestion[]>([]);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // re-read when the plan changes (its version moves on every accept, dismiss and reschedule) and on coming back to
  // the screen (a new suggestion doesn't move the version)
  const load = useCallback(() => {
    getPlanSuggestions(userId, plan.id).then(setItems).catch(() => setItems([]));
  }, [userId, plan.id]);
  useEffect(() => { load(); }, [load, plan.version]);
  useFocusEffect(load);

  const open = items.filter((x) => x.status === "open");
  if (!open.length) return null;

  const tz = plan.timezone;
  const when = (iso: string) => new Date(iso).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz });
  const organizer = plan.participants?.find((p) => p.is_organizer)?.name ?? "the organizer";
  const booked = plan.status === "booked";

  const decide = async (x: PlanSuggestion, accept: boolean) => {
    setBusy(x.id); setError(null);
    try { await decideSuggestion(userId, plan.id, x.id, accept, plan.version); setConfirming(null); }
    catch (e: any) { setError(e.message); }
    setBusy(null);
    load(); onChanged();
  };

  return (
    <View style={{ gap: spacing.sm }}>
      <SectionLabel>Suggestions</SectionLabel>
      {open.map((x) => {
        const what = x.kind === "time" && x.proposed_start_at ? `moving it to ${when(x.proposed_start_at)}`
          : x.kind === "venue" ? `going to ${x.proposed_option_name ?? "another place"} instead` : "a change";
        const passed = x.kind === "time" && !!x.proposed_start_at && new Date(x.proposed_start_at) <= new Date();
        const waitsForTable = booked && x.kind !== "other";
        const canAccept = isOrganizer && !passed && !waitsForTable;
        return (
          <Card key={x.id} style={s.card} testID={`suggestion-${x.id}`}>
            <View style={s.head}>
              <View style={s.icon}><Feather name={ICON[x.kind]} size={16} color={colors.brandPrimary} /></View>
              <View style={{ flex: 1 }}>
                <Text style={s.title}>{x.by ?? "Someone"} suggests {what}</Text>
                {!!x.note && <Body style={s.note}>"{x.note}"</Body>}
              </View>
            </View>
            {!isOrganizer && <Caption>Waiting for {organizer} to decide.</Caption>}
            {isOrganizer && passed && <Caption>That time has passed.</Caption>}
            {isOrganizer && waitsForTable && <Caption>Cancel the booking first to accept this.</Caption>}
            {isOrganizer && (confirming === x.id ? (
              <View style={s.confirm}>
                <Body style={s.note}>
                  {x.kind === "time" ? `Move the plan to ${when(x.proposed_start_at!)}? Everyone is asked again whether they can come.`
                    : x.kind === "venue" ? `Make ${x.proposed_option_name ?? "it"} the place? Everyone is told.` : "Accept it? Everyone is told."}
                </Body>
                <View style={s.row}>
                  <Button title="Yes, accept" small loading={busy === x.id} onPress={() => decide(x, true)} testID={`suggestion-${x.id}-confirm`} />
                  <Button title="Not yet" variant="outline" small onPress={() => setConfirming(null)} />
                </View>
              </View>
            ) : (
              <View style={s.row}>
                {canAccept && <Button title="Accept" small disabled={!!busy} onPress={() => setConfirming(x.id)} testID={`suggestion-${x.id}-accept`} />}
                <Button title="Decline" variant="secondary" small loading={busy === x.id} disabled={!!busy} onPress={() => decide(x, false)} testID={`suggestion-${x.id}-decline`} />
              </View>
            ))}
          </Card>
        );
      })}
      {!!error && <Text style={s.err}>{error}</Text>}
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  card: { gap: spacing.sm, borderWidth: 1, borderColor: colors.hairSoft },
  head: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start" },
  icon: { width: 32, height: 32, borderRadius: 16, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  title: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  note: { fontSize: 14, lineHeight: 20, color: colors.inkSoft },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  confirm: { gap: spacing.sm, padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
}));
