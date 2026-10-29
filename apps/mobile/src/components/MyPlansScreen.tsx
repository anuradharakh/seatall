import React, { useCallback, useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, StyleSheet, ActivityIndicator } from "react-native";

import { COLORS, AvatarTone } from "../constants/colors";
import { FONT } from "../constants/typography";
import { getMyPlans, setRsvp } from "../services/chatApi";
import { PlanSummary, User } from "../types";
import Avatar from "./Avatar";
import PhotoPlaceholder from "./PhotoPlaceholder";
import { ArrowRightIcon, CalendarIcon, PinIcon, PlusIcon } from "./Icons";

// The Plans tab, "My Plans" (design: Plans Tab - Overview). Every current plan is in exactly one section,
// from the person's own answer and the plan's facts (docs/QA_TEST_PLAN.md §5c): invitations to answer,
// upcoming plans, drafts (no time or no place yet), and the ones they can't make. Past plans stay on the Profile.

type Props = {
  user: User;
  onOpenPlan: (plan: PlanSummary) => void;
  onStartPlan: () => void;
};

const TONES: AvatarTone[] = ["clay", "olive", "sky", "rose", "sand", "peach"];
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

/** The section a plan belongs in (QA P-01 to P-04). */
export function sectionOf(p: PlanSummary): "invitations" | "upcoming" | "drafts" | "declined" {
  if (p.my_rsvp === "declined") return "declined";
  if (!p.is_organizer && p.my_rsvp === "pending") return "invitations";
  return p.start_at && p.venue_name ? "upcoming" : "drafts";
}

export default function MyPlansScreen({ user, onOpenPlan, onStartPlan }: Props) {
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    getMyPlans(user.user_id, false, true).then((p) => { setPlans(p); setError(null); })
      .catch(() => setError("Couldn't load your plans."));
  }, [user.user_id]);
  useEffect(() => { refresh(); }, [refresh]);    // the tab remounts this screen each time it opens (QA P-14)

  const by = (s: ReturnType<typeof sectionOf>) => (plans ?? []).filter((p) => sectionOf(p) === s);
  const invitations = by("invitations"), upcoming = by("upcoming"), drafts = by("drafts"), declined = by("declined");

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.head}>
        <View style={styles.flex}>
          <Text style={styles.h1}>My Plans</Text>
          <Text style={styles.sub}>Manage your social gatherings and events</Text>
        </View>
        <Pressable onPress={onStartPlan} style={styles.start} accessibilityLabel="Start a plan">
          <PlusIcon color="#fff" size={14} />
          <Text style={styles.startText}>Start a plan</Text>
        </Pressable>
      </View>

      {plans === null ? (
        error ? <Text style={styles.err}>{error}</Text> : <ActivityIndicator color={COLORS.primary} style={{ marginTop: 30 }} />
      ) : plans.length === 0 ? (
        <View style={styles.empty}>
          <Text style={styles.emptyTitle}>No plans yet</Text>
          <Text style={styles.sub}>Start one with SeatAll, or open a group and type @SeatAll.</Text>
        </View>
      ) : null}

      {invitations.length > 0 && (
        <Section label="INVITATIONS">
          {invitations.map((p) => <Invitation key={p.id} plan={p} userId={user.user_id} onOpen={onOpenPlan} onChanged={refresh} />)}
        </Section>
      )}

      {upcoming.length > 0 && (
        <Section label="UPCOMING PLANS">
          {upcoming.map((p, i) => (
            <Pressable key={p.id} onPress={() => onOpenPlan(p)} style={styles.card}>
              <PhotoPlaceholder label="venue" tone={p.booked ? "sage" : "warm"} radius={14} style={styles.photo} />
              <View style={styles.rowBetween}>
                <Text style={[styles.pill, p.booked ? styles.pillOn : null]}>{p.booked ? "CONFIRMED" : "PLANNING"}</Text>
                <Text style={styles.date}>{day(p)}</Text>
              </View>
              <Text style={styles.cardTitle} numberOfLines={2}>{titleOf(p)}</Text>
              <View style={styles.line}>
                <PinIcon color={COLORS.muted} size={13} />
                <Text style={styles.meta} numberOfLines={1}> {placeAndTime(p)}</Text>
              </View>
              <View style={[styles.rowBetween, styles.divider]}>
                <Faces names={p.people_names ?? []} offset={i} />
                <Text style={styles.meta}>{p.accepted} of {p.people} confirmed</Text>
              </View>
            </Pressable>
          ))}
        </Section>
      )}

      {drafts.length > 0 && (
        <Section label="DRAFTS & PENDING">
          {drafts.map((p) => (
            <Pressable key={p.id} onPress={() => onOpenPlan(p)} style={styles.draft}>
              <View style={styles.draftIcon}><CalendarIcon color={COLORS.muted} size={20} /></View>
              <View style={styles.flex}>
                <Text style={styles.draftTitle} numberOfLines={1}>{titleOf(p)}</Text>
                <Text style={styles.draftMeta} numberOfLines={1}>
                  {[p.start_at ? `${day(p)}, ${time(p)}` : "Time not set", p.venue_name ?? "Place to be decided"].join(" · ")}
                </Text>
                <Text style={styles.draftTag}>{p.is_organizer ? "YOU'RE ORGANIZING" : "STILL BEING PLANNED"}</Text>
              </View>
              <ArrowRightIcon color={COLORS.faint} size={16} />
            </Pressable>
          ))}
        </Section>
      )}

      {declined.length > 0 && (
        <Section label="YOU CAN'T MAKE IT">
          {declined.map((p) => (
            <Pressable key={p.id} onPress={() => onOpenPlan(p)} style={styles.declined}>
              <Text style={[styles.meta, styles.flex]} numberOfLines={1}>{titleOf(p)}{day(p) ? ` · ${day(p)}` : ""}</Text>
              <Text style={styles.link}>Change</Text>
            </Pressable>
          ))}
        </Section>
      )}
    </ScrollView>
  );
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <View style={styles.section}>
      <Text style={styles.label}>{label}</Text>
      {children}
    </View>
  );
}

function Faces({ names, offset }: { names: string[]; offset: number }) {
  const shown = names.slice(0, 3);
  return (
    <View style={styles.faces}>
      {shown.map((n, i) => (
        <Avatar key={`${n}-${i}`} name={n} size={26} ring tone={TONES[(i + offset) % TONES.length]}
          style={i ? { marginLeft: -8 } : undefined} />
      ))}
      {names.length > 3 && <View style={styles.more}><Text style={styles.moreText}>+{names.length - 3}</Text></View>}
    </View>
  );
}

/** An invitation: Accept answers at once; Decline asks first with what leaving changes (as the plan screen does). */
function Invitation({ plan, userId, onOpen, onChanged }: {
  plan: PlanSummary; userId: string; onOpen: (p: PlanSummary) => void; onChanged: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isNew = !!plan.created_at && Date.now() - new Date(plan.created_at).getTime() < DAY_MS;
  const host = plan.organizer_name ?? "The organizer";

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
    <View style={styles.invite}>
      <Pressable onPress={() => onOpen(plan)} style={styles.inviteTop}>
        <View>
          <PhotoPlaceholder label="venue" tone="night" radius={12} style={styles.thumb} />
          {isNew && <Text style={styles.newBadge}>NEW</Text>}
        </View>
        <View style={styles.flex}>
          <View style={styles.rowBetween}>
            <Text style={[styles.inviteTitle, styles.flex]} numberOfLines={1}>{titleOf(plan)}</Text>
            {!!day(plan) && <Text style={styles.date}>{day(plan)}</Text>}
          </View>
          <View style={styles.line}>
            <PinIcon color={COLORS.muted} size={12} />
            <Text style={styles.meta} numberOfLines={1}> {placeAndTime(plan)}</Text>
          </View>
          <Text style={styles.meta}>Invited by <Text style={styles.strong}>{host}</Text></Text>
        </View>
      </Pressable>
      {asking ? (
        <View style={styles.ask}>
          <Text style={styles.body}>Can't make it? {leave}</Text>
          <View style={styles.buttons}>
            <Pressable disabled={busy} onPress={() => answer("declined")} style={styles.danger}><Text style={styles.onDark}>Confirm & opt out</Text></Pressable>
            <Pressable onPress={() => setAsking(false)} style={styles.ghost}><Text style={styles.ghostText}>Keep my seat</Text></Pressable>
          </View>
        </View>
      ) : (
        <View style={styles.buttons}>
          <Pressable disabled={busy} onPress={() => answer("accepted")} style={styles.accept}><Text style={styles.onDark}>Accept</Text></Pressable>
          <Pressable disabled={busy} onPress={() => setAsking(true)} style={styles.decline}><Text style={styles.declineText}>Decline</Text></Pressable>
        </View>
      )}
      {!!error && <Text style={styles.err}>{error}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  content: { padding: 20, paddingBottom: 40 },
  flex: { flex: 1 },
  head: { flexDirection: "row", alignItems: "flex-start", gap: 12 },
  h1: { fontFamily: FONT.display, fontSize: 34, color: COLORS.text },
  sub: { fontFamily: FONT.regular, fontSize: 13.5, color: COLORS.muted, marginTop: 2 },
  start: { flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: COLORS.primary, borderRadius: 14, paddingHorizontal: 16, paddingVertical: 12 },
  startText: { fontFamily: FONT.bold, fontSize: 14, color: "#fff" },
  section: { marginTop: 26, gap: 12 },
  label: { fontFamily: FONT.bold, fontSize: 12, letterSpacing: 1.4, color: COLORS.inkSoft },
  empty: { marginTop: 30, gap: 4 },
  emptyTitle: { fontFamily: FONT.display, fontSize: 22, color: COLORS.text },
  err: { fontFamily: FONT.regular, fontSize: 12.5, color: COLORS.primary, marginTop: 6 },
  // invitations
  invite: { backgroundColor: COLORS.card, borderRadius: 20, borderWidth: 1, borderColor: COLORS.border, padding: 14, gap: 10 },
  inviteTop: { flexDirection: "row", gap: 12 },
  thumb: { width: 84, height: 84 },
  newBadge: { position: "absolute", top: -6, right: -6, backgroundColor: COLORS.primary, color: "#fff", fontFamily: FONT.bold, fontSize: 10, paddingHorizontal: 6, paddingVertical: 2, borderRadius: 999, overflow: "hidden" },
  inviteTitle: { fontFamily: FONT.display, fontSize: 19, color: COLORS.text },
  buttons: { flexDirection: "row", gap: 8, flexWrap: "wrap" },
  accept: { backgroundColor: COLORS.primary, borderRadius: 10, paddingHorizontal: 18, paddingVertical: 8 },
  decline: { backgroundColor: COLORS.sand, borderRadius: 10, paddingHorizontal: 18, paddingVertical: 8 },
  declineText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.inkSoft },
  danger: { backgroundColor: COLORS.primary, borderRadius: 10, paddingHorizontal: 16, paddingVertical: 8 },
  ghost: { borderRadius: 10, borderWidth: 1, borderColor: COLORS.border, paddingHorizontal: 16, paddingVertical: 8 },
  ghostText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.muted },
  onDark: { fontFamily: FONT.bold, fontSize: 13, color: "#fff" },
  ask: { gap: 8 },
  body: { fontFamily: FONT.regular, fontSize: 13.5, lineHeight: 19, color: COLORS.inkSoft },
  strong: { fontFamily: FONT.semibold, color: COLORS.text },
  // upcoming
  card: { backgroundColor: COLORS.card, borderRadius: 24, borderWidth: 1, borderColor: COLORS.border, padding: 16, gap: 6 },
  photo: { width: "100%", height: 170, marginBottom: 8 },
  rowBetween: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  pill: { fontFamily: FONT.bold, fontSize: 10.5, letterSpacing: 1, color: COLORS.inkSoft, backgroundColor: COLORS.sand, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, overflow: "hidden" },
  pillOn: { backgroundColor: COLORS.peach, color: COLORS.clayInk },
  date: { fontFamily: FONT.display, fontSize: 18, color: COLORS.primary },
  cardTitle: { fontFamily: FONT.display, fontSize: 26, color: COLORS.text },
  line: { flexDirection: "row", alignItems: "center" },
  meta: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted },
  divider: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: COLORS.border, paddingTop: 10, marginTop: 6 },
  faces: { flexDirection: "row", alignItems: "center" },
  more: { marginLeft: -8, width: 26, height: 26, borderRadius: 13, backgroundColor: COLORS.peach, alignItems: "center", justifyContent: "center" },
  moreText: { fontFamily: FONT.bold, fontSize: 10, color: COLORS.clayInk },
  // drafts
  draft: { flexDirection: "row", alignItems: "center", gap: 12, borderWidth: 1, borderStyle: "dashed", borderColor: COLORS.peachDeep, borderRadius: 18, padding: 14, backgroundColor: COLORS.paperDeep },
  draftIcon: { width: 52, height: 52, borderRadius: 12, backgroundColor: COLORS.sand, alignItems: "center", justifyContent: "center" },
  draftTitle: { fontFamily: FONT.semibold, fontSize: 16, color: COLORS.text },
  draftMeta: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted, fontStyle: "italic", marginTop: 2 },
  draftTag: { fontFamily: FONT.bold, fontSize: 10, letterSpacing: 1, color: COLORS.peachDeep, marginTop: 4 },
  // declined
  declined: { flexDirection: "row", alignItems: "center", gap: 10, borderRadius: 14, backgroundColor: COLORS.paperDeep, borderWidth: 1, borderColor: COLORS.hairSoft, paddingHorizontal: 14, paddingVertical: 12 },
  link: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary },
});
