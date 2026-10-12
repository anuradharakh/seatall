import React, { useState } from "react";
import { Text, TextStyle, StyleProp } from "react-native";

import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { PlaceGalleryModal } from "./PlaceGallery";

/** The few Markdown bits the agent uses (**bold**, *italic*, "* " and "- " bullets) shown properly, not as symbols. */
export function toBlocks(text: string): string[] {
  return text.split("\n").map((line) => line.replace(/^(\s*)[*-]\s+/, "$1• "));
}

type Part = { text: string; bold?: boolean; italic?: boolean; cams?: { planId: string; optionId: string } };

export function inline(line: string): Part[] {
  const parts: Part[] = [];
  // **bold**, *italic*, or a camera link [name](seatall://cams/<plan>/<option>)
  const re = /\*\*(.+?)\*\*|(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])|\[([^\]]+)\]\(seatall:\/\/cams\/([\w-]+)\/([\w-]+)\)/g;
  let last = 0;
  for (let m = re.exec(line); m; m = re.exec(line)) {
    if (m.index > last) parts.push({ text: line.slice(last, m.index) });
    parts.push(m[3] !== undefined ? { text: m[3], cams: { planId: m[4], optionId: m[5] } }
      : m[1] !== undefined ? { text: m[1], bold: true } : { text: m[2], italic: true });
    last = m.index + m[0].length;
  }
  if (last < line.length) parts.push({ text: line.slice(last) });
  return parts;
}

/** `userId` makes camera links tappable: they open the place popup (Photos and Live now) for that venue. */
export default function RichText({ text, style, userId }: { text: string; style?: StyleProp<TextStyle>; userId?: string }) {
  const lines = toBlocks(text);
  const [open, setOpen] = useState<{ planId: string; optionId: string; name: string } | null>(null);
  return (
    <>
    <Text style={style}>
      {lines.map((line, i) => (
        <Text key={i}>
          {inline(line).map((p, j) => (
            <Text key={j} onPress={p.cams && userId ? () => setOpen({ ...p.cams!, name: p.text }) : undefined}
              style={p.cams ? { fontFamily: FONT.bold, fontWeight: "700", color: userId ? COLORS.primary : undefined, textDecorationLine: userId ? "underline" : "none" } : p.bold ? { fontFamily: FONT.bold, fontWeight: "700" } : p.italic ? { fontStyle: "italic" } : undefined}>
              {p.text}
            </Text>
          ))}
          {i < lines.length - 1 ? "\n" : ""}
        </Text>
      ))}
    </Text>
      {!!open && !!userId && (
        <PlaceGalleryModal userId={userId} planId={open.planId} optionId={open.optionId} name={open.name} initialTab="live" onClose={() => setOpen(null)} />
      )}
    </>
  );
}
