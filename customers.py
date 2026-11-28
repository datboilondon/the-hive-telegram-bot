"""
customers.py
Small helper to look up a customer by their Telegram ID, creating a new
customer record the first time we see them.
"""

from db import get_connection


def get_or_create_customer(telegram_id, username=None):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
        if row:
            return dict(row)

        cur = conn.execute(
            "INSERT INTO customers (telegram_id, username) VALUES (?, ?)",
            (telegram_id, username),
        )
        return {"id": cur.lastrowid, "telegram_id": telegram_id, "username": username}
