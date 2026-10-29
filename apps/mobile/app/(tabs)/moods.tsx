// Mood boards come later (step B5); until then the tab says so plainly.
import { View } from "react-native";

import { EmptyState } from "../../src/components/ui";
import { useNav } from "../../src/navigation";

export default function Moods() {
  const nav = useNav();
  return (
    <View style={{ flex: 1, justifyContent: "center" }}>
      <EmptyState
        icon="image"
        title="Mood boards are coming"
        body="Soon you can pick a vibe and SeatAll finds places that match. For now, tell SeatAll the mood in a chat."
        action="Start a plan"
        onAction={() => nav.goToPlan()}
      />
    </View>
  );
}
