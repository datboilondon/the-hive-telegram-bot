"""
db.py
Sets up the SQLite database and gives the rest of the app a simple way
to get a connection. Run this file directly once to create hive.db:

    python db.py
"""

import sqlite3
from contextlib import contextmanager

import config

SCHEMA = """
-- Voucher plans you sell, e.g. "1 Day - 1GB", "1 Week - 5GB"
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price_naira INTEGER NOT NULL,       -- price in Naira (kobo handled in paystack.py)
    duration_hours INTEGER NOT NULL,    -- how long the voucher lasts
    data_cap_mb INTEGER,                -- NULL means unlimited data, time-capped only
    active INTEGER NOT NULL DEFAULT 1   -- 1 = shown to customers, 0 = hidden
);

-- The pool of actual voucher codes, tied to a plan
CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'sold', 'active', 'expired')),
    sold_to_customer_id INTEGER REFERENCES customers(id),
    sold_at TEXT,
    activated_at TEXT,          -- when the customer started using it
    expires_at TEXT             -- computed when activated
);

-- Customers, identified by their Telegram user id
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL UNIQUE,
    username TEXT,
    first_seen TEXT DEFAULT CURRENT_TIMESTAMP
);

-- One row per completed/attempted payment
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    voucher_id INTEGER REFERENCES vouchers(id),
    amount_naira INTEGER NOT NULL,
    paystack_reference TEXT UNIQUE,
    checkout_id TEXT,            -- Bachs checkout id, needed to re-verify a late payment
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'success', 'failed')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Tracks which usage alerts have already been sent for an active voucher,
-- so we don't spam the same 75% alert twice.
CREATE TABLE IF NOT EXISTS usage_alerts_sent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id),
    threshold INTEGER NOT NULL,   -- 75, 90, or 100
    sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(voucher_id, threshold)
);
"""


@contextmanager
def get_connection():
    """Usage: with get_connection() as conn: ..."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row  # lets us access columns by name
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_connection() as conn:
        conn.executescript(SCHEMA)
    print(f"Database ready at {config.DB_PATH}")


if __name__ == "__main__":
    init_db()
