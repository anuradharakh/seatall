import FriendsScreen from "../../src/components/FriendsScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Friends() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <FriendsScreen user={user} onOpenGroup={nav.openGroup} />;
}
