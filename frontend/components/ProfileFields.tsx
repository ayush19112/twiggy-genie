import { ALLERGENS, CITIES, DIETS } from "@/lib/format";
import type { Profile } from "@/lib/types";

/** The fields that sign up and profile share. The browser holds the values until submit. */
export function ProfileFields({ profile }: { profile?: Profile }) {
  return (
    <>
      <label>
        City
        <select name="city" defaultValue={profile?.city ?? CITIES[0]}>
          {CITIES.map((city) => (
            <option key={city}>{city}</option>
          ))}
        </select>
      </label>
      <label>
        Delivery address
        <input
          name="address"
          required
          maxLength={300}
          autoComplete="street-address"
          defaultValue={profile?.address}
        />
      </label>
      <fieldset>
        <legend>What do you eat?</legend>
        {Object.entries(DIETS).map(([value, label]) => (
          <label className="choice" key={value}>
            <input
              type="radio"
              name="diet"
              value={value}
              required
              defaultChecked={profile?.diet === value}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Allergies</legend>
        {Object.entries(ALLERGENS).map(([value, label]) => (
          <label className="choice" key={value}>
            <input
              type="checkbox"
              name="allergens"
              value={value}
              defaultChecked={profile?.allergens.includes(value)}
            />
            {label}
          </label>
        ))}
        <p className="hint">Dishes with these are never added. We cannot check any other food.</p>
      </fieldset>
      <label>
        Most you want to pay for one order, in rupees (optional)
        <input
          name="budget"
          type="number"
          min={1}
          max={1000000}
          defaultValue={profile?.budget ?? ""}
        />
      </label>
    </>
  );
}

export function readProfile(form: FormData): Profile {
  return {
    city: String(form.get("city")),
    address: String(form.get("address")),
    diet: String(form.get("diet")),
    allergens: form.getAll("allergens").map(String),
    budget: Number(form.get("budget")) || null,
  };
}
