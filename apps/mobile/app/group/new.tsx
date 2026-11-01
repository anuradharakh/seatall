// Create group in three steps: name, friends, done (UX refresh step 11).
import { NewGroupScreen } from "../../src/components/FriendFlows";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function NewGroup() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <NewGroupScreen user={user} onBack={() => nav.back("/friends")} onOpenChat={nav.openNewGroupChat} />;
}
