// Find friends, the optional step before sign-in (UX v2 / V2). Works without anyone signed in.
import { useRouter } from "expo-router";

import FindFriendsScreen from "../src/components/FindFriendsScreen";

export default function FindFriends() {
  const router = useRouter();
  return <FindFriendsScreen onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))} />;
}
