// A venue's photo (UX refresh B3), laid over whatever the card already shows: the dark name tile or the calm cover.
// The server finds the place's first Google photo by its place id (/api/places/photo); with no photo, no id or an
// error, nothing is drawn and the card looks as it did. `shade` darkens the bottom so white text on it stays readable.

import { Image } from "expo-image";
import { LinearGradient } from "expo-linear-gradient";
import React, { useState } from "react";
import { StyleSheet, View } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { useSession } from "../session";

// The photo route needs a sign-in; the browser sends the session cookie with the image request (the argument is kept for the callers).
export function venuePhotoUrl(_userId: string, placeId: string, width = 600) {
  return `${API_BASE_URL}/api/places/photo?${new URLSearchParams({ place_id: placeId, w: String(width) })}`;
}

export function VenuePhoto({ placeId, width = 600, shade }: { placeId?: string | null; width?: number; shade?: boolean }) {
  const { user } = useSession();
  const [failed, setFailed] = useState<string | null>(null);
  if (!placeId || !user || failed === placeId) return null;
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      <Image source={{ uri: venuePhotoUrl(user.user_id, placeId, width) }} style={StyleSheet.absoluteFill}
        contentFit="cover" transition={150} onError={() => setFailed(placeId)} accessibilityIgnoresInvertColors />
      {shade && (
        <LinearGradient colors={["rgba(20,12,8,0.05)", "rgba(20,12,8,0.78)"]} style={StyleSheet.absoluteFill} />
      )}
    </View>
  );
}
