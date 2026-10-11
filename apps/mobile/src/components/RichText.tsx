import React from "react";
import { Text, TextStyle, StyleProp } from "react-native";

import { FONT } from "../constants/typography";

/** The few Markdown bits the agent uses (**bold**, *italic*, "* " and "- " bullets) shown properly, not as symbols. */
export function toBlocks(text: string): string[] {
  return text.split("\n").map((line) => line.replace(/^(\s*)[*-]\s+/, "$1• "));
}

export function inline(line: string): { text: string; bold?: boolean; italic?: boolean }[] {
  const parts: { text: string; bold?: boolean; italic?: boolean }[] = [];
  const re = /\*\*(.+?)\*\*|(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])/g;
  let last = 0;
  for (let m = re.exec(line); m; m = re.exec(line)) {
    if (m.index > last) parts.push({ text: line.slice(last, m.index) });
    parts.push(m[1] !== undefined ? { text: m[1], bold: true } : { text: m[2], italic: true });
    last = m.index + m[0].length;
  }
  if (last < line.length) parts.push({ text: line.slice(last) });
  return parts;
}

export default function RichText({ text, style }: { text: string; style?: StyleProp<TextStyle> }) {
  const lines = toBlocks(text);
  return (
    <Text style={style}>
      {lines.map((line, i) => (
        <Text key={i}>
          {inline(line).map((p, j) => (
            <Text key={j} style={p.bold ? { fontFamily: FONT.bold, fontWeight: "700" } : p.italic ? { fontStyle: "italic" } : undefined}>
              {p.text}
            </Text>
          ))}
          {i < lines.length - 1 ? "\n" : ""}
        </Text>
      ))}
    </Text>
  );
}
