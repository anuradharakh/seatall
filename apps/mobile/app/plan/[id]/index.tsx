// A plan: time, place, guests, booking and actions.
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";

import PlanDetailScreen from "../../../src/components/PlanDetailScreen";
import { COLORS } from "../../../src/constants/colors";
import { useNav } from "../../../src/navigation";
import { useSession } from "../../../src/session";
import { PlanSummary } from "../../../src/types";

export default function Plan() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user, findPlan } = useSession();
  const nav = useNav();
  const [summary, setSummary] = useState<PlanSummary | null | "error" | undefined>(undefined);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => { if (id) findPlan(id).then(setSummary); }, [id, user?.user_id, attempt]);
  if (!user || !id) return null;
  if (summary === undefined) return <View style={{ padding: 24 }}><ActivityIndicator color={COLORS.primary} /></View>;
  if (summary === null) return <View style={{ padding: 24 }}><Text style={{ color: COLORS.muted }}>This plan isn't one of yours, or it no longer exists.</Text></View>;
  if (summary === "error") return (
    <View style={{ padding: 24, gap: 12 }}>
      <Text style={{ color: COLORS.muted }}>Couldn't load this plan. Check your connection and try again.</Text>
      <Pressable accessibilityRole="button" onPress={() => { setSummary(undefined); setAttempt((n) => n + 1); }}>
        <Text style={{ color: COLORS.primary, fontWeight: "600" }}>Try again</Text>
      </Pressable>
    </View>
  );
  return <PlanDetailScreen key={id} user={user} summary={summary} onBack={() => nav.back("/plans")} onOpenChat={nav.openPlanConversation}
    onSuggest={() => nav.openPlanStep(id, "change")} onSuggestStep={(step) => nav.openPlanStep(id, step)}
    onMoveTime={() => nav.openPlanStep(id, "time", { mode: "move" })}
    onInviteMore={() => nav.openPlanConversation(summary, "@SeatAll add ")}
    onSay={(text) => nav.openPlanConversation(summary, text)} onPlanAgain={nav.openPlanAgain} />;
}
