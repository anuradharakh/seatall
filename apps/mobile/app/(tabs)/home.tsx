import { useRouter } from "expo-router";

import HomeScreen from "../../src/components/HomeScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";
import { useStartPlan } from "../../src/startPlan";

export default function Home() {
  const { user } = useSession();
  const nav = useNav();
  const router = useRouter();
  const startPlan = useStartPlan();
  if (!user) return null;
  return (
    <HomeScreen
      userId={user.user_id}
      userName={user.name}
      onStartChat={nav.goToPlan}
      onOpenPlan={nav.openPlan}
      onViewAll={() => router.navigate("/plans")}
      onSetUpPrefs={nav.openOnboarding}
      onStartPlan={startPlan.open}
      onOpenCurated={() => router.push("/curated")}
      onGoToEvent={nav.openCuratedEvent}
      onPlanInGroup={(n) => n.conversation_id && router.push({ pathname: "/chat/[id]",
        params: { id: n.conversation_id, title: n.group_name, groupId: n.group_id, prefill: "@SeatAll " } })}
    />
  );
}
