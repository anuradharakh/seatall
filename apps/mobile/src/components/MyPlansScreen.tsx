import Feather from "@react-native-vector-icons/feather";
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getMyPlans, setRsvp } from "../services/chatApi";
import { PlanSummary, User } from "../types";
import { PlanCard } from "./cards";
import { AvatarStack, Badge, Body, Button, Caption, Card, Chip, Display, EmptyState, Kicker, SectionLabel, Skeleton, Title, toneFor } from "./ui";

// The Plans tab, "My Plans" (design: Plans Tab - Overview). Every current plan is in exactly one section,
// from the person's own answer and the plan's facts (docs/QA_TEST_PLAN.md §5c): invitations to answer,
// upcoming plans, drafts (no time or no place yet), and the ones they can't make. Past plans stay on the Profile.

type Props = {
  user: User;
  onOpenPlan: (plan: PlanSummary) => void;
  onStartPlan: () => void;
};

const DAY_MS = 24 * 60 * 60 * 1000;

const day = (p: PlanSummary) =>
  p.start_at ? new Date(p.start_at).toLocaleDateString([], { month: "short", day: "numeric", timeZone: p.timezone }) : null;
const time = (p: PlanSummary) =>
  p.start_at ? new Date(p.start_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", timeZone: p.timezone }) : null;
// a plan with no title is named by its place, else its group, else who's organizing it
const titleOf = (p: PlanSummary) =>
  p.title || p.venue_name || (p.group_name ? `${p.group_name} plan` : `Plan with ${p.organizer_name ?? "friends"}`);
// the line under the title: the place (unless it's already the title) and the time
const placeAndTime = (p: PlanSummary) => [
  p.title ? p.venue_name ?? "Place to be decided" : p.venue_name ? null : "Place to be decided",
  p.start_at ? `${time(p)}` : "Time not set",
].filter(Boolean).join(" · ");

type Section = "invitations" | "upcoming" | "drafts" | "declined";

/** The section a plan belongs in (QA P-01 to P-04). */
export function sectionOf(p: PlanSummary): Section {
  if (p.my_rsvp === "declined") return "declined";
  if (!p.is_organizer && p.my_rsvp === "pending") return "invitations";
  return p.start_at && p.venue_name ? "upcoming" : "drafts";
}

const FILTERS: { key: "all" | Section; label: string }[] = [
  { key: "all", label: "All" },
  { key: "invitations", label: "Invitations" },
  { key: "upcoming", label: "Upcoming" },
  { key: "drafts", label: "Drafts" },
  { key: "declined", label: "Can't make it" },
];

export default function MyPlansScreen({ user, onOpenPlan, onStartPlan }: Props) {
  const s = useStyles();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | Section>("all");

  const refresh = useCallback(() => {
    setError(null);
    getMyPlans(user.user_id, false, true).then((p) => { setPlans(p); setError(null); })
      .catch(() => setError("Couldn't load your plans."));
  }, [user.user_id]);
  useEffect(() => { refresh(); }, [refresh]);    // refreshes each time this person opens the tab (QA P-14)

  const by = (sec: Section) => (plans ?? []).filter((p) => sectionOf(p) === sec);
  const sections = { invitations: by("invitations"), upcoming: by("upcoming"), drafts: by("drafts"), declined: by("declined") };
  // a filter whose section just emptied (say, the last invitation was answered) falls back to All
  const active = filter !== "all" && sections[filter].length === 0 ? "all" : filter;
  const show = (sec: Section) => (active === "all" || active === sec) && sections[sec].length > 0;

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <View style={s.head}>
        <View style={{ flex: 1 }}>
          <Display style={{ fontSize: 34, lineHeight: 38 }}>My Plans</Display>
          <Caption style={{ fontSize: 13 }}>Manage your social gatherings and events</Caption>
        </View>
        <Button title="Start a plan" icon="plus" small onPress={onStartPlan} />
      </View>

      {plans && plans.length > 0 ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.sm }}>
          {FILTERS.filter((f) => f.key === "all" || sections[f.key].length > 0).map((f) => (
            <Chip
              key={f.key}
              tone="white"
              selected={active === f.key}
              label={f.key === "all" ? f.label : `${f.label} · ${sections[f.key].length}`}
              onPress={() => setFilter(f.key)}
            />
          ))}
        </ScrollView>
      ) : null}

      {plans === null ? (
        error ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={refresh} />
          </Card>
        ) : (
          <View style={{ gap: spacing.md }}><Skeleton height={170} /><Skeleton height={170} /></View>
        )
      ) : plans.length === 0 ? (
        <EmptyState icon="calendar" title="No plans yet" body="Start one with SeatAll, or open a group and type @SeatAll." action="Start a plan" onAction={onStartPlan} />
      ) : null}

      {show("invitations") && (
        <View>
          <SectionLabel>Invitations</SectionLabel>
          <View style={s.list}>
            {sections.invitations.map((p) => <Invitation key={p.id} plan={p} userId={user.user_id} onOpen={onOpenPlan} onChanged={refresh} />)}
          </View>
        </View>
      )}

      {show("upcoming") && (
        <View>
          <SectionLabel>Upcoming plans</SectionLabel>
          <View style={s.list}>
            {sections.upcoming.map((p) => <PlanCard key={p.id} plan={p} title={titleOf(p)} onPress={() => onOpenPlan(p)} />)}
          </View>
        </View>
      )}

      {show("drafts") && (
        <View>
          <SectionLabel>Drafts & pending</SectionLabel>
          <View style={s.list}>
            {sections.drafts.map((p) => <Draft key={p.id} plan={p} onOpen={onOpenPlan} />)}
          </View>
        </View>
      )}

      {show("declined") && (
        <View>
          <SectionLabel>You can't make it</SectionLabel>
          <View style={s.list}>
            {sections.declined.map((p) => (
              <Card key={p.id} onPress={() => onOpenPlan(p)} style={s.declined}>
                <Body muted numberOfLines={1} style={{ flex: 1, fontSize: 14 }}>{titleOf(p)}{day(p) ? ` · ${day(p)}` : ""}</Body>
                <Text style={s.link}>Change</Text>
              </Card>
            ))}
          </View>
        </View>
      )}
    </ScrollView>
  );
}

function Draft({ plan, onOpen }: { plan: PlanSummary; onOpen: (p: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Card onPress={() => onOpen(plan)} style={s.draft}>
      <View style={s.draftIcon}><Feather name="edit-3" size={18} color={colors.brandPrimary} /></View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={s.draftTitle} numberOfLines={1}>{titleOf(plan)}</Text>
        <Caption numberOfLines={1} style={{ fontStyle: "italic", fontSize: 13 }}>
          {[plan.start_at ? `${day(plan)}, ${time(plan)}` : "Time not set", plan.venue_name ?? "Place to be decided"].join(" · ")}
        </Caption>
        <View style={{ marginTop: 4 }}>
          <Badge label={plan.is_organizer ? "You're organizing" : "Still being planned"} tone={plan.is_organizer ? "peach" : "sand"} />
        </View>
      </View>
      <Feather name="chevron-right" size={18} color={colors.faint} />
    </Card>
  );
}

/** An invitation: Accept answers at once; Decline asks first with what leaving changes (as the plan screen does). */
function Invitation({ plan, userId, onOpen, onChanged }: {
  plan: PlanSummary; userId: string; onOpen: (p: PlanSummary) => void; onChanged: () => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isNew = !!plan.created_at && Date.now() - new Date(plan.created_at).getTime() < DAY_MS;
  const host = plan.organizer_name ?? "The organizer";
  const people = (plan.people_names ?? []).map((name) => ({ name, avatar_tone: toneFor(name) }));

  const answer = async (status: "accepted" | "declined") => {
    setBusy(true); setError(null);
    try { await setRsvp(userId, plan.id, status); setAsking(false); onChanged(); }
    catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  const leave = [
    `${host} carries on with the plan; you can change your mind later.`,
    plan.i_voted ? "Your vote will be removed." : null,
    plan.booked ? `The table stays booked for ${plan.party_size ?? plan.people}; ${host} will be told.` : null,
  ].filter(Boolean).join(" ");

  return (
    <Card style={{ gap: spacing.md }}>
      <Pressable onPress={() => onOpen(plan)} style={{ gap: spacing.xs }}>
        <View style={s.row}>
          <Kicker style={{ color: colors.brandPrimary }}>{isNew ? "New invite" : "Invitation"}</Kicker>
          {!!day(plan) && <Text style={s.date}>{day(plan)}</Text>}
        </View>
        <Title style={s.inviteTitle} numberOfLines={2}>{titleOf(plan)}</Title>
        <View style={s.line}>
          <Feather name="map-pin" size={12} color={colors.muted} />
          <Caption numberOfLines={1} style={{ fontSize: 13 }}>{placeAndTime(plan)}</Caption>
        </View>
        <Caption style={{ fontSize: 13 }}>Invited by <Text style={s.strong}>{host}</Text></Caption>
      </Pressable>
      {asking ? (
        <View style={{ gap: spacing.sm }}>
          <Body style={{ fontSize: 14, lineHeight: 20 }}>Can't make it? {leave}</Body>
          <View style={s.buttons}>
            <Button title="Confirm & opt out" small loading={busy} onPress={() => answer("declined")} />
            <Button title="Keep my seat" small variant="outline" onPress={() => setAsking(false)} />
          </View>
        </View>
      ) : (
        <View style={[s.row, { flexWrap: "wrap" }]}>
          {people.length ? <AvatarStack people={people} size={26} /> : <View />}
          <View style={s.buttons}>
            <Button title="Accept" small icon="check" loading={busy} onPress={() => answer("accepted")} />
            <Button title="Decline" small variant="secondary" disabled={busy} onPress={() => setAsking(true)} />
          </View>
        </View>
      )}
      {!!error && <Text style={s.err}>{error}</Text>}
    </Card>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1 },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xl },
  head: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  list: { gap: spacing.md },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.sm },
  line: { flexDirection: "row", alignItems: "center", gap: 4 },
  date: { fontFamily: fonts.display, fontSize: 18, color: colors.brandPrimary },
  inviteTitle: { fontFamily: fonts.display, fontSize: 24, lineHeight: 28 },
  strong: { fontFamily: fonts.semibold, color: colors.onSurface },
  buttons: { flexDirection: "row", gap: spacing.sm, flexWrap: "wrap" },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  draft: { flexDirection: "row", alignItems: "center", gap: spacing.md, borderStyle: "dashed", borderColor: colors.peachDeep, backgroundColor: colors.paperDeep },
  draftIcon: { width: 48, height: 48, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  draftTitle: { fontFamily: fonts.semibold, fontSize: 16, color: colors.onSurface },
  declined: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingVertical: spacing.md, backgroundColor: colors.paperDeep },
  link: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary },
}));
