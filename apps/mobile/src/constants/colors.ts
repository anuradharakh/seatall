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

  // UX v2 (the design handoff's tokens, 2026-11-01)
  paperLight: "#FCF9F8", // ground of detail screens (tabs keep bg)
  soft: "#F6F3F2", // soft grey fill
  peachAlt: "#F3DFCE", // second peach fill
  borderCool: "#EAE7E7", // grey border on light screens
  primaryDeep: "#7E2800", // deepest rust (headlines on peach)
  inkDeep: "#1C1B1B",
  bodyWarm: "#58423A", // body text on detail screens
  mutedCool: "#78716C",
  faintCool: "#A8A29E",
  heroTop: "#241F1B", // dark hero gradient
  heroBottom: "#1C1512",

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
