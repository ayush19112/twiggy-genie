// The shapes the backend sends. See backend/app/results.py and backend/app/genie/.

export type Profile = {
  city: string;
  address: string;
  diet: string;
  allergens: string[];
  budget: number | null;
};

export type Restrictions = {
  diet: string;
  allergens: string[];
  max_total: number | null;
  max_eta_minutes: number | null;
};

export type Item = { dish_id: string; name: string; price: number; quantity: number };

export type Cart = {
  status: string;
  message: string;
  active_restrictions: Restrictions;
  restaurant: { id: string; name: string; cuisine: string } | null;
  items: Item[];
  total: number;
  eta_minutes: number | null;
};

export type Preview = Omit<Cart, "message"> & {
  address: string;
  expires_at: string | null;
  warnings: string[];
  ask: "place" | "over_budget" | "first_yes" | "high_value";
  pending_id: string;
};

export type Order = {
  order_id: number;
  order_status: string;
  can_cancel: boolean;
  restaurant_name: string;
  address: string;
  items: Item[];
  total: number;
  eta_minutes: number;
  placed_at: string;
};

export type OrderResult = { status: string; message: string; order: Order | null };

export type ToolCall = { id: string; name: string; arguments: Record<string, unknown> };
export type ToolResult = {
  id: string;
  name: string;
  status: string;
  result: Record<string, unknown>;
};
export type TurnError = { code: string; message: string; retry_after: number | null };

// What the server streams during a turn.
export type TurnEvent =
  | { type: "text"; data: { text: string } }
  | { type: "tool_call"; data: ToolCall }
  | { type: "tool_result"; data: ToolResult }
  | { type: "cart"; data: Cart }
  | { type: "preview"; data: Preview }
  | { type: "order_status"; data: Order }
  | { type: "error"; data: TurnError }
  | { type: "done"; data: Record<string, unknown> };

export type SavedMessage = { role: "user" | "assistant"; text: string; events: TurnEvent[] };

export type SavedChat = {
  chat_id: number;
  messages: SavedMessage[];
  pending: { pending_id: string; ask: string } | null;
};

// One entry in the chat on screen. "status" is a line about an order, written by the page.
export type Message = Omit<SavedMessage, "role"> & {
  id: number;
  role: "user" | "assistant" | "status";
};
