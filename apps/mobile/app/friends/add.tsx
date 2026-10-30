// Find friends by @handle or exact email (UX refresh step 11).
import { AddFriendScreen } from "../../src/components/FriendFlows";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function AddFriend() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <AddFriendScreen user={user} onBack={() => nav.back("/friends")} />;
}
