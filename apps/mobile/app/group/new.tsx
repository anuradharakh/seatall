// Create group in three steps: name, friends, done (UX refresh step 11).
import { useLocalSearchParams } from "expo-router";

import { NewGroupScreen } from "../../src/components/FriendFlows";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function NewGroup() {
  const { user } = useSession();
  const nav = useNav();
  const params = useLocalSearchParams<{ with?: string; plan?: string; mood?: string }>();
  if (!user) return null;
  return <NewGroupScreen user={user} preselected={params.with ? params.with.split(",") : undefined} planText={params.plan} moodId={params.mood} onBack={() => nav.back("/friends")} onAddFriend={nav.openAddFriend} onOpenChat={nav.openNewGroupChat} />;
}
