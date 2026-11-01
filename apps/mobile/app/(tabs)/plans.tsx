import MyPlansScreen from "../../src/components/MyPlansScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Plans() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <MyPlansScreen user={user} onOpenPlan={nav.openPlan} onStartPlan={() => nav.goToPlan()} />;
}
