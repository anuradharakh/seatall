import React, { useEffect, useState } from "react";
import { View, Text, Pressable, Image, Modal, ScrollView, StyleSheet, Linking } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { COLORS } from "../constants/colors";
import { FONT } from "../constants/typography";
import { PlaceGallery as Gallery, getGallery } from "../services/chatApi";

const dist = (m: number) => (m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1609).toFixed(1)} mi`);

/** A popup for one place: Google photos, and the live public street cameras around it (never the dining room). */
export function PlaceGalleryModal({ userId, planId, optionId, name, initialTab = "photos", onClose }: {
  userId: string; planId: string; optionId: string; name: string; initialTab?: "photos" | "live"; onClose: () => void;
}) {
  const [gallery, setGallery] = useState<Gallery | null>(null);
  const [tab, setTab] = useState<"photos" | "live">(initialTab);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getGallery(userId, planId, optionId).then((g) => {
      setGallery(g);
      if (initialTab === "photos" && !g.photos.length && g.cameras.length) setTab("live");
    }).catch((e) => setError(e.message || "Couldn't load this place."));
  }, [userId, planId, optionId]);

  const items = tab === "photos" ? gallery?.photos : gallery?.cameras;
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose}>
        <Pressable style={styles.sheet} onPress={() => {}}>
          <View style={styles.head}>
            <View style={{ flex: 1 }}>
              <Text style={styles.title} numberOfLines={1}>{gallery?.name || name}</Text>
              {!!gallery?.address && <Text style={styles.sub} numberOfLines={1}>{gallery.address}</Text>}
            </View>
            <Pressable onPress={onClose} style={styles.close}><Text style={styles.closeText}>Close</Text></Pressable>
          </View>
          <View style={styles.tabs}>
            {(["photos", "live"] as const).map((t) => (
              <Pressable key={t} onPress={() => setTab(t)} style={[styles.tab, tab === t && styles.tabOn]}>
                <Text style={[styles.tabText, tab === t && { color: "#fff" }]}>
                  {t === "photos" ? `Photos${gallery ? ` (${gallery.photos.length})` : ""}` : `Live now${gallery ? ` (${gallery.cameras.length})` : ""}`}
                </Text>
              </Pressable>
            ))}
          </View>
          <ScrollView style={{ maxHeight: 460 }} contentContainerStyle={{ gap: 12 }}>
            {!gallery && !error && <Text style={styles.sub}>Loading…</Text>}
            {!!error && <Text style={styles.err}>{error}</Text>}
            {!!gallery && !items?.length && (
              <Text style={styles.sub}>
                {tab === "photos" ? "No Google photos for this place." : "No public camera within 3 km of this place."}
              </Text>
            )}
            {items?.map((it) => (
              <View key={it.image_path} style={{ gap: 3 }}>
                <Image source={{ uri: `${API_BASE_URL}${it.image_path}` }} style={styles.img} resizeMode="cover" />
                {tab === "photos"
                  ? !!it.credit && <Text style={styles.meta}>Photo: {it.credit} (Google)</Text>
                  : <Text style={styles.meta}>{it.label} · {dist(it.distance_m || 0)} away · {it.age_min} min ago</Text>}
              </View>
            ))}
            {tab === "live" && !!items?.length && <Text style={styles.meta}>Public traffic cameras show the street, not the dining room.</Text>}
          </ScrollView>
          {!!gallery?.maps_url && (
            <Pressable onPress={() => Linking.openURL(gallery.maps_url!)} style={styles.link}><Text style={styles.linkText}>Open in Google Maps ↗</Text></Pressable>
          )}
        </Pressable>
      </Pressable>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: "rgba(20,10,5,0.55)", alignItems: "center", justifyContent: "center", padding: 16 },
  sheet: { width: "100%", maxWidth: 560, backgroundColor: COLORS.card, borderRadius: 20, padding: 16, gap: 12 },
  head: { flexDirection: "row", alignItems: "center", gap: 10 },
  title: { fontFamily: FONT.display, fontSize: 22, color: COLORS.text },
  sub: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.muted },
  err: { fontFamily: FONT.regular, fontSize: 13, color: COLORS.primary },
  close: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  closeText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.muted },
  tabs: { flexDirection: "row", gap: 8 },
  tab: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
  tabOn: { backgroundColor: COLORS.primary, borderColor: COLORS.primary },
  tabText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.muted },
  img: { width: "100%", height: 260, borderRadius: 14, backgroundColor: COLORS.border },
  meta: { fontFamily: FONT.regular, fontSize: 12, color: COLORS.muted },
  link: { alignSelf: "flex-start" },
  linkText: { fontFamily: FONT.semibold, fontSize: 13, color: COLORS.primary },
});
