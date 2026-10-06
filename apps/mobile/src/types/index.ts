export type User = {
  user_id: string;
  name: string;
  email?: string;
  member_type: string;
  preferences?: {
    cuisines?: string[];
    dietary?: string[];
    budget_per_person?: number;
    vibe?: string[];
    avoid?: string[];
    max_distance_miles?: number;
  };
};

export type GroupMember = {
  user_id: string;
  name: string;
  role?: "owner" | "admin" | "member";
};

export type Group = {
  group_id: string;
  name: string;
  type?: "friends" | "recurring" | "one_off";
  aliases?: string[];
  recurring?: { day: string; time: string; frequency: string } | null;
  chat_id?: string;
  my_role?: "owner" | "admin" | "member";
  member_ids: string[];
  member_count: number;
  members: GroupMember[];
  pending_ids?: string[];
};

export type Message = {
  id: string;
  sender: "user" | "agent";
  text: string;
};

export type Reservation = {
  status: "reservable" | "walk_in_only" | "unknown";
  for_date?: string;
  for_time?: string;
  party_size?: number;
  opentable_search_url?: string;
  note?: string;
  live_checked?: boolean;
};

export type Place = {
  place_id: string;
  name: string;
  rating?: number;
  price_level?: string;
  address?: string;
  group_match_score?: number;
  maps_url?: string;
  reservation?: Reservation;
};