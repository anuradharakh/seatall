// Landing: pick who you are (a stand-in for login until S12).
import { Redirect, useRouter } from "expo-router";

import UserSelectScreen from "../src/components/UserSelectScreen";
import { useSession } from "../src/session";

export default function Landing() {
  const { users, user, ready, signIn } = useSession();
  const router = useRouter();
  if (ready && user) return <Redirect href="/home" />;
  return <UserSelectScreen users={users} onSelectUser={(u) => { signIn(u); router.replace("/home"); }} onFindFriends={() => router.push("/find-friends")} />;
}
