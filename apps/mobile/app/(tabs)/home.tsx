import { useRouter } from "expo-router";

import HomeScreen from "../../src/components/HomeScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Home() {
  const { user } = useSession();
  const nav = useNav();
  const router = useRouter();
  if (!user) return null;
  return (
    <HomeScreen
      userId={user.user_id}
      userName={user.name}
      onStartChat={nav.goToPlan}
      onOpenPlan={nav.openPlan}
      onViewAll={() => router.navigate("/plans")}
      onSetUpPrefs={nav.openOnboarding}
    />
  );
}
