// PrimaryButton (clay), SecondaryButton (peach), GhostButton (outline)

import React, { ReactNode } from "react";
import {
  Pressable,
  Text,
  StyleSheet,
  ViewStyle,
  GestureResponderEvent,
} from "react-native";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";

type Props = {
  children: ReactNode;
  icon?: ReactNode;
  onPress?: (e: GestureResponderEvent) => void;
  disabled?: boolean;
  fullWidth?: boolean;
  style?: ViewStyle;
};

export function PrimaryButton({ children, icon, onPress, disabled, fullWidth = true, style }: Props) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.base,
        styles.primary,
        fullWidth && { width: "100%" },
        pressed && styles.pressedPrimary,
        disabled && { opacity: 0.5 },
        style,
      ]}
    >
      {icon}
      <Text style={[styles.text, { color: "#fff" }]}>{children}</Text>
    </Pressable>
  );
}

export function SecondaryButton({ children, icon, onPress, disabled, fullWidth = true, style }: Props) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.base,
        styles.secondary,
        fullWidth && { width: "100%" },
        pressed && styles.pressedSecondary,
        disabled && { opacity: 0.5 },
        style,
      ]}
    >
      {icon}
      <Text style={[styles.text, { color: COLORS.clayInk }]}>{children}</Text>
    </Pressable>
  );
}

export function GhostButton({ children, icon, onPress, disabled, fullWidth = true, style }: Props) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.base,
        styles.ghost,
        fullWidth && { width: "100%" },
        pressed && { backgroundColor: COLORS.paperDeep },
        disabled && { opacity: 0.5 },
        style,
      ]}
    >
      {icon}
      <Text style={[styles.text, { color: COLORS.inkSoft, fontFamily: FONT.medium }]}>{children}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingVertical: 14,
    paddingHorizontal: 18,
    borderRadius: 14,
  },
  primary: {
    backgroundColor: COLORS.primary,
    shadowColor: COLORS.primary,
    shadowOpacity: 0.25,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 4 },
    elevation: 3,
  },
  pressedPrimary: { backgroundColor: COLORS.primaryDark },
  secondary: { backgroundColor: COLORS.peach },
  pressedSecondary: { backgroundColor: COLORS.peachDeep },
  ghost: {
    backgroundColor: "transparent",
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  text: {
    fontFamily: FONT.semibold,
    fontSize: 15,
    letterSpacing: -0.1,
  },
});
