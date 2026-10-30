// Pick a time with free counts: a suggestion, or (?mode=move) the organizer moving the plan.
import { useLocalSearchParams } from "expo-router";

import { TimePickerScreen } from "../../../src/components/SuggestScreens";
import { useNav } from "../../../src/navigation";
import { useSession } from "../../../src/session";

export default function Time() {
  const { id, mode } = useLocalSearchParams<{ id: string; mode?: string }>();
  const { user } = useSession();
  const nav = useNav();
  if (!user || !id) return null;
  return <TimePickerScreen user={user} planId={id} mode={mode === "move" ? "move" : "suggest"} onBack={() => nav.back("/plans")} onDone={() => nav.backToPlan(id)} />;
}
