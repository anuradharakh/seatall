// "Create mood": pick pictures, then a vibe or two and a few words (UX refresh B5, the v2 look in V17).
import { useLocalSearchParams } from "expo-router";

import { MoodCreateScreen } from "../../src/components/MoodScreens";
import { useNav } from "../../src/navigation";

export default function MoodCreate() {
  const nav = useNav();
  const { picture } = useLocalSearchParams<{ picture?: string }>();
  return (
    <MoodCreateScreen initial={picture ? [picture] : []} onBack={() => nav.back("/moods")}
      onDone={(pictures, context, vibes) => nav.openMood({ pictures, context, vibes }, true)} />
  );
}
