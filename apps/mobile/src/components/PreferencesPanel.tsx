import Feather from "@react-native-vector-icons/feather";
import { useFocusEffect } from "expo-router";
import React, { useCallback, useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";

import { fonts, makeStyles, radius, spacing, useTheme } from "../constants/theme";
import {
  AVOID, BUDGETS, CUISINES, NEIGHBORHOODS, PREF_FIELDS, PREF_META, PrefEntry, PrefField, Prefs, VIBES, choiceLabel, prefSummary,
} from "../prefs";
import { getMyPreferences, saveMyPreferences } from "../services/chatApi";
import { Body, Button, Caption, Card, Chip, SectionLabel, Sheet, Skeleton, useToast } from "./ui";

// The Profile's preference tiles (the prototype's look) on our own model (decision Q9): each tile says what you
// answered, "None", "Prefer not to say" or "Not set yet", and opens a sheet to change it. Saved through
// PUT /api/me/preferences, which keeps those states apart. Home area and usual times are private.

export type Choices = { dietary: string[]; preferred_times: string[] };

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

  return (
    <View style={{ gap: spacing.sm }}>
      <SectionLabel>Your preferences</SectionLabel>
      {loadError ? (
        <Card style={{ gap: spacing.sm, alignItems: "flex-start" }}>
          <Body muted>{loadError}</Body>
          <Button title="Try again" variant="secondary" small onPress={load} />
        </Card>
      ) : !prefs ? <Skeleton height={220} /> : (
        <>
          <View style={s.grid}>
            {PREF_FIELDS.map((f) => {
              const e = prefs[f];
              return (
                <Pressable key={f} testID={`profile-pref-${f}`} onPress={() => open(f)} style={({ pressed }) => [s.tile, pressed && { opacity: 0.85 }]}>
                  <View style={s.tileHead}>
                    <Feather name={PREF_META[f].icon} size={18} color={colors.brandPrimary} />
                    {PREF_META[f].private && <Feather name="lock" size={12} color={colors.faint} />}
                  </View>
                  <Caption style={{ marginTop: spacing.sm }}>{PREF_META[f].title}</Caption>
                  <Text style={[s.tileValue, e.state !== "answered" && { color: colors.muted, fontFamily: fonts.medium }]} numberOfLines={2}>
                    {prefSummary(f, e)}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          <Caption><Feather name="lock" size={11} color={colors.faint} /> Home area and usual times are only for you: SeatAll uses them without telling anyone.</Caption>
          {!!onSetUp && PREF_FIELDS.some((f) => prefs[f].state === "unanswered") && (
            <View style={{ alignSelf: "flex-start" }}>
              <Button title="Answer a few questions" icon="sliders" variant="secondary" small onPress={onSetUp} testID="profile-setup" />
            </View>
          )}
        </>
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
  grid: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  tile: { width: "47%", flexGrow: 1, minHeight: 104, padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.hairSoft },
  tileHead: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  tileValue: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface, marginTop: 2 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, alignItems: "center" },
  err: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.error },
  budget: { flexDirection: "row", gap: spacing.md, alignItems: "center", padding: spacing.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.hairSoft, backgroundColor: colors.surfaceSecondary },
  budgetSign: { fontFamily: fonts.display, fontSize: 22, width: 56, color: colors.onSurface },
  budgetLabel: { fontFamily: fonts.semibold, fontSize: 15, color: colors.onSurface },
  search: { flexDirection: "row", gap: spacing.sm, alignItems: "center", height: 46, paddingHorizontal: spacing.md, borderRadius: radius.pill, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border },
  searchInput: { flex: 1, fontFamily: fonts.regular, fontSize: 14, color: colors.onSurface },
}));
