// "Your mood": a new mood (?pictures=a,b&context=) or a saved one (?id=) (UX refresh B5).
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import { useCallback, useState } from "react";
import { ActivityIndicator, View } from "react-native";

import { MoodResultScreen } from "../../src/components/MoodScreens";
import { COLORS } from "../../src/constants/colors";
import { Mood } from "../../src/moods";
import { useNav } from "../../src/navigation";
import { getMyMoods } from "../../src/services/chatApi";
import { useSession } from "../../src/session";

export default function MoodResult() {
  const { id, pictures, context, vibes } = useLocalSearchParams<{ id?: string; pictures?: string; context?: string; vibes?: string }>();
  const { user } = useSession();
  const nav = useNav();
  const [saved, setSaved] = useState<Mood | null | undefined>(id ? undefined : null);
  // again each time the screen comes back into view: Edit pictures changes the mood on the way
  useFocusEffect(useCallback(() => {
    if (id && user) getMyMoods(user.user_id).then((ms) => setSaved(ms.find((m) => m.id === id) ?? null)).catch(() => setSaved(null));
  }, [id, user?.user_id]));
  if (!user) return null;
  if (saved === undefined) return <View style={{ padding: 24 }}><ActivityIndicator color={COLORS.primary} /></View>;
  return (
    <MoodResultScreen userId={user.user_id} pictures={id ? [] : (pictures ?? "").split(",").filter(Boolean)} context={context ?? ""}
      chosenVibes={(vibes ?? "").split(",").filter(Boolean)} saved={saved} onBack={() => nav.back("/moods")}
      onFindPlaces={(request) => nav.openMoodWho(request, saved?.id)} onSaved={nav.toMoods} onEditPictures={saved ? () => nav.openMoodEdit(saved.id) : undefined} />
  );
}
