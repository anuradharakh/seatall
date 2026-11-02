// Every group chat, plan chat and past 1:1 SeatAll chat (the header's Messages icon). New chat = "Who's this plan with?".
import MessagesScreen from "../src/components/MessagesScreen";
import { useNav } from "../src/navigation";
import { useSession } from "../src/session";
import { useStartPlan } from "../src/startPlan";

export default function Messages() {
  const { user } = useSession();
  const nav = useNav();
  const startPlan = useStartPlan();
  if (!user) return null;
  return <MessagesScreen user={user} onOpen={nav.openFromHub} onNewChat={startPlan.open} onBack={() => nav.back()} />;
}
