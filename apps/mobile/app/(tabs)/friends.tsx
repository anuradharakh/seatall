import FriendsScreen from "../../src/components/FriendsScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Friends() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return (
    <FriendsScreen user={user} onOpenGroup={nav.openGroup} onAddFriend={nav.openAddFriend} onNewGroup={nav.openNewGroup}
      onMessages={nav.openMessages} onOpenFriend={(f) => nav.openFriend(f.id)} onPlanWith={(f) => nav.goToPlan(`Let's plan something with @${f.handle}`)} />
  );
}
