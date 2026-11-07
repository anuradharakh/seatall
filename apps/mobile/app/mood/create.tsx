// "Setting the mood": pick pictures, then a few words (UX refresh B5). The result is pushed on top, so Back from it
// returns to the picks. With ?edit=<id> it changes a saved mood's pictures instead (its words stay) and goes back to it.
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";

import { MoodCreateScreen } from "../../src/components/MoodScreens";
import { COLORS } from "../../src/constants/colors";
import { Mood, vibesOf } from "../../src/moods";
import { useNav } from "../../src/navigation";
import { getMyMoods, updateMood } from "../../src/services/chatApi";
import { useSession } from "../../src/session";

export default function MoodCreate() {
  const nav = useNav();
  const { user } = useSession();
  const { picture, edit } = useLocalSearchParams<{ picture?: string; edit?: string }>();
  const [mood, setMood] = useState<Mood | null | undefined>(edit ? undefined : null);
  useEffect(() => {
    if (edit && user) getMyMoods(user.user_id).then((ms) => setMood(ms.find((m) => m.id === edit) ?? null)).catch(() => setMood(null));
  }, [edit, user?.user_id]);
  if (!user) return null;
  if (edit && mood === undefined) return <View style={{ padding: 24 }}><ActivityIndicator color={COLORS.primary} /></View>;
  if (edit && mood) {
    return (
      <MoodCreateScreen editing initial={mood.pictures} onBack={() => nav.back("/moods")}
        onDone={async (pictures) => {
          await updateMood(user.user_id, mood.id, { title: mood.title, pictures, vibes: vibesOf(pictures), context: mood.context });
          nav.back("/moods");
        }} />
    );
  }
  return (
    <MoodCreateScreen initial={picture ? [picture] : []} onBack={() => nav.back("/moods")}
      onDone={(pictures, context, vibes) => nav.openMood({ pictures, context, vibes })} />
  );
}
