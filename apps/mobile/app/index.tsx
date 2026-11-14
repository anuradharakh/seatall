// Landing: sign in with your email and password (S12).
import { Redirect, useRouter } from "expo-router";

import LoginScreen from "../src/components/LoginScreen";
import { useSession } from "../src/session";

export default function Landing() {
  const { users, user, ready, signIn } = useSession();
  const router = useRouter();
  if (ready && user) return <Redirect href="/home" />;
  return <LoginScreen users={users} onSignIn={async (email, password) => {
    const error = await signIn(email, password);
    if (!error) router.replace("/home");
    return error;
  }} />;
}
