-- Safe to run again: existing tables are left as they are (so a changed column needs a migration).
-- Every table that belongs to a user has user_id, and every query on it must filter by user_id.
-- A child row points at its parent by (id, user_id), so the two can never belong to different users.

-- Dataset. The ids are the dataset's own: R001, D0001.

CREATE TABLE IF NOT EXISTS restaurants (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    city        text NOT NULL,
    cuisine     text NOT NULL,
    description text NOT NULL,  -- may hold prompt injections: never return it from a tool
    lat         double precision NOT NULL,
    lng         double precision NOT NULL,
    rating      double precision NOT NULL,
    open_hours  text NOT NULL,
    is_open     boolean NOT NULL,
    price_band  integer NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
    id            text PRIMARY KEY,
    restaurant_id text NOT NULL REFERENCES restaurants,
    name          text NOT NULL,
    veg_type      text NOT NULL,
    jain_friendly boolean NOT NULL,
    spice_level   integer NOT NULL,
    allergens     text[] NOT NULL,
    price         integer NOT NULL,  -- rupees, like every amount here
    prep_minutes  integer NOT NULL,
    rating        double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS dishes_restaurant ON dishes (restaurant_id);

-- Users

CREATE TABLE IF NOT EXISTS users (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text UNIQUE,  -- lower case; null for eval users, who cannot log in
    password_hash text,
    city          text NOT NULL,
    address       text NOT NULL,
    lat           double precision NOT NULL,
    lng           double precision NOT NULL,
    diet          text NOT NULL,
    allergens     text[] NOT NULL,
    budget        integer,  -- null: no cap
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tokens (
    token_hash text PRIMARY KEY,  -- SHA-256; the token itself is never stored
    user_id    bigint NOT NULL REFERENCES users,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Cart. The row in carts holds what the user asked for in this request ("no peanuts",
-- "under 300"), on top of the profile. It is deleted only when an order is placed,
-- so removing the last dish does not forget an allergy.

CREATE TABLE IF NOT EXISTS carts (
    user_id         bigint PRIMARY KEY REFERENCES users,
    diet            text,  -- null: only the profile's
    allergens       text[] NOT NULL DEFAULT '{}',
    max_total       integer,  -- null: the profile's budget
    max_eta_minutes integer,
    -- Hash of the cart for which preview last answered "over budget" or "above 2000".
    -- The matching flag is accepted only for that same cart, so not on a first call.
    over_budget_hash text,
    high_value_hash  text
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id  bigint NOT NULL REFERENCES users,
    dish_id  text NOT NULL REFERENCES dishes,
    quantity integer NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (user_id, dish_id)
);

-- Orders

CREATE TABLE IF NOT EXISTS confirmations (
    id              text PRIMARY KEY,  -- random
    user_id         bigint NOT NULL REFERENCES users,
    cart_hash       text NOT NULL,
    total           integer NOT NULL,
    -- The request restrictions and the extra yeses at preview, to check the rules again.
    diet            text,
    allergens       text[] NOT NULL DEFAULT '{}',
    max_total       integer,
    max_eta_minutes integer,
    allow_over_budget      boolean NOT NULL DEFAULT false,
    acknowledge_high_value boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    used_at         timestamptz,
    voided_at       timestamptz,  -- set by a newer preview or any cart change
    UNIQUE (id, user_id)
);
-- At most one live confirmation per user.
CREATE UNIQUE INDEX IF NOT EXISTS confirmations_one_live ON confirmations (user_id)
    WHERE used_at IS NULL AND voided_at IS NULL;

CREATE TABLE IF NOT EXISTS orders (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users,
    confirmation_id text NOT NULL UNIQUE,  -- one yes, one order
    restaurant_id   text NOT NULL REFERENCES restaurants,
    address         text NOT NULL,
    total           integer NOT NULL,
    eta_minutes     integer NOT NULL,
    placed_at       timestamptz NOT NULL DEFAULT now(),
    cancelled_at    timestamptz,  -- the other statuses are computed from placed_at
    UNIQUE (id, user_id),
    FOREIGN KEY (confirmation_id, user_id) REFERENCES confirmations (id, user_id)
);
CREATE INDEX IF NOT EXISTS orders_user ON orders (user_id);

CREATE TABLE IF NOT EXISTS order_items (
    order_id bigint NOT NULL,
    user_id  bigint NOT NULL,
    dish_id  text NOT NULL REFERENCES dishes,
    name     text NOT NULL,     -- name and price as they were when ordered
    price    integer NOT NULL,  -- for one
    quantity integer NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, dish_id),
    FOREIGN KEY (order_id, user_id) REFERENCES orders (id, user_id)
);

-- Genie chat

CREATE TABLE IF NOT EXISTS chats (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users,
    pending_confirmation_id text,  -- waiting for the user's yes; null: nothing is
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    FOREIGN KEY (pending_confirmation_id, user_id) REFERENCES confirmations (id, user_id)
);

-- The open question: what was asked, and what the user saw (see app/genie/store.py). Its own
-- statement, because a database made before it existed keeps its old chats table.
ALTER TABLE chats ADD COLUMN IF NOT EXISTS pending jsonb;

CREATE TABLE IF NOT EXISTS messages (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- also the order in the chat
    chat_id    bigint NOT NULL,
    user_id    bigint NOT NULL,
    role       text NOT NULL,
    content    jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (chat_id, user_id) REFERENCES chats (id, user_id)
);
CREATE INDEX IF NOT EXISTS messages_chat ON messages (chat_id);
