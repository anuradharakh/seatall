// Group info (UX v2 / V16): members, the open plan, add / make admin / leave. Opened from a group chat's title.
import { useLocalSearchParams, useRouter } from "expo-router";

import GroupInfoScreen from "../../src/components/GroupInfoScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";

export default function GroupInfo() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useSession();
  const nav = useNav();
  const router = useRouter();
  if (!user || !id) return null;
  return (
    <GroupInfoScreen user={user} groupId={id} onBack={() => nav.back("/friends")} onOpenPlan={nav.openPlan} onOpenFriend={nav.openFriend}
      onOpenChat={(g, prefill) => g.conversation_id && router.push({ pathname: "/chat/[id]",
        params: { id: g.conversation_id, title: g.name, groupId: g.id, ...(prefill ? { prefill } : {}) } })}
      onLeft={() => router.dismissTo("/friends")} />
  );
}
