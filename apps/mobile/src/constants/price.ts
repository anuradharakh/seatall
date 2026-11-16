// Google Places price levels as the "$" signs people read. Places sends names like
// "PRICE_LEVEL_MODERATE"; older data may carry the number (0-4).
const SIGNS: Record<string, string> = {
  PRICE_LEVEL_FREE: "Free",
  PRICE_LEVEL_INEXPENSIVE: "$",
  PRICE_LEVEL_MODERATE: "$$",
  PRICE_LEVEL_EXPENSIVE: "$$$",
  PRICE_LEVEL_VERY_EXPENSIVE: "$$$$",
  "0": "Free",
  "1": "$",
  "2": "$$",
  "3": "$$$",
  "4": "$$$$",
};

/** "$$" for PRICE_LEVEL_MODERATE (or 2); `fallback` ("" = show nothing) when the venue has no known price. Google rarely
 *  prices activities (escape rooms, bowling), so a card leaves the price out rather than saying "Price n/a". */
export const priceLabel = (level: string | number | null | undefined, fallback = ""): string =>
  (level != null && SIGNS[String(level)]) || fallback;
