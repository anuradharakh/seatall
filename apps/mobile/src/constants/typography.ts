// Loads the two Google fonts used in the design. Call useFontsReady() in App.tsx
// and gate render on it (or use SplashScreen.hideAsync after fonts load).

import {
  useFonts as useOnest,
  Onest_400Regular,
  Onest_500Medium,
  Onest_600SemiBold,
  Onest_700Bold,
} from "@expo-google-fonts/onest";
import {
  InstrumentSerif_400Regular,
  InstrumentSerif_400Regular_Italic,
} from "@expo-google-fonts/instrument-serif";

export const FONT = {
  // UI body / labels / buttons
  regular: "Onest_400Regular",
  medium: "Onest_500Medium",
  semibold: "Onest_600SemiBold",
  bold: "Onest_700Bold",
  // Display / serif accents
  display: "InstrumentSerif_400Regular",
  displayItalic: "InstrumentSerif_400Regular_Italic",
};

export const TYPE = {
  // Use these as starting points; override fontSize/lineHeight per context.
  display: {
    fontFamily: FONT.display,
    fontSize: 30,
    lineHeight: 33,
    letterSpacing: -0.4,
  },
  displayItalic: {
    fontFamily: FONT.displayItalic,
    fontSize: 30,
    lineHeight: 33,
    letterSpacing: -0.4,
  },
  h2: {
    fontFamily: FONT.semibold,
    fontSize: 22,
    lineHeight: 26,
    letterSpacing: -0.3,
  },
  body: {
    fontFamily: FONT.regular,
    fontSize: 15,
    lineHeight: 22,
    letterSpacing: -0.1,
  },
  bodyMedium: {
    fontFamily: FONT.medium,
    fontSize: 15,
    lineHeight: 22,
    letterSpacing: -0.1,
  },
  bodySemibold: {
    fontFamily: FONT.semibold,
    fontSize: 15,
    lineHeight: 22,
    letterSpacing: -0.1,
  },
  caption: {
    fontFamily: FONT.regular,
    fontSize: 12,
    lineHeight: 16,
  },
  // SECTION LABEL — uppercase, tracked
  kicker: {
    fontFamily: FONT.bold,
    fontSize: 11,
    lineHeight: 14,
    letterSpacing: 1.2,
    textTransform: "uppercase" as const,
  },
};

export function useFontsReady() {
  const [loaded] = useOnest({
    Onest_400Regular,
    Onest_500Medium,
    Onest_600SemiBold,
    Onest_700Bold,
    InstrumentSerif_400Regular,
    InstrumentSerif_400Regular_Italic,
  });
  return loaded;
}
