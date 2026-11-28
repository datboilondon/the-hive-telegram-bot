"""
migrate_add_checkout_id.py
One-off migration: adds the checkout_id column to the transactions table
in the EXISTING live database. Needed for the late-payment reconciliation
job, which re-verifies a transaction against Bachs using its checkout_id.

Safe to run more than once - skips the change if the column already exists.

Run with:
    python migrate_add_checkout_id.py
"""

from db import get_connection

if __name__ == "__main__":
    with get_connection() as conn:
        existing_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(transactions)")
        ]

        if "checkout_id" in existing_columns:
            print("Already migrated: checkout_id column already exists.")
        else:
            conn.execute("ALTER TABLE transactions ADD COLUMN checkout_id TEXT")
            print("Done: checkout_id column added to transactions.")
