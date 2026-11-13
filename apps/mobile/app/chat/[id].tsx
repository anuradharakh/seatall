// A group chat or a plan's shared chat.
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";

import GroupChatScreen from "../../src/components/GroupChatScreen";
import { useNav } from "../../src/navigation";
import { useSession } from "../../src/session";
import { MyGroup } from "../../src/types";

export default function Chat() {
  const { id, title, groupId, prefill, mood } = useLocalSearchParams<{ id: string; title?: string; groupId?: string; prefill?: string; mood?: string }>();
  const { user } = useSession();
  const nav = useNav();
  const [group, setGroup] = useState<MyGroup | undefined>();
  useEffect(() => { if (user) nav.findGroup(groupId).then(setGroup); }, [groupId, user?.user_id]);
  if (!user || !id) return null;
  return (
    <GroupChatScreen
      key={id}
      user={user}
      conversationId={id}
      title={group?.name || title || "Chat"}
      group={group}
      onBack={() => nav.back()}
      onOpenPlan={nav.openPlanId}
      initialText={prefill}
      moodId={mood}
      onSuggestChange={(planId) => nav.openPlanStep(planId, "change")}
      onOpenInfo={group ? () => nav.openGroupInfo(group.id) : undefined}
    />
  );
}
