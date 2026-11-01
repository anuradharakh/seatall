// The design kit's theme, on our own palette.
// Every colour comes from COLORS, so there is one palette: the kit's names are aliases.
// A plain key is a background and its `on` partner is the text on it.
//   const useStyles = makeStyles((c) => ({ card: { backgroundColor: c.surfaceSecondary } }));

import { useMemo } from "react";
import { ImageStyle, StyleSheet, TextStyle, ViewStyle } from "react-native";

import { COLORS } from "./colors";
import { FONT } from "./typography";

const light = {
  surface: COLORS.bg, // cream paper
  onSurface: COLORS.text,
  surfaceSecondary: COLORS.card, // cards, sheets, rows
  onSurfaceSecondary: COLORS.text,
  surfaceTertiary: COLORS.peach, // chip fill
  onSurfaceTertiary: COLORS.primary,
  surfaceInverse: COLORS.text, // espresso photo cards
  onSurfaceInverse: "#FFFFFF",
  muted: COLORS.muted,

  brand: COLORS.primary,
  onBrand: "#FFFFFF",
  brandPrimary: COLORS.primary,
  onBrandPrimary: "#FFFFFF",
  brandSecondary: COLORS.primaryDark,
  onBrandSecondary: "#FFFFFF",
  brandTertiary: COLORS.sand,
  onBrandTertiary: COLORS.text,

  success: COLORS.good,
  onSuccess: "#FFFFFF",
  successSoft: COLORS.goodSoft,
  warning: COLORS.amber,
  onWarning: "#FFFFFF",
  warningSoft: COLORS.amberSoft,
  error: COLORS.primary,
  onError: "#FFFFFF",
  info: COLORS.sand,
  onInfo: COLORS.text,

  border: COLORS.border,
  borderStrong: COLORS.muted,
  divider: COLORS.border,

  paperDeep: COLORS.paperDeep,
  peachDeep: COLORS.peachDeep,
  inkSoft: COLORS.inkSoft,
  faint: COLORS.faint,
  clayInk: COLORS.clayInk,
  hairSoft: COLORS.hairSoft,
  scrim: "rgba(20,12,8,0.55)",
  overlay: "rgba(36,31,27,0.45)",

  avatar_clay: COLORS.avatarClay.bg,
  avatar_clay_fg: COLORS.avatarClay.fg,
  avatar_peach: COLORS.avatarPeach.bg,
  avatar_peach_fg: COLORS.avatarPeach.fg,
  avatar_sand: COLORS.avatarSand.bg,
  avatar_sand_fg: COLORS.avatarSand.fg,
  avatar_olive: COLORS.avatarOlive.bg,
  avatar_olive_fg: COLORS.avatarOlive.fg,
  avatar_sky: COLORS.avatarSky.bg,
  avatar_sky_fg: COLORS.avatarSky.fg,
  avatar_rose: COLORS.avatarRose.bg,
  avatar_rose_fg: COLORS.avatarRose.fg,
};

export type ThemeColors = typeof light;

export const spacing = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, "2xl": 32, "3xl": 48 } as const;
export const radius = { sm: 6, md: 12, lg: 20, pill: 999 } as const;
// The kit's font names, pointing at the fonts we load (useFontsReady in typography.ts).
export const fonts = {
  regular: FONT.regular,
  medium: FONT.medium,
  semibold: FONT.semibold,
  bold: FONT.bold,
  display: FONT.display,
  displayItalic: FONT.displayItalic,
} as const;

// Light only, as today. A dark theme would be a second object here.
export function useTheme(): { colors: ThemeColors } {
  return { colors: light };
}

// A style sheet built from the theme colours, made once.
type NamedStyles = { [name: string]: ViewStyle | TextStyle | ImageStyle };

export function makeStyles<T extends NamedStyles>(factory: (colors: ThemeColors) => T): () => T {
  return function useStyles(): T {
    const { colors } = useTheme();
    return useMemo(() => StyleSheet.create(factory(colors)), [colors]);
  };
}
