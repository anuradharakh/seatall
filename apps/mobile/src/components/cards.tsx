// Cards built from the kit on our own data shapes.

import Feather from "@react-native-vector-icons/feather";
import React from "react";
import { Text, View } from "react-native";

import { fonts, makeStyles, spacing, useTheme } from "../constants/theme";
import { PlanSummary } from "../types";
import { AvatarStack, Badge, Caption, Card, Kicker, Title, toneFor } from "./ui";
import { VenuePhoto } from "./VenuePhoto";

export function planWhen(p: PlanSummary): string {
  if (!p.start_at) return "Time not set yet";
  return new Date(p.start_at).toLocaleString([], {
    weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: p.timezone,
  });
}

const STATUS: Record<string, { label: string; tone: "green" | "amber" | "sand" | "peach" }> = {
  booked: { label: "Booked", tone: "green" },
  ready_to_book: { label: "Ready to book", tone: "amber" },
  planning: { label: "Planning", tone: "amber" },
  draft: { label: "Draft", tone: "sand" },
  completed: { label: "Done", tone: "sand" },
  cancelled: { label: "Cancelled", tone: "peach" },
};

/** A plan in a list (Home): status, time, title, place, who's in, and whether you still have to answer. */
export function PlanCard({ plan, onPress, title: given }: { plan: PlanSummary; onPress: () => void; title?: string }) {
  const s = useStyles();
  const { colors } = useTheme();
  const status = plan.booked ? STATUS.booked : STATUS[plan.status] ?? STATUS.planning;
  const title = given || plan.title || plan.venue_name || "Plan in progress";
  const where = [plan.title && plan.venue_name ? plan.venue_name : null, plan.group_name].filter(Boolean).join(" · ");
  const people = (plan.people_names ?? []).map((name) => ({ name, avatar_tone: toneFor(name) }));
  return (
    <Card onPress={onPress} style={{ padding: 0, overflow: "hidden" }}>
      {/* the place's photo; without one, a calm tile instead of a stock picture */}
      <View style={[s.cover, plan.booked && { backgroundColor: colors.successSoft }]}>
        <Feather name={plan.booked ? "check-circle" : "coffee"} size={24} color={plan.booked ? colors.success : colors.brandPrimary} />
        <VenuePhoto placeId={plan.venue_place_id} width={720} />
      </View>
      <View style={s.body}>
        <View style={s.row}>
          <Badge label={status.label} tone={status.tone} />
          <Kicker numberOfLines={1} style={{ flexShrink: 1 }}>{planWhen(plan)}</Kicker>
        </View>
        <Title style={s.title} numberOfLines={1}>{title}</Title>
        {where ? <Caption numberOfLines={1}>{where}</Caption> : null}
        {plan.my_rsvp === "pending" && !plan.is_past ? <Badge label="Your answer needed" tone="amber" /> : null}
        <View style={[s.row, { marginTop: 2 }]}>
          {people.length ? <AvatarStack people={people} size={24} /> : <View />}
          <Text style={[s.confirm, !plan.booked && plan.accepted < plan.people && { color: colors.muted }]}>
            {plan.booked
              ? `Booked ✓${plan.confirmation_number ? ` · ${plan.confirmation_number}` : ""}`
              : `${plan.accepted} of ${plan.people} confirmed`}
          </Text>
        </View>
      </View>
    </Card>
  );
}

const useStyles = makeStyles((colors) => ({
  cover: { height: 96, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", overflow: "hidden" },
  body: { padding: spacing.lg, gap: spacing.sm },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.sm },
  title: { fontFamily: fonts.display, fontSize: 24, lineHeight: 28 },
  confirm: { fontFamily: fonts.medium, fontSize: 12, color: colors.success },
}));
