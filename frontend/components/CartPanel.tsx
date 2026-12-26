"use client";

import { useState } from "react";
import { ALLERGENS, DIETS, rupees } from "@/lib/format";
import type { Cart, Profile, Restrictions } from "@/lib/types";
import { Bill } from "./Bill";

/** On a phone the panel is folded to one line; on a wide screen CSS always shows it all. */
export function CartPanel(props: {
  cart: Cart;
  profile: Profile;
  busy: boolean;
  onClear: () => Promise<void>;
}) {
  const { cart, profile } = props;
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const count = cart.items.reduce((sum, item) => sum + item.quantity, 0);

  async function clear() {
    setError("");
    try {
      await props.onClear();
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  return (
    <section className={open ? "cart open" : "cart"} aria-label="Cart">
      <h2>
        Cart
        <button className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
          {count ? `${count} for ${rupees(cart.total)}` : "Empty"}, {open ? "hide" : "show"}
        </button>
      </h2>
      <div className="cart-body">
        {cart.items.length ? (
          <>
            <p>
              <strong>{cart.restaurant?.name}</strong>, about {cart.eta_minutes} minutes
            </p>
            <Bill items={cart.items} total={cart.total} />
          </>
        ) : (
          <p>Nothing here yet. Tell Genie what you want to eat.</p>
        )}
        <h3>Rules for this order</h3>
        <Rules active={cart.active_restrictions} profile={profile} />
        {hasExtraRules(cart.active_restrictions, profile) && (
          <button className="button quiet" onClick={clear} disabled={props.busy}>
            Clear restrictions
          </button>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}

/** The backend sends the profile and the chat's restrictions as one. Those from the chat are
 *  marked here, because only they can be cleared. */
function Rules({ active, profile }: { active: Restrictions; profile: Profile }) {
  const fromChat = <em>, from what you asked</em>;
  return (
    <ul className="rules">
      <li>
        {DIETS[active.diet]}
        {active.diet !== profile.diet && fromChat}
      </li>
      {active.allergens.map((name) => (
        <li key={name}>
          No {ALLERGENS[name]}
          {!profile.allergens.includes(name) && fromChat}
        </li>
      ))}
      {active.max_total !== null && (
        <li>
          At most {rupees(active.max_total)}
          {active.max_total !== profile.budget && fromChat}
        </li>
      )}
      {active.max_eta_minutes !== null && (
        <li>
          Within {active.max_eta_minutes} minutes{fromChat}
        </li>
      )}
    </ul>
  );
}

function hasExtraRules(active: Restrictions, profile: Profile): boolean {
  return (
    active.diet !== profile.diet ||
    active.allergens.some((name) => !profile.allergens.includes(name)) ||
    active.max_total !== profile.budget ||
    active.max_eta_minutes !== null
  );
}
