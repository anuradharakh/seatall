// "Who's coming?" after a saved mood's "Find places" (M4): your private chat, a group's chat, or a new group, each opening
// with the mood's request typed in (a group's with @SeatAll in front, since it only answers when tagged). Never auto-sent.
import { useLocalSearchParams } from "expo-router";

import { MoodWhoScreen } from "../../src/components/MoodWho";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function MoodWho() {
  const { user } = useSession();
  const nav = useNav();
  const { request } = useLocalSearchParams<{ request?: string }>();
  if (!user || !request) return null;
  const tagged = `@SeatAll ${request}`;
  return (
    <MoodWhoScreen userId={user.user_id} onBack={() => nav.back("/moods")} onJustMe={() => nav.goToPlan(request)}
      onGroup={(g) => nav.openGroupWithText(g, tagged)} onNewGroup={() => nav.openNewGroup(undefined, tagged)} />
  );
}
