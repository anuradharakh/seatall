// Onboarding: a few questions about you, offered on Home and Profile, never forced (UX refresh B4b).
import OnboardingScreen from "../src/components/OnboardingScreen";
import { useNav } from "../src/navigation";
import { useSession } from "../src/session";

export default function Onboarding() {
  const { user } = useSession();
  const nav = useNav();
  if (!user) return null;
  return <OnboardingScreen userId={user.user_id} userName={user.name} onDone={() => nav.back("/home")} />;
}
