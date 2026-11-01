// The five tabs: Home / Plans / Moods / Friends / Profile. Messages lives in the header.
import Feather from "@react-native-vector-icons/feather";
import { Tabs } from "expo-router";
import React from "react";

import { fonts, useTheme } from "../../src/constants/theme";

type IconName = React.ComponentProps<typeof Feather>["name"];
const icon = (name: IconName) => {
  const TabIcon = ({ color, size }: { color: any; size: number }) => <Feather name={name} size={size - 2} color={color} />;
  return TabIcon;
};

export default function TabsLayout() {
  const { colors } = useTheme();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.brandPrimary,
        tabBarInactiveTintColor: colors.faint,
        tabBarStyle: { backgroundColor: colors.paperDeep, borderTopColor: colors.hairSoft, height: 64 },
        tabBarItemStyle: { alignSelf: "center" },
        tabBarLabelStyle: { fontFamily: fonts.semibold, fontSize: 11 },
        sceneStyle: { backgroundColor: colors.surface },
      }}
    >
      <Tabs.Screen name="home" options={{ title: "Home", tabBarIcon: icon("home") }} />
      <Tabs.Screen name="plans" options={{ title: "Plans", tabBarIcon: icon("calendar") }} />
      <Tabs.Screen name="moods" options={{ title: "Moods", tabBarIcon: icon("image") }} />
      <Tabs.Screen name="friends" options={{ title: "Friends", tabBarIcon: icon("users") }} />
      <Tabs.Screen name="profile" options={{ title: "Profile", tabBarIcon: icon("user") }} />
    </Tabs>
  );
}
