// Every group chat, plan chat and past 1:1 SeatAll chat (the header's Messages icon).
import MessagesScreen from "../src/components/MessagesScreen";
import { useNav } from "../src/navigation";
import { useSession } from "../src/session";

export default function Messages() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <MessagesScreen user={user} onOpen={nav.openFromHub} onNewChat={() => nav.goToPlan()} onBack={() => nav.back()} />;
}
