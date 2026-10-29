import React from "react";
import { View, Text, Pressable, StyleSheet } from "react-native";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import {
  HomeIcon,
  CalendarIcon,
  FriendsIcon,
  ProfileIcon,
  ChatIcon,
} from "./Icons";

export type Tab = "home" | "plans" | "chats" | "friends" | "profile";

type Props = {
  activeTab: Tab;
  onChangeTab: (tab: Tab) => void;
};

const ITEMS: {
  id: Tab;
  label: string;
  Icon: (p: { color: string; size?: number; filled?: boolean }) => React.JSX.Element;
}[] = [
  { id: "home", label: "Home", Icon: HomeIcon },
  { id: "plans", label: "Plans", Icon: CalendarIcon },
  { id: "chats", label: "Chats", Icon: ChatIcon },
  { id: "friends", label: "Friends", Icon: FriendsIcon },
  { id: "profile", label: "Profile", Icon: ProfileIcon },
];

export default function BottomTabs({ activeTab, onChangeTab }: Props) {
  return (
    <View style={styles.bar}>
      {ITEMS.map((it) => {
        const isActive = it.id === activeTab;
        const color = isActive ? COLORS.primary : COLORS.faint;
        return (
          <Pressable
            key={it.id}
            style={styles.tab}
            onPress={() => onChangeTab(it.id)}
          >
            <View style={styles.icon}>
              <it.Icon color={color} size={22} filled={isActive} />
            </View>
            <Text
              style={[
                styles.label,
                {
                  color,
                  fontFamily: isActive ? FONT.semibold : FONT.medium,
                },
              ]}
            >
              {it.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    position: "absolute",
    left: 0,
    right: 0,
    bottom: 0,
    paddingTop: 8,
    paddingBottom: 28,
    backgroundColor: "#FFFDF9",
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: COLORS.border,
    flexDirection: "row",
    justifyContent: "space-around",
    zIndex: 10,
  },
  tab: {
    flex: 1,
    alignItems: "center",
    gap: 3,
    paddingVertical: 4,
  },
  icon: {
    width: 26,
    height: 26,
    alignItems: "center",
    justifyContent: "center",
  },
  label: {
    fontSize: 10.5,
    letterSpacing: 0.1,
  },
});
