import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getMyPlans } from "../services/chatApi";
import { PlanSummary, User } from "../types";
import { Avatar, AvatarStack, Body, Button, Card, Skeleton, toneFor } from "./ui";
import { VenuePhoto } from "./VenuePhoto";

// The Plans tab, "My Plans". Every current plan is in exactly one section (decided 2026-11-02, docs/QA_TEST_PLAN.md
// §5c): an invitation until you open it (its screen, its plan chat or the group chat it lives in), then a draft until
// it's decided (the table is booked, or an event was picked and it has a time), then upcoming; the ones you can't make
// sit apart. Nobody answers here: "I'm in" / "can't make it" is in the chat and on the plan screen, so a card only
// opens the plan. Past plans stay on the Profile.
// v2 look (the design handoff, screen 11): no filter chips; the first upcoming plan is a photo card.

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

/** The section a plan belongs in (QA P-01 to P-04, decided 2026-11-02). */
export function sectionOf(p: PlanSummary): Section {
  if (p.my_rsvp === "declined") return "declined";
  if (!p.is_organizer && !p.seen) return "invitations";
  return p.decided ? "upcoming" : "drafts";
}

export default function MyPlansScreen({ user, onOpenPlan, onStartPlan }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    setError(null);
    getMyPlans(user.user_id, false, true).then((p) => { setPlans(p); setError(null); })
      .catch(() => setError("Couldn't load your plans."));
  }, [user.user_id]);
  useFocusEffect(refresh);    // re-read each time this person comes to the tab (QA P-14)

  const by = (sec: Section) => (plans ?? []).filter((p) => sectionOf(p) === sec);
  const sections = { invitations: by("invitations"), upcoming: by("upcoming"), drafts: by("drafts"), declined: by("declined") };
  const head = (icon: React.ComponentProps<typeof Feather>["name"], label: string) => (
    <View style={s.sectionHead}><Feather name={icon} size={13} color={colors.muted} /><Text style={s.kicker}>{label}</Text></View>
  );

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
      <View style={s.head}>
        <View style={{ flex: 1 }}>
          <Text style={s.title}>My Plans</Text>
          <Text style={s.subtitle}>Manage your social gatherings and events</Text>
        </View>
        <Pressable onPress={onStartPlan} style={({ pressed }) => [s.start, pressed && { backgroundColor: colors.brandSecondary }]} testID="plans-start">
          <Text style={s.startText}>+ Start a plan</Text>
        </Pressable>
      </View>

      {plans === null ? (
        error ? (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={refresh} />
          </Card>
        ) : (
          <View style={{ gap: spacing.md }}><Skeleton height={170} /><Skeleton height={120} /></View>
        )
      ) : plans.length === 0 ? (
        <View style={s.empty} testID="plans-empty">
          <View style={s.emptyIcon}><Feather name="calendar" size={26} color={colors.brandPrimary} /></View>
          <Text style={s.emptyTitle}>Nothing here yet</Text>
          <Text style={s.emptyBody}>Start one with SeatAll, or open a group and type @SeatAll.</Text>
        </View>
      ) : null}

      {sections.invitations.length > 0 && (
        <View>
          {head("mail", "Invitations")}
          <View style={s.list}>
            {sections.invitations.map((p) => <Invitation key={p.id} plan={p} onOpen={onOpenPlan} />)}
          </View>
        </View>
      )}

      {sections.upcoming.length > 0 && (
        <View>
          {head("calendar", "Upcoming plans")}
          <View style={s.list}>
            {sections.upcoming.map((p, i) => (i === 0
              ? <UpcomingPhoto key={p.id} plan={p} onOpen={onOpenPlan} />
              : <UpcomingCard key={p.id} plan={p} onOpen={onOpenPlan} />))}
          </View>
        </View>
      )}

      {sections.drafts.length > 0 && (
        <View>
          {head("edit-3", "Drafts & pending")}
          <View style={s.list}>
            {sections.drafts.map((p) => <Draft key={p.id} plan={p} onOpen={onOpenPlan} />)}
          </View>
        </View>
      )}

      {sections.declined.length > 0 && (
        <View>
          {head("x-circle", "You can't make it")}
          <View style={s.list}>
            {sections.declined.map((p) => (
              <Pressable key={p.id} onPress={() => onOpenPlan(p)} style={s.declined}>
                <Text style={s.declinedText} numberOfLines={1}>{titleOf(p)}{day(p) ? ` · ${day(p)}` : ""}</Text>
                <Text style={s.link}>Change</Text>
              </Pressable>
            ))}
          </View>
        </View>
      )}
    </ScrollView>
  );
}

const STATUS: Record<string, [string, string, string]> = {         // label, background, text
  booked: ["Booked", "#DDECE0", "#2F7A4D"], ready_to_book: ["Ready to book", "#F4E1C0", "#A36218"],
  planning: ["Planning", "#F8E3D2", "#5A1A04"], draft: ["Draft", "#EBDDC4", "#3F362E"],
};

/** The first upcoming plan: the venue photo, status and day, title, place · time, faces and who's confirmed. */
function UpcomingPhoto({ plan, onOpen }: { plan: PlanSummary; onOpen: (p: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const [label, bg, fg] = plan.booked ? STATUS.booked : STATUS[plan.status] ?? STATUS.planning;
  const people = (plan.people_names ?? []).map((name) => ({ name, avatar_tone: toneFor(name) }));
  return (
    <Pressable onPress={() => onOpen(plan)} style={s.upPhotoCard} testID={`plans-upcoming-${plan.id}`}>
      <View style={s.upPhoto}><Feather name="calendar" size={32} color={colors.brandPrimary} /><VenuePhoto placeId={plan.venue_place_id} width={800} /></View>
      <View style={{ paddingHorizontal: 4, paddingTop: spacing.mdl, paddingBottom: 4, gap: spacing.sm }}>
        <View style={s.row}>
          <Text style={[s.badge, { backgroundColor: bg, color: fg }]}>{label}</Text>
          {!!day(plan) && <Text style={s.date}>{day(plan)}</Text>}
        </View>
        <Text style={s.upTitle} numberOfLines={2}>{titleOf(plan)}</Text>
        <View style={s.line}><Feather name="map-pin" size={13} color={colors.muted} /><Text style={s.meta} numberOfLines={1}>{placeAndTime(plan)}</Text></View>
        <View style={s.divider} />
        <View style={s.row}>
          {people.length ? <AvatarStack people={people} size={28} /> : <View />}
          <Text style={[s.confirmed, plan.accepted < plan.people && { color: colors.muted }]}>
            {plan.booked ? `Booked${plan.confirmation_number ? ` · ${plan.confirmation_number}` : ""}` : `${plan.accepted} of ${plan.people} confirmed`}
          </Text>
        </View>
      </View>
    </Pressable>
  );
}

/** The other upcoming plans: an icon card with the title, place, day · time and how many are invited. */
function UpcomingCard({ plan, onOpen }: { plan: PlanSummary; onOpen: (p: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Pressable onPress={() => onOpen(plan)} style={s.iconCard} testID={`plans-upcoming-${plan.id}`}>
      <View style={s.iconTile}><Feather name={plan.booked ? "check-circle" : "calendar"} size={22} color={colors.brandPrimary} /></View>
      <Text style={s.iconTitle} numberOfLines={2}>{titleOf(plan)}</Text>
      {!!plan.title && !!plan.venue_name && <Text style={s.iconPlace}>{plan.venue_name}</Text>}
      <Text style={s.iconWhen}>{[day(plan), time(plan)].filter(Boolean).join(" · ")}</Text>
      <View style={s.divider} />
      <View style={s.row}>
        <Text style={s.meta}>{plan.people} {plan.people === 1 ? "person" : "people"} invited</Text>
        <Feather name="chevron-right" size={16} color={colors.faint} />
      </View>
    </Pressable>
  );
}

function Draft({ plan, onOpen }: { plan: PlanSummary; onOpen: (p: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Pressable onPress={() => onOpen(plan)} style={s.draft} testID={`plans-draft-${plan.id}`}>
      <View style={s.draftIcon}><Feather name="edit-3" size={20} color={colors.inkSoft} /></View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={s.draftTitle} numberOfLines={1}>{titleOf(plan)}</Text>
        <Text style={s.draftSub} numberOfLines={1}>
          {[plan.start_at ? `${day(plan)}, ${time(plan)}` : "Time not set", plan.title ? plan.venue_name ?? "Location TBD" : plan.venue_name ? null : "Location TBD"].filter(Boolean).join(" · ")}
        </Text>
        <View style={{ flexDirection: "row", alignItems: "center", gap: spacing.sm, flexWrap: "wrap" }}>
          <Text style={s.draftTag}>{plan.is_organizer ? "You're organizing" : "Still being planned"}</Text>
          {!plan.is_organizer && plan.my_rsvp === "pending" && <Text style={s.needChip}>Your answer needed</Text>}
        </View>
      </View>
      <Feather name="chevron-right" size={18} color={colors.faint} />
    </Pressable>
  );
}

/** An invitation: a plan someone put you in that you haven't opened yet. Tapping it opens the plan (and so moves it
 *  to Drafts); you answer there or in the chat. */
function Invitation({ plan, onOpen }: { plan: PlanSummary; onOpen: (p: PlanSummary) => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const isNew = !!plan.created_at && Date.now() - new Date(plan.created_at).getTime() < DAY_MS;
  const host = plan.organizer_name ?? "The organizer";
  return (
    <Pressable onPress={() => onOpen(plan)} style={({ pressed }) => [s.invite, pressed && { opacity: 0.9 }]} testID={`plans-invite-${plan.id}`}
      accessibilityRole="button" accessibilityLabel={`${titleOf(plan)}, invited by ${host}`}>
      <View style={{ flexDirection: "row", gap: spacing.mdl }}>
        <View style={s.invitePhoto}>
          <Feather name="mail" size={26} color={colors.brandPrimary} />
          <VenuePhoto placeId={plan.venue_place_id} width={240} />
          {isNew && <Text style={s.newTag}>New</Text>}
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 5 }}>
          <View style={[s.row, { alignItems: "baseline" }]}>
            <Text style={s.inviteTitle} numberOfLines={2}>{titleOf(plan)}</Text>
            {!!day(plan) && <Text style={s.inviteDate}>{day(plan)}</Text>}
          </View>
          <View style={s.line}><Feather name="map-pin" size={12} color={colors.muted} /><Text style={s.meta} numberOfLines={1}>{placeAndTime(plan)}</Text></View>
          <View style={s.line}>
            <Avatar name={host} tone={toneFor(host)} size={18} />
            <Text style={s.meta}>Invited by <Text style={s.strong}>{host}</Text>{plan.group_name ? ` · ${plan.group_name}` : ""}</Text>
          </View>
          <Text style={s.openLink}>Open to see the plan ›</Text>
        </View>
      </View>
    </Pressable>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { padding: spacing.lg, paddingBottom: spacing["3xl"], gap: spacing.xl, maxWidth: 760, width: "100%", alignSelf: "center" },
  head: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  title: { fontFamily: fonts.display, fontSize: 34, lineHeight: 37, color: colors.onSurface },
  subtitle: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted, marginTop: 2 },
  start: { height: 44, paddingHorizontal: spacing.lg, borderRadius: radius.md, backgroundColor: colors.brandPrimary, justifyContent: "center" },
  startText: { fontFamily: fonts.semibold, fontSize: 14, color: "#FFFFFF" },
  sectionHead: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginBottom: spacing.md },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  list: { gap: spacing.md },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.sm },
  line: { flexDirection: "row", alignItems: "center", gap: 5 },
  meta: { flexShrink: 1, fontFamily: fonts.regular, fontSize: 12.5, color: colors.muted },
  strong: { fontFamily: fonts.semibold, color: colors.onSurface },
  divider: { height: 1, backgroundColor: colors.hairSoft, marginVertical: 4 },
  badge: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", paddingHorizontal: 9, paddingVertical: 4, borderRadius: radius.pill, overflow: "hidden" },
  date: { fontFamily: fonts.display, fontSize: 17, color: colors.brandPrimary },
  invite: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: radius.lg, padding: spacing.mdl },
  invitePhoto: { width: 96, height: 96, borderRadius: radius.mdl - 2, overflow: "hidden", backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  newTag: { position: "absolute", top: 8, right: 8, fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: "#FFFFFF", backgroundColor: colors.brandPrimary, paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.pill, overflow: "hidden" },
  inviteTitle: { flex: 1, fontFamily: fonts.display, fontSize: 21, lineHeight: 23, color: colors.onSurface },
  inviteDate: { fontFamily: fonts.semibold, fontSize: 12, color: colors.brandPrimary },
  upPhotoCard: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: 22, padding: spacing.md, overflow: "hidden" },
  upPhoto: { height: 170, borderRadius: radius.mdl, overflow: "hidden", backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  upTitle: { fontFamily: fonts.display, fontSize: 26, lineHeight: 29, color: colors.onSurface },
  confirmed: { fontFamily: fonts.medium, fontSize: 12.5, color: colors.success },
  iconCard: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, borderRadius: 22, padding: 18, gap: spacing.sm },
  iconTile: { width: 48, height: 48, borderRadius: radius.mdl - 2, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  iconTitle: { fontFamily: fonts.display, fontSize: 24, lineHeight: 27, color: colors.onSurface },
  iconPlace: { fontFamily: fonts.regular, fontSize: 14, color: colors.inkSoft },
  iconWhen: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary },
  draft: { flexDirection: "row", alignItems: "center", gap: spacing.mdl, backgroundColor: colors.paperDeep, borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.border, borderRadius: 20, paddingVertical: spacing.mdl, paddingHorizontal: spacing.lg },
  draftIcon: { width: 52, height: 52, borderRadius: radius.mdl - 2, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" },
  draftTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  draftSub: { fontFamily: fonts.regular, fontSize: 13, fontStyle: "italic", color: colors.muted },
  needChip: { fontFamily: fonts.bold, fontSize: 10.5, letterSpacing: 0.6, textTransform: "uppercase", color: "#A36218", backgroundColor: "#F4E1C0", paddingHorizontal: 7, paddingVertical: 2, borderRadius: radius.pill, overflow: "hidden", marginTop: 4 },
  openLink: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary, marginTop: 4 },
  draftTag: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: colors.faint, marginTop: 4 },
  declined: { flexDirection: "row", alignItems: "center", gap: spacing.md, paddingVertical: spacing.md, paddingHorizontal: spacing.lg, borderRadius: radius.lg, backgroundColor: colors.paperDeep, borderWidth: 1, borderColor: colors.hairSoft },
  declinedText: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.muted },
  link: { fontFamily: fonts.semibold, fontSize: 13, color: colors.brandPrimary },
  empty: { alignItems: "center", paddingVertical: 40, paddingHorizontal: spacing.xl, gap: spacing.smd },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  emptyTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  emptyBody: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 21, color: colors.muted, textAlign: "center" },
}));
