// A friend's profile (UX v2 / V14): the groups you share and Start a plan.
import { useLocalSearchParams } from "expo-router";

import FriendProfileScreen from "../../src/components/FriendProfileScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function FriendProfile() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useSession();
  const nav = useNav();
  if (!user || !id) return null;
  return (
    <FriendProfileScreen user={user} friendId={id} onBack={() => nav.back("/friends")} onOpenGroup={nav.openGroup}
      onPlanWith={(f) => nav.goToPlan(`Let's plan something with @${f.handle}`)} onOpenPlan={nav.openPlanId} />
  );
}
