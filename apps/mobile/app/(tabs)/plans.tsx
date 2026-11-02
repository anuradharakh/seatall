import MyPlansScreen from "../../src/components/MyPlansScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";
import { useStartPlan } from "../../src/startPlan";

export default function Plans() {
  const { user } = useSession();
  const nav = useNav();
  const startPlan = useStartPlan();
  if (!user) return null;
  return <MyPlansScreen user={user} onOpenPlan={nav.openPlan} onStartPlan={startPlan.open} />;
}
