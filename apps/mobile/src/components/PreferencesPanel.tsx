import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import {
  AVOID, BUDGETS, CUISINES, NEIGHBORHOODS, PREF_FIELDS, PREF_META, PrefEntry, PrefField, Prefs, VIBES, choiceLabel, prefSummary,
} from "../prefs";
import { getMyPreferences, saveMyPreferences } from "../services/chatApi";
import { Body, Button, Caption, Card, Chip, Sheet, Skeleton, useToast } from "./ui";

// The Profile's preference tiles (the prototype's look) on our own model (decision Q9): each tile says what you
// answered, "None", "Prefer not to say" or "Not set yet", and opens a sheet to change it. Saved through
// PUT /api/me/preferences, which keeps those states apart. Home area and usual times are private.

export type Choices = { dietary: string[]; preferred_times: string[]; activities?: { key: string; name: string; category: string }[] };

const WEEK: [string, string][] = [["monday", "MO"], ["tuesday", "TU"], ["wednesday", "WE"], ["thursday", "TH"], ["friday", "FR"], ["saturday", "SA"], ["sunday", "SU"]];
const PARTS: [string, string][] = [["morning", "#E0C0B5"], ["afternoon", "#B86A3C"], ["evening", "#7E2800"]];

const pairs = (xs: React.ReactElement[]) => xs.reduce<React.ReactElement[][]>((out, x, i) => { if (i % 2 === 0) out.push([x]); else out[out.length - 1].push(x); return out; }, []);

/** One preference tile (the v2 look): an icon, what it is and what you answered. */
function Tile({ icon, label, value, unset, locked, onPress, testID }: {
  icon: React.ComponentProps<typeof Feather>["name"]; label: string; value: string; unset?: boolean; locked?: boolean; onPress?: () => void; testID?: string;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  return (
    <Pressable testID={testID} onPress={onPress} disabled={!onPress} style={({ pressed }) => [s.tile, pressed && { opacity: 0.85 }]}>
      <View style={s.tileHead}>
        <View style={s.tileIcon}><Feather name={icon} size={17} color={colors.brandPrimary} /></View>
        {locked && <Feather name="lock" size={12} color={colors.faint} />}
      </View>
      <View>
        <Text style={s.tileLabel}>{label}</Text>
        <Text style={[s.tileValue, unset && { color: colors.faint }]} numberOfLines={3}>{value}</Text>
      </View>
    </Pressable>
  );
}

const listChoices = (field: PrefField, choices: Choices, current: string[]) => {
  const base = field === "dietary" ? choices.dietary : field === "preferred_times" ? choices.preferred_times
    : field === "cuisines_like" ? CUISINES : field === "cuisines_dislike" ? [...AVOID, ...CUISINES.filter((c) => !AVOID.includes(c))]
      : VIBES;
  return [...base, ...current.filter((v) => !base.some((b) => b.toLowerCase() === v.toLowerCase()))];   // your own, kept
};

/** The picker for one field (chips, budget levels or one area). Controlled: the caller keeps the value. */
export function PrefPicker({ field, value, onChange, choices }: {
  field: PrefField; value: any; onChange: (v: any) => void; choices: Choices;
}) {
  const s = useStyles();
  const { colors } = useTheme();
  const [own, setOwn] = useState("");
  const [q, setQ] = useState("");

  if (field === "budget_tier") {
    return (
      <View style={{ gap: spacing.sm }}>
        {BUDGETS.map((b) => {
          const on = value === b.tier;
          return (
            <Pressable key={b.tier} testID={`pref-budget-${b.tier}`} onPress={() => onChange(b.tier)}
              style={[s.budget, on && { borderColor: colors.brandPrimary, backgroundColor: colors.surfaceTertiary }]}>
              <Text style={[s.budgetSign, on && { color: colors.brandPrimary }]}>{b.sign}</Text>
              <View style={{ flex: 1 }}><Text style={s.budgetLabel}>{b.label}</Text><Caption>{b.sub}</Caption></View>
              {on && <Feather name="check-circle" size={20} color={colors.brandPrimary} />}
            </Pressable>
          );
        })}
      </View>
    );
  }
  if (field === "home_area") {
    const list = NEIGHBORHOODS.filter((n) => n.toLowerCase().includes(q.toLowerCase()));
    const typed = q.trim() && !NEIGHBORHOODS.some((n) => n.toLowerCase() === q.trim().toLowerCase()) ? q.trim() : null;
    return (
      <View style={{ gap: spacing.md }}>
        <View style={s.search}>
          <Feather name="search" size={16} color={colors.muted} />
          <TextInput style={s.searchInput} placeholder="Search a Chicago neighborhood" placeholderTextColor={colors.faint}
            value={q} onChangeText={setQ} maxLength={60} />
        </View>
        <View style={s.wrap}>
          {typed && <Chip label={`Use "${typed}"`} icon="plus" tone="white" onPress={() => onChange(typed)} />}
          {value && !NEIGHBORHOODS.includes(value) && <Chip label={value} selected onPress={() => onChange(value)} />}
          {list.map((n) => <Chip key={n} label={n} tone="white" selected={value === n} onPress={() => onChange(n)} testID={`pref-area-${n}`} />)}
        </View>
      </View>
    );
  }
  const current: string[] = Array.isArray(value) ? value : [];
  const toggle = (v: string) => onChange(current.some((x) => x.toLowerCase() === v.toLowerCase())
    ? current.filter((x) => x.toLowerCase() !== v.toLowerCase()) : [...current, v]);
  const add = () => { const v = own.trim(); if (v) { if (!current.some((x) => x.toLowerCase() === v.toLowerCase())) onChange([...current, v]); setOwn(""); } };
  return (
    <View style={{ gap: spacing.md }}>
      <View style={s.wrap}>
        {listChoices(field, choices, current).map((v) => (
          <Chip key={v} label={choiceLabel(field, v)} tone="white" testID={`pref-chip-${v}`}
            selected={current.some((x) => x.toLowerCase() === v.toLowerCase())} onPress={() => toggle(v)} />
        ))}
      </View>
      {PREF_META[field].custom && (
        <View style={s.search}>
          <TextInput style={s.searchInput} placeholder="Add your own" placeholderTextColor={colors.faint} value={own}
            onChangeText={setOwn} onSubmitEditing={add} maxLength={60} />
          <Pressable onPress={add} hitSlop={8} accessibilityLabel="Add"><Feather name="plus" size={18} color={colors.brandPrimary} /></Pressable>
        </View>
      )}
    </View>
  );
}

/** "None", "Prefer not to say" and Save for one field; used by the sheet and by onboarding. */
export function useFieldSave(userId: string, source: "profile" | "onboarding", onSaved: (p: Prefs) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (field: PrefField, how: "value" | "none" | "decline", value?: any) => {
    setBusy(true); setError(null);
    try {
      const r = how === "decline" ? await saveMyPreferences(userId, {}, [field], source)
        : await saveMyPreferences(userId, { [field]: how === "none" ? [] : value }, [], source);
      onSaved(r.fields);
      return true;
    } catch (e: any) { setError(e.message); return false; }
    finally { setBusy(false); }
  };
  return { run, busy, error, setError };
}

export function PreferencesPanel({ userId, onSetUp }: { userId: string; onSetUp?: () => void }) {
  const s = useStyles();
  const { colors } = useTheme();
  const toast = useToast();
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [choices, setChoices] = useState<Choices>({ dietary: [], preferred_times: [] });
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<PrefField | null>(null);
  const [draft, setDraft] = useState<any>(null);
  const save = useFieldSave(userId, "profile", setPrefs);

  const load = useCallback(() => {
    setLoadError(null);
    getMyPreferences(userId).then((r) => { setPrefs(r.fields); setChoices(r.choices); }).catch((e) => setLoadError(e.message));
  }, [userId]);
  useFocusEffect(load);          // also after coming back from onboarding

  const open = (f: PrefField) => {
    const e: PrefEntry | undefined = prefs?.[f];
    setDraft(e?.state === "answered" ? e.value : f === "budget_tier" || f === "home_area" ? null : []);
    save.setError(null);
    setEditing(f);
  };
  const finish = async (how: "value" | "none" | "decline") => {
    if (!editing) return;
    if (await save.run(editing, how, draft)) { toast.show("Saved"); setEditing(null); }
  };

  const meta = editing ? PREF_META[editing] : null;
  const isList = editing && editing !== "budget_tier" && editing !== "home_area";
  const empty = draft == null || (Array.isArray(draft) && draft.length === 0);

  const tiles = PREF_FIELDS.filter((f) => f !== "preferred_times");
  const acts = (prefs as any)?.activity_interests as PrefEntry | undefined;
  const actName = (k: string) => choices.activities?.find((a) => a.key === k)?.name ?? k.replace(/_/g, " ");
  const times = prefs?.preferred_times;
  const timeSet = new Set<string>(times?.state === "answered" ? times.value ?? [] : []);

  return (
    <View style={{ gap: 26 }}>
      <View style={{ gap: spacing.md }}>
        <View style={s.head}>
          <Text style={s.headTitle}>Your preferences</Text>
          {!!onSetUp && <Pressable onPress={onSetUp} hitSlop={8} testID="profile-setup"><Text style={s.link}>Edit</Text></Pressable>}
        </View>
        {loadError ? (
          <Card style={{ gap: spacing.sm, alignItems: "flex-start" }}>
            <Body muted>{loadError}</Body>
            <Button title="Try again" variant="secondary" small onPress={load} />
          </Card>
        ) : !prefs ? <Skeleton height={260} /> : (
          <>
            {pairs([
              ...tiles.map((f) => (
                <Tile key={f} icon={PREF_META[f].icon} label={PREF_META[f].title} value={prefSummary(f, prefs[f])}
                  unset={prefs[f].state !== "answered"} locked={PREF_META[f].private} onPress={() => open(f)} testID={`profile-pref-${f}`} />
              )),
              // edited in onboarding (the activity tiles), so the tile opens it
              ...(acts ? [
                <Tile key="activities" icon="activity" label="Activities" unset={acts.state !== "answered"} onPress={onSetUp} testID="profile-pref-activities"
                  value={acts.state === "declined" ? "Prefer not to say" : acts.state === "answered"
                    ? ((acts.value ?? []) as string[]).map(actName).join(", ") || "None" : "Not set yet"} />,
              ] : []),
            ]).map((row, i) => <View key={i} style={s.gridRow}>{row}{row.length === 1 && <View style={{ flex: 1, flexBasis: 0 }} />}</View>)}
          </>
        )}
      </View>

      {!!prefs && (
        <View style={{ gap: spacing.md }}>
          <View style={s.head}>
            <Text style={s.headTitle}>Your availability</Text>
            <Pressable onPress={() => open("preferred_times")} hitSlop={8} testID="profile-pref-preferred_times"><Text style={s.link}>Edit</Text></Pressable>
          </View>
          <View style={s.week} testID="profile-week">
            <View style={s.weekHead}>
              <Text style={s.weekTitle}>Your usual week</Text>
              <Feather name="lock" size={12} color={colors.faint} />
            </View>
            <View style={{ flexDirection: "row", gap: 6 }}>
              {WEEK.map(([key, short], i) => (
                <View key={key} style={{ flex: 1, alignItems: "center", gap: 6 }}>
                  <Text style={[s.dayLbl, i >= 5 && { color: colors.brandPrimary }]}>{short}</Text>
                  {PARTS.map(([part, shade]) => (
                    <View key={part} style={[s.slot, { backgroundColor: timeSet.has(`${key}_${part}`) ? shade : "#F3E8DA" }]}
                      accessibilityLabel={`${key} ${part}${timeSet.has(`${key}_${part}`) ? ", usually free" : ""}`} />
                  ))}
                </View>
              ))}
            </View>
            <View style={s.legend}>
              {PARTS.map(([part, shade]) => (
                <View key={part} style={s.legendItem}><View style={[s.legendDot, { backgroundColor: shade }]} /><Text style={s.legendText}>{part[0].toUpperCase() + part.slice(1)}</Text></View>
              ))}
            </View>
            <Text style={s.weekNote}>
              {times?.state === "declined" ? "You'd rather not say. SeatAll goes by your calendar and the group."
                : times?.state === "unanswered" ? "Not set yet. Tap Edit to tell SeatAll when you're usually free."
                  : timeSet.size === 0 ? "Any time works for you."
                    : "Your usual times, only for you. A connected calendar tells SeatAll when you're actually busy."}
            </Text>
          </View>
        </View>
      )}

      <Sheet visible={!!editing} onClose={() => setEditing(null)} title={meta?.title} testID="profile-pref-sheet">
        {editing && meta && (
          <View style={{ gap: spacing.lg }}>
            <Body muted>{meta.ask}{meta.private ? " Only you see this." : ""}</Body>
            <PrefPicker field={editing} value={draft} onChange={setDraft} choices={choices} />
            {!!save.error && <Text style={s.err}>{save.error}</Text>}
            <View style={s.row}>
              <Button title="Save" icon="check" loading={save.busy} disabled={empty && !isList} testID="pref-save"
                onPress={() => finish(empty && isList ? "none" : "value")} />
              {isList && <Button title={meta.none} variant="secondary" disabled={save.busy} onPress={() => finish("none")} testID="pref-none" />}
              <Button title="Prefer not to say" variant="outline" disabled={save.busy} onPress={() => finish("decline")} testID="pref-decline" />
            </View>
          </View>
        )}
      </Sheet>
    </View>
  );
}

const useStyles = makeStyles((colors) => ({
  head: { flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" },
  headTitle: { fontFamily: fonts.display, fontSize: 26, color: colors.onSurface },
  link: { fontFamily: fonts.semibold, fontSize: 14, color: colors.brandPrimary },
  gridRow: { flexDirection: "row", gap: spacing.md },
  tile: { flex: 1, flexBasis: 0, minHeight: 120, padding: spacing.lg, borderRadius: radius.lg, backgroundColor: "#F6F3F2", borderWidth: 1, borderColor: "rgba(224,192,181,0.3)", gap: spacing.smd, justifyContent: "space-between" },
  tileHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" },
  tileIcon: { width: 36, height: 36, borderRadius: 10, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" },
  tileLabel: { fontFamily: fonts.regular, fontSize: 13, color: colors.muted },
  tileValue: { fontFamily: fonts.regular, fontSize: 16, lineHeight: 21, color: colors.onSurface, marginTop: 2 },
  week: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.md, shadowColor: "#000", shadowOpacity: 0.05, shadowRadius: 24, shadowOffset: { width: 0, height: 4 } },
  weekHead: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6 },
  weekTitle: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  dayLbl: { fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.6, color: colors.faint },
  slot: { width: "100%", height: 18, borderRadius: 6 },
  legend: { flexDirection: "row", justifyContent: "center", gap: spacing.lg },
  legendItem: { flexDirection: "row", alignItems: "center", gap: 5 },
  legendDot: { width: 10, height: 10, borderRadius: 3 },
  legendText: { fontFamily: fonts.regular, fontSize: 12, color: colors.muted },
  weekNote: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 19, color: colors.inkSoft },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  budget: { flexDirection: "row", gap: spacing.md, alignItems: "center", padding: spacing.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  budgetSign: { fontFamily: fonts.display, fontSize: 22, width: 56, color: colors.onSurface },
  budgetLabel: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  search: { flexDirection: "row", gap: spacing.sm, alignItems: "center", height: 46, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface },
}));
