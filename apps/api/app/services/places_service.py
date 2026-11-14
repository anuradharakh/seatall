import os
import requests


class PlacesService:
    def __init__(self):
        self.api_key = os.getenv("GOOGLE_PLACES_API_KEY")

    def search_restaurants(self, query: str, city: str = "Chicago", max_results: int = 5):
        url = "https://places.googleapis.com/v1/places:searchText"

        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": ",".join([
                "places.id",
                "places.displayName",
                "places.formattedAddress",
                "places.location",
                "places.rating",
                "places.userRatingCount",
                "places.primaryType",
                "places.priceLevel",
                "places.businessStatus",
                "places.googleMapsUri",
                "places.servesVegetarianFood",
                "places.dineIn",
                "places.outdoorSeating",   # S24e: an outdoor table is exposed to the weather
                "places.servesBrunch",     # the demo booking service gives brunch and lunch
                "places.servesLunch",      # seatings only where they're served
            ]),
        }

        payload = {
            # The query already carries the venue type (bars, restaurants, cafes…),
            # so we don't force "restaurants" here.
            "textQuery": f"{query} in {city}",
            "maxResultCount": max_results,
        }

        response = requests.post(url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()

        return self.normalize(response.json().get("places", []))

    def normalize(self, places):
        results = []

        for p in places:
            # No `open_now` (true only at search time, not at the outing) and no `reservable` (Google's flag, not a
            # checked table): the model read both as facts about the plan (design audit 2026-10-24, rule 1 in docs/AGENT_DESIGN.md).
            results.append({
                "place_id": p.get("id"),
                "name": p.get("displayName", {}).get("text"),
                "address": p.get("formattedAddress"),
                "rating": p.get("rating"),
                "review_count": p.get("userRatingCount"),
                "type": p.get("primaryType"),
                "price_level": p.get("priceLevel"),
                "business_status": p.get("businessStatus"),
                "vegetarian": p.get("servesVegetarianFood"),
                "dine_in": p.get("dineIn"),
                "outdoor_seating": p.get("outdoorSeating"),
                "serves_brunch": p.get("servesBrunch"),
                "serves_lunch": p.get("servesLunch"),
                "maps_url": p.get("googleMapsUri"),
                "lat": p.get("location", {}).get("latitude"),
                "lng": p.get("location", {}).get("longitude"),
            })

        return results