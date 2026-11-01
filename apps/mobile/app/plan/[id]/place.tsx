// Suggest one of the plan's other options instead of the current place.
import { useLocalSearchParams } from "expo-router";

import { PlacePickerScreen } from "../../../src/components/SuggestScreens";
import { useNav } from "../../../src/navigation";
import { useSession } from "../../../src/session";

export default function Place() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useSession();
  const nav = useNav();
  if (!user || !id) return null;
  return <PlacePickerScreen user={user} planId={id} onBack={() => nav.back("/plans")} onDone={() => nav.backToPlan(id)} />;
}
