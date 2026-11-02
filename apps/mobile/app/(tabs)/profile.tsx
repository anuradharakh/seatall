import { useRouter } from "expo-router";

import ProfileScreen from "../../src/components/ProfileScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function Profile() {
  const { user, signOut } = useSession();
  const nav = useNav();
  const router = useRouter();
  if (!user) return null;
  const leave = () => { signOut(); router.replace("/"); };
  return <ProfileScreen user={user} onSwitchAccount={leave} onLogout={leave} onOpenPlan={nav.openPlan} onSetUpPrefs={nav.openOnboarding}
    onOpenMoods={() => router.navigate("/moods")} onOpenMood={(m) => nav.openMood({ id: m.id })} />;
}
