export const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];

export const DIETS: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Vegetarian and egg",
  nonveg: "Everything",
};

export const ALLERGENS: Record<string, string> = {
  dairy: "dairy",
  egg: "egg",
  gluten: "gluten",
  peanut: "peanuts",
  shellfish: "shellfish",
  soy: "soy",
  tree_nut: "tree nuts",
};

export function rupees(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
}
