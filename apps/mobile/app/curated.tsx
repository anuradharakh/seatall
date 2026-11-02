// Curated events (UX v2 / V6): how they will work, coming soon. Opened from Home's curated discovery card.
import CuratedScreen from "../src/components/CuratedScreen";
import { useNav } from "../src/navigation";
import { useSession } from "../src/session";

export default function Curated() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <CuratedScreen firstName={user.name} onBack={() => nav.back()} onAsk={(text) => nav.goToPlan(text)} />;
}
