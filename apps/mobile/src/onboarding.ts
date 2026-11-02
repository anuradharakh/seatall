// The v2 onboarding's tiles and chips (the design handoff, screen 3) and what each one saves (UX v2 / V3).
// Cuisines save as cuisine words (cuisines_like); "avoid" chips as cuisines_dislike; activity tiles as the outing
// sheet's activity ids (activity_interests, B-V2), some tiles covering two activities. Pictures: assets/onboarding
// (Unsplash licence, CREDITS.md); `bg` shows while one loads.

export type Tile = { label: string; bg: string; source: number };

export const DIET_CHIPS = [
  ["Vegetarian", "vegetarian"], ["Vegan", "vegan"], ["Pescatarian", "pescatarian"], ["Gluten-free", "gluten_free"],
  ["Halal", "halal"], ["Kosher", "kosher"], ["Dairy-free", "dairy_free"],
] as const;

export const CUISINE_TILES: (Tile & { value: string })[] = [
  { label: "Italian", value: "Italian", bg: "#7a3b22", source: require("../assets/onboarding/italian.jpg") },
  { label: "Japanese", value: "Japanese", bg: "#2b3a4a", source: require("../assets/onboarding/japanese.jpg") },
  { label: "Mexican", value: "Mexican", bg: "#8a4a1c", source: require("../assets/onboarding/mexican.jpg") },
  { label: "Mediterranean", value: "Mediterranean", bg: "#3f5a3a", source: require("../assets/onboarding/mediterranean.jpg") },
  { label: "Indian", value: "Indian", bg: "#7a2a2a", source: require("../assets/onboarding/indian.jpg") },
  { label: "Thai", value: "Thai", bg: "#5a4a1c", source: require("../assets/onboarding/thai.jpg") },
  { label: "French", value: "French", bg: "#4a3a2e", source: require("../assets/onboarding/french.jpg") },
  { label: "Chinese", value: "Chinese", bg: "#6a2a1e", source: require("../assets/onboarding/chinese.jpg") },
  { label: "Korean", value: "Korean", bg: "#3a2a2a", source: require("../assets/onboarding/korean.jpg") },
  { label: "American", value: "American", bg: "#5a3a1e", source: require("../assets/onboarding/american.jpg") },
  { label: "Middle Eastern", value: "Middle Eastern", bg: "#5a4a2a", source: require("../assets/onboarding/middle-eastern.jpg") },
  { label: "Steakhouse", value: "Steakhouse", bg: "#3a2222", source: require("../assets/onboarding/steakhouse.jpg") },
  { label: "Plant-based", value: "Plant-Based", bg: "#2f4a2a", source: require("../assets/onboarding/plant-based.jpg") },
  { label: "Brunch spots", value: "Brunch", bg: "#6a5a3a", source: require("../assets/onboarding/brunch.jpg") },
];

// label shown, value saved ("Very spicy" is our "Spicy")
export const AVOID_CHIPS = [
  ["Seafood", "Seafood"], ["Fast food", "Fast Food"], ["Very spicy", "Spicy"], ["Steakhouse", "Steakhouse"],
  ["Street food", "Street Food"], ["Barbecue", "Barbecue"],
] as const;

export type LoveTile = Tile & { ids: string[] };
export const LOVE_GROUPS: { label: string; hint: string; tiles: LoveTile[] }[] = [
  { label: "Food & drinks", hint: "finds it, books the table", tiles: [
    { label: "Dinners out", ids: ["restaurant_meal"], bg: "#5a2e1e", source: require("../assets/onboarding/french.jpg") },
    { label: "Fine dining", ids: ["fine_dining_tasting_menu"], bg: "#3a2a22", source: require("../assets/onboarding/fine-dining.jpg") },
    { label: "Coffee & dessert", ids: ["quick_bite_cafe_dessert"], bg: "#6a5a3a", source: require("../assets/onboarding/coffee-dessert.jpg") },
    { label: "Bars & cocktails", ids: ["bar"], bg: "#2a1f1a", source: require("../assets/onboarding/bars.jpg") },
    { label: "Watch the game", ids: ["watch_party"], bg: "#1f2a3a", source: require("../assets/onboarding/watch-game.jpg") },
    { label: "Karaoke", ids: ["karaoke"], bg: "#3a1f3a", source: require("../assets/onboarding/karaoke.jpg") },
  ] },
  { label: "Things to do", hint: "finds the place, you walk in or book", tiles: [
    { label: "Bowling, arcades, escape rooms", ids: ["activity_venue"], bg: "#1f3a4a", source: require("../assets/onboarding/activity-venues.jpg") },
    { label: "Museums & galleries", ids: ["museum_gallery_exhibit"], bg: "#3a3a3a", source: require("../assets/onboarding/museums.jpg") },
    { label: "Movies", ids: ["movies"], bg: "#1a1a2a", source: require("../assets/onboarding/movies.jpg") },
    { label: "Parks & lakefront", ids: ["park_beach_lakefront"], bg: "#2f4a2a", source: require("../assets/onboarding/parks.jpg") },
    { label: "Markets & street fests", ids: ["market_street_festival"], bg: "#5a3a1e", source: require("../assets/onboarding/markets.jpg") },
    { label: "Spa & wellness", ids: ["spa_wellness"], bg: "#2a3a3a", source: require("../assets/onboarding/spa.jpg") },
    { label: "Play sports & classes", ids: ["play_sports", "fitness_dance_class"], bg: "#2a4a3a", source: require("../assets/onboarding/play-sports.jpg") },
    { label: "Seasonal events", ids: ["seasonal_event"], bg: "#4a2a1a", source: require("../assets/onboarding/seasonal.jpg") },
  ] },
  { label: "Ticketed nights", hint: "finds it, you buy the ticket", tiles: [
    { label: "Theater & comedy", ids: ["show_theater_comedy_drag_opera"], bg: "#5a1f2a", source: require("../assets/onboarding/theater.jpg") },
    { label: "Concerts & festivals", ids: ["concert_festival"], bg: "#2a1f3a", source: require("../assets/onboarding/concerts.jpg") },
    { label: "Live sports", ids: ["sports_event"], bg: "#1f3a2a", source: require("../assets/onboarding/live-sports.jpg") },
    { label: "Classes & workshops", ids: ["class_workshop"], bg: "#4a3a2a", source: require("../assets/onboarding/classes.jpg") },
  ] },
  { label: "At home", hint: "no venue, SeatAll just coordinates", tiles: [
    { label: "Game nights", ids: ["games_board_card_video"], bg: "#3a2a4a", source: require("../assets/onboarding/game-nights.jpg") },
    { label: "Dinner parties & potlucks", ids: ["host_cooks_dinner_party", "everyone_brings_cooks_potluck_bbq_cook_together"], bg: "#5a3a2a", source: require("../assets/moods/tapas-wine.jpg") },
    { label: "House parties", ids: ["house_party"], bg: "#4a1f2a", source: require("../assets/onboarding/house-parties.jpg") },
  ] },
];

export const GRID_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
export const GRID_PARTS = [["morning", "Morning"], ["afternoon", "Afternoon"], ["evening", "Evening"]] as const;
