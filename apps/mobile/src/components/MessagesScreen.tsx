import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useMemo, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import { getConversations, getGroups, getMyPlans } from "../services/chatApi";
import { ConversationItem, MyGroup, PlanSummary, User } from "../types";
import { AgentAvatar, Avatar, Body, Button, Caption, Card, EmptyState, Header, Skeleton, toneFor } from "./ui";

// The Messages hub (the v2 design handoff, screen 12): every chat in one list, newest first. Group chats, plans'
// shared chats and past 1:1 chats with SeatAll. A search over names, places and the last message, the filter chips
// All / Groups / Direct (the private SeatAll chats until 1:1 chats with friends exist, B-V5) / With a plan, and a
// strip with the chat's plan. Faces and plans come from the groups and plans lists the app already reads; if those
// fail the rows still show. "New chat" opens the "Who's this plan with?" sheet.
// The list reloads whenever it opens or you come back to it; unread chats show a count (B1). It is a plain ScrollView
// with every row rendered, like Home: a FlatList renders ~10 rows and adds more only when the list itself scrolls,
// but on the web the page scrolls instead, so the last chats never appeared.

type Props = {
  user: User;
  onOpen: (c: ConversationItem) => void;
  onNewChat: () => void;
  onBack?: () => void;
};

type Filter = "all" | "groups" | "direct" | "plans";
const FILTERS: [Filter, string][] = [["all", "All"], ["groups", "Groups"], ["direct", "Direct"], ["plans", "With a plan"]];

// A one-line preview: SeatAll writes Markdown (**bold**, bullets), which the list shows as plain text.
const plain = (t: string) => t.replace(/\*\*|__|`/g, "").replace(/^\s*[*•-]\s+/gm, "").replace(/\s+/g, " ").trim();

function ago(iso: string | null): string {
  if (!iso) return "";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h ago`;
  if (mins < 60 * 24 * 2) return "Yesterday";
  return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" });
}

const live = (p: PlanSummary) => !p.is_past && p.status !== "cancelled";

/** The plan strip: what the chat's plan is doing, in the design's colours. The plan's name is left out when the row
 *  already carries it (a plan's own chat). */
function strip(p: PlanSummary, rowTitle: string): { text: string; tone: "good" | "amber" | "rust" | "sand" } {
  const name = p.name || p.title || null;           // the plan's name (never a place being voted on, src/planDisplay.ts)
  const named = name === rowTitle ? null : name;
  const when = p.start_at ? new Date(p.start_at).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) : null;
  const say = (label: string, ...rest: (string | null | undefined)[]) => {
    const tail = rest.filter(Boolean).join(" · ");
    return tail ? `${label}: ${tail}` : label;
  };
  if (p.booked) return { text: say("Booked", named, p.venue_name !== name ? p.venue_name : null, when), tone: "good" };
  if (p.status === "ready_to_book") return { text: say("Ready to book", named, when), tone: "amber" };
  if (p.status === "draft" || (!p.venue_name && !p.options_count)) return { text: say("Draft", named, "place TBD"), tone: "sand" };
  return { text: say("Active plan", named, p.place_status === "leading" ? `top pick ${p.venue_name}` : null, when), tone: "rust" };
}

export default function MessagesScreen({ user, onOpen, onNewChat, onBack }: Props) {
  const s = useStyles();
  const { colors } = useTheme();
  const [items, setItems] = useState<ConversationItem[] | null>(null);
  const [groups, setGroups] = useState<MyGroup[]>([]);
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");

  const load = useCallback(() => {
    setError(null);
    getGroups(user.user_id).then(setGroups).catch(() => {});
    getMyPlans(user.user_id, false, true).then(setPlans).catch(() => {});
    return getConversations(user.user_id).then((c) => { setItems(c); setError(null); }).catch((e) => setError(e.message));
  }, [user.user_id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  // Each row with its people and its plan: a group's newest live plan, a plan chat's or private chat's own plan.
  const rows = useMemo(() => (items ?? []).map((item) => {
    const group = item.group_id ? groups.find((g) => g.id === item.group_id) : undefined;
    const plan = item.plan_id ? plans.find((p) => p.id === item.plan_id)
      : item.group_id ? plans.find((p) => p.group_id === item.group_id && live(p)) : undefined;
    const people = group ? group.members.filter((m) => m.id !== user.user_id).map((m) => m.display_name)
      : (plan?.people_names ?? []).filter((n) => n !== user.name);
    return { item, plan: plan && live(plan) ? plan : undefined, people, size: group?.members.length ?? plan?.people };
  }), [items, groups, plans, user.user_id, user.name]);

  const q = query.trim().toLowerCase();
  const shown = rows.filter(({ item, plan, people }) =>
    (filter === "all" || (filter === "groups" && item.kind === "group") || (filter === "direct" && item.kind === "private")
      || (filter === "plans" && !!plan))
    && (!q || [item.title, item.last_text, item.last_sender, plan?.title, plan?.venue_name, ...people]
      .some((t) => t?.toLowerCase().includes(q))));
  const active = rows.filter((r) => r.plan).length;

  return (
    <View style={s.screen}>
      <Header title="Messages" onBack={onBack} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={s.list} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
        <View style={s.search}>
          <Feather name="search" size={16} color={colors.faint} />
          <TextInput value={query} onChangeText={setQuery} placeholder="Search people, places, messages…" placeholderTextColor={colors.faint}
            style={s.searchInput} testID="messages-search" accessibilityLabel="Search chats" />
          {!!query && <Pressable onPress={() => setQuery("")} hitSlop={8} accessibilityLabel="Clear search"><Feather name="x" size={16} color={colors.muted} /></Pressable>}
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: spacing.sm }}>
          {FILTERS.map(([key, label]) => {
            const on = filter === key;
            return (
              <Pressable key={key} onPress={() => setFilter(key)} style={[s.chip, on && s.chipOn]} testID={`messages-filter-${key}`}
                accessibilityRole="button" accessibilityState={{ selected: on }}>
                <Text style={[s.chipText, on && { color: colors.onBrandPrimary }]}>{label}</Text>
              </Pressable>
            );
          })}
        </ScrollView>

        <View style={s.headRow}>
          <Text style={s.kicker}>Recent conversations</Text>
          {active > 0 && <Text style={s.active}>{active} with a live plan</Text>}
        </View>

        {!items && !error && [1, 2, 3].map((i) => <Skeleton key={i} height={92} />)}
        {!!error && (
          <Card style={{ alignItems: "center", gap: spacing.sm }}>
            <Body muted style={{ textAlign: "center" }}>{error}</Body>
            <Button title="Try again" variant="secondary" small onPress={load} />
          </Card>
        )}
        {items?.length === 0 && (
          <EmptyState icon="message-circle" title="No conversations yet" body="Start a chat with SeatAll, or open a group and type @SeatAll." />
        )}
        {!!items?.length && shown.length === 0 && <Caption style={s.footer}>No chats match.</Caption>}

        {shown.map(({ item, plan, people, size }) => (
          <Row key={`${item.kind}-${item.conversation_id ?? item.plan_id}`} item={item} plan={plan} people={people} size={size} onOpen={onOpen} />
        ))}
        {!!items?.length && <Caption style={s.footer}>Private chats with SeatAll are only visible to you.</Caption>}
      </ScrollView>

      <Pressable onPress={onNewChat} style={({ pressed }) => [s.fab, pressed && { backgroundColor: colors.brandSecondary }]}
        accessibilityRole="button" accessibilityLabel="New chat" testID="messages-new-chat">
        <Feather name="plus" size={18} color={colors.onBrandPrimary} />
        <Text style={s.fabText}>New chat</Text>
      </Pressable>
    </View>
  );
}

function Row({ item, plan, people, size, onOpen }: {
  item: ConversationItem; plan?: PlanSummary; people: string[]; size?: number; onOpen: (c: ConversationItem) => void;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const unread = item.unread ?? 0;
  const st = plan ? strip(plan, item.title) : null;
  const tones = {
    good: [colors.successSoft, colors.success], amber: ["#F4E1C0", "#A36218"],
    rust: [colors.surfaceTertiary, colors.brandDeep], sand: ["#EBDDC4", "#5A4220"],
  } as const;
  const kind = item.kind === "private" ? "Planner" : size ? `${size} ${size === 1 ? "guest" : "guests"}` : item.kind === "group" ? "Group" : "Plan";
  // A private chat is titled "SeatAll"; its plan is named in the strip (or in the title when the plan is gone).
  const title = item.kind === "private" && st ? "SeatAll" : item.title;

  return (
    <Pressable onPress={() => onOpen(item)} style={({ pressed }) => [s.row, pressed && { opacity: 0.85 }]} accessibilityRole="button"
      testID={`messages-row-${item.conversation_id ?? item.plan_id}`}>
      <View style={s.top}>
        <View style={s.faces}>
          {item.kind === "private" ? <AgentAvatar size={48} /> : people.length === 0 ? (
            <View style={s.icon}><Feather name={item.kind === "group" ? "users" : "calendar"} size={18} color={colors.brandPrimary} /></View>
          ) : (
            <>
              <View style={{ position: "absolute", left: 0, top: 0 }}><Avatar name={people[0]} tone={toneFor(people[0])} size={34} ring /></View>
              {people.length > 1 && (
                <View style={{ position: "absolute", right: 0, bottom: 0 }}>
                  {people.length > 2
                    ? <View style={[s.more]}><Text style={s.moreText}>+{people.length - 1}</Text></View>
                    : <Avatar name={people[1]} tone={toneFor(people[1])} size={30} ring />}
                </View>
              )}
            </>
          )}
          {unread > 0 && (
            <View style={s.count} accessibilityLabel={`${unread} unread`}>
              <Text style={s.countText}>{unread > 99 ? "99+" : unread}</Text>
            </View>
          )}
        </View>
        <View style={s.flex}>
          <View style={s.line}>
            <Text style={[s.name, unread > 0 && s.bold]} numberOfLines={1}>{title}</Text>
            <Text style={[s.time, unread > 0 && { color: colors.brandPrimary }]}>{ago(item.last_at)}</Text>
          </View>
          <View style={[s.line, { marginTop: 2 }]}>
            <Text style={s.kind}>{kind}</Text>
            <Text style={[s.preview, unread > 0 && { color: colors.onSurface }]} numberOfLines={1}>
              {item.last_text
                ? <>{!!item.last_sender && `${item.last_sender}: `}{plain(item.last_text)}</>
                : <Text style={{ color: colors.faint }}>No messages yet</Text>}
            </Text>
          </View>
        </View>
      </View>
      {st && (
        <View style={[s.strip, { backgroundColor: tones[st.tone][0] }]}>
          <View style={[s.dot, { backgroundColor: tones[st.tone][1] }]} />
          <Text style={[s.stripText, { color: tones[st.tone][1] }]} numberOfLines={1}>{st.text}</Text>
          <Feather name="chevron-right" size={14} color={tones[st.tone][1]} />
        </View>
      )}
    </Pressable>
  );
}

const useStyles = makeStyles((colors) => ({
  screen: { flex: 1, backgroundColor: colors.surface },
  list: { padding: spacing.lg, paddingTop: spacing.xs, paddingBottom: 110, gap: spacing.smd, maxWidth: 760, width: "100%", alignSelf: "center" },
  search: { height: 46, borderRadius: radius.md + 2, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft, flexDirection: "row", alignItems: "center", gap: spacing.smd, paddingHorizontal: 14 },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface, outlineStyle: "none" } as any,
  chip: { height: 34, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" },
  chipOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  chipText: { fontFamily: fonts.medium, fontSize: 13, color: colors.clayInk },
  headRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: spacing.sm },
  kicker: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", color: colors.muted },
  active: { fontFamily: fonts.semibold, fontSize: 12, color: colors.brandPrimary },
  row: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.hairSoft, padding: 14, gap: spacing.smd },
  top: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  faces: { width: 48, height: 48 },
  icon: { width: 48, height: 48, borderRadius: 24, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" },
  more: { width: 30, height: 30, borderRadius: 15, backgroundColor: colors.peachAlt, borderWidth: 2, borderColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  moreText: { fontFamily: fonts.semibold, fontSize: 10, color: colors.brandDeep },
  flex: { flex: 1, minWidth: 0 },
  line: { flexDirection: "row", alignItems: "baseline", gap: spacing.sm },
  name: { flex: 1, fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  bold: { fontFamily: fonts.bold },
  time: { fontFamily: fonts.regular, fontSize: 11.5, color: colors.faint },
  kind: { fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 0.6, textTransform: "uppercase", color: colors.muted },
  preview: { flex: 1, fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  count: { position: "absolute", top: -3, right: -3, minWidth: 18, height: 18, borderRadius: 9, paddingHorizontal: 5, backgroundColor: colors.brandPrimary, borderWidth: 2, borderColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  countText: { fontFamily: fonts.bold, fontSize: 10, color: colors.onBrandPrimary },
  strip: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingVertical: spacing.sm, paddingHorizontal: spacing.smd, borderRadius: radius.md },
  dot: { width: 7, height: 7, borderRadius: 4 },
  stripText: { flex: 1, fontFamily: fonts.semibold, fontSize: 12.5 },
  footer: { textAlign: "center", paddingVertical: spacing.sm, color: colors.faint },
  fab: { position: "absolute", right: spacing.lg, bottom: 28, height: 50, paddingLeft: 14, paddingRight: 18, borderRadius: 25, backgroundColor: colors.brandPrimary, flexDirection: "row", alignItems: "center", gap: spacing.sm, shadowColor: colors.brandPrimary, shadowOpacity: 0.35, shadowRadius: 20, shadowOffset: { width: 0, height: 8 } },
  fabText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.onBrandPrimary },
}));
