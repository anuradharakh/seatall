export const COLORS = {
  // Existing (do not break)
  bg: "#FAF3EA",
  card: "#FFFFFF",
  cream: "#F1DEC4",
  primary: "#B33405",
  primaryDark: "#8F2803",
  text: "#241F1B",
  muted: "#7A6D63",
  border: "#E8D5C1",

  // New — added for the redesign
  paperDeep: "#FFF9F2", // raised panel
  peach: "#F8E3D2", // soft solid chip fill
  peachDeep: "#F1C6A8",
  sand: "#EBDDC4",
  inkSoft: "#3F362E", // softer than text, harder than muted
  faint: "#B8A99B", // captions, inactive icons
  clayInk: "#5A1A04", // text-on-peach
  hairSoft: "#F0E1CB", // softer border for dividers

  // Status
  good: "#2F7A4D",
  goodSoft: "#DDECE0",
  amber: "#A36218",
  amberSoft: "#F4E1C0",

  // Avatar tones
  avatarClay: { bg: "#F2D7C5", fg: "#5A1A04" },
  avatarPeach: { bg: "#F6CBB1", fg: "#5A1A04" },
  avatarSand: { bg: "#E5D3B5", fg: "#5A4220" },
  avatarOlive: { bg: "#D6DCC2", fg: "#3F4A2A" },
  avatarSky: { bg: "#C9D9E5", fg: "#22394A" },
  avatarRose: { bg: "#EDC6C6", fg: "#5A2828" },
};

export type AvatarTone = "clay" | "peach" | "sand" | "olive" | "sky" | "rose";
