// Curated events (readiness plan C6): every group's picks of the next two weeks. Opened from Home's See all.
import CuratedScreen from "../src/components/CuratedScreen";
import { useNav } from "../src/navigation";
import { useSession } from "../src/session";

export default function Curated() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <CuratedScreen userId={user.user_id} firstName={user.name} onBack={() => nav.back()} onAsk={(text) => nav.goToPlan(text)} onGo={nav.openCuratedEvent} />;
}
