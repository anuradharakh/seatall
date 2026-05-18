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

export type Message = {
  id: string;
  sender: "user" | "agent";
  text: string;
};

export type Place = {
  place_id: string;
  name: string;
  rating?: number;
  price_level?: string;
  address?: string;
};