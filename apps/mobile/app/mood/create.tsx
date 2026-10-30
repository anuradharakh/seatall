// "Setting the mood": pick pictures, add a few words (UX refresh B5).
import { MoodCreateScreen } from "../../src/components/MoodScreens";
import { useNav } from "../../src/navigation";

export default function MoodCreate() {
  const nav = useNav();
  return <MoodCreateScreen onBack={() => nav.back("/moods")} onDone={(pictures, context) => nav.openMood({ pictures, context }, true)} />;
}
