// The little icon that says where an event came from: the source's logo when we have one (src/eventSources.ts LOGOS),
// otherwise a small badge in its colour with its mark.
import { Image } from "expo-image";
import React from "react";
import { Text, View } from "react-native";

import { fonts } from "../constants/theme";
import { EventSource, LOGOS, sourcesOf } from "../eventSources";

export function SourceIcon({ source, size = 16, ring }: { source: EventSource; size?: number; ring?: boolean }) {
  const logo = LOGOS[source.key];
  // `ring`: a white ring, for an icon over a photo; a logo on a light card gets a hairline so its white doesn't melt in
  const box = { width: size, height: size, borderRadius: size / 2, borderWidth: ring ? 1.5 : logo ? 1 : 0,
                borderColor: ring ? "#FFFFFF" : "rgba(0,0,0,0.12)" };
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={`Listed on ${source.name}`} testID={`event-source-${source.key}`}
      style={[box, { overflow: "hidden", alignItems: "center", justifyContent: "center", backgroundColor: logo ? "#FFFFFF" : source.color }]}>
      {logo ? <Image source={logo.file} contentFit={logo.fit === "fill" ? "cover" : "contain"}
                  style={logo.fit === "fill" ? { width: "100%", height: "100%" } : { width: "72%", height: "72%" }} />
        : <Text style={{ fontFamily: fonts.bold, color: "#FFFFFF", fontSize: size * (source.mark.length > 1 ? 0.42 : 0.56), lineHeight: size }}
            allowFontScaling={false}>{source.mark}</Text>}
    </View>
  );
}

/** Every known source of an event, side by side (nothing when none is known). */
export function SourceIcons({ event, size = 16, ring, gap = 3 }: {
  event: { sources?: string[] | null; listed_by?: string[] | null }; size?: number; ring?: boolean; gap?: number;
}) {
  const list = sourcesOf(event);
  if (!list.length) return null;
  return (
    <View style={{ flexDirection: "row", gap }} testID="event-sources">
      {list.map((src) => <SourceIcon key={src.key} source={src} size={size} ring={ring} />)}
    </View>
  );
}
