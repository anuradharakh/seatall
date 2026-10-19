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
                "places.currentOpeningHours",
                "places.servesVegetarianFood",
                "places.dineIn",
                "places.reservable",
                "places.outdoorSeating",   # S24e: an outdoor table is exposed to the weather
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
            results.append({
                "place_id": p.get("id"),
                "name": p.get("displayName", {}).get("text"),
                "address": p.get("formattedAddress"),
                "rating": p.get("rating"),
                "review_count": p.get("userRatingCount"),
                "type": p.get("primaryType"),
                "price_level": p.get("priceLevel"),
                "business_status": p.get("businessStatus"),
                "open_now": p.get("currentOpeningHours", {}).get("openNow"),
                "vegetarian": p.get("servesVegetarianFood"),
                "dine_in": p.get("dineIn"),
                "reservable": p.get("reservable"),
                "outdoor_seating": p.get("outdoorSeating"),
                "maps_url": p.get("googleMapsUri"),
                "lat": p.get("location", {}).get("latitude"),
                "lng": p.get("location", {}).get("longitude"),
            })

        return results