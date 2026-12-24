import psycopg
import pytest

from app import auth


def test_child_rows_must_belong_to_the_same_user_as_their_parent(conn):
    owner, other = (
        auth.user_for_token(conn, auth.create_eval_user(conn, "veg", [], "Pune")).id
        for _ in range(2)
    )
    conn.execute(
        """INSERT INTO confirmations (id, user_id, cart_hash, total, expires_at)
           VALUES ('c1', %s, 'hash', 100, now())""",
        [owner],
    )
    new_order = """INSERT INTO orders (user_id, confirmation_id, restaurant_id, address, total, eta_minutes)
                   VALUES (%s, 'c1', 'R001', 'Pune', 100, 30) RETURNING id"""
    new_item = """INSERT INTO order_items (order_id, user_id, dish_id, name, price, quantity)
                  VALUES (%s, %s, 'D0001', 'Dosa', 100, 1)"""
    new_chat = "INSERT INTO chats (user_id, pending_confirmation_id) VALUES (%s, 'c1') RETURNING id"
    new_message = "INSERT INTO messages (chat_id, user_id, role, content) VALUES (%s, %s, 'user', '{}')"

    def refused(query, values):
        # conn.transaction() undoes only the failed insert, so the test can go on.
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(query, values)

    refused(new_order, [other])
    order_id = conn.execute(new_order, [owner]).fetchone()["id"]
    refused(new_item, [order_id, other])
    conn.execute(new_item, [order_id, owner])

    refused(new_chat, [other])
    chat_id = conn.execute(new_chat, [owner]).fetchone()["id"]
    refused(new_message, [chat_id, other])
    conn.execute(new_message, [chat_id, owner])
