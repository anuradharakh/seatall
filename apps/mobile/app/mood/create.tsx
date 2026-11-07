// "Setting the mood": pick pictures, then a few words (UX refresh B5). The result is pushed on top, so Back from it returns to the picks.
import { useLocalSearchParams } from "expo-router";

import { MoodCreateScreen } from "../../src/components/MoodScreens";
import { useNav } from "../../src/navigation";

export default function MoodCreate() {
  const nav = useNav();
  const { picture } = useLocalSearchParams<{ picture?: string }>();
  return (
    <MoodCreateScreen initial={picture ? [picture] : []} onBack={() => nav.back("/moods")}
      onDone={(pictures, context, vibes) => nav.openMood({ pictures, context, vibes })} />
  );
}
