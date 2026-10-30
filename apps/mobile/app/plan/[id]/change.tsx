// Suggest a change: a time, a place or something else (the organizer decides).
import { useLocalSearchParams } from "expo-router";

import { SuggestChangeScreen } from "../../../src/components/SuggestScreens";
import { useNav } from "../../../src/navigation";
import { useSession } from "../../../src/session";

export default function Change() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useSession();
  const nav = useNav();
  if (!user || !id) return null;
  return <SuggestChangeScreen user={user} planId={id} onBack={() => nav.back("/plans")} onPick={(step) => nav.openPlanStep(id, step)} />;
}
