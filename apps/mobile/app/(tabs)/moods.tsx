// Mood boards: your saved moods, and a new one (UX refresh B5).
import { MoodsScreen } from "../../src/components/MoodScreens";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Moods() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <MoodsScreen userId={user.user_id} onNew={(picture) => nav.openMoodCreate(picture)} onOpen={(m) => nav.openMood({ id: m.id })} />;
}
