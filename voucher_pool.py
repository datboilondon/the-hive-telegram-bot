"""
voucher_pool.py
Manages voucher plans and the pool of voucher codes:
- create/list plans
- import voucher codes from a CSV file into a plan's pool
- pull an available voucher when a sale happens (and mark it sold)
- check stock levels per plan

Run this file directly for a quick interactive test:
    python voucher_pool.py
"""

import csv
from datetime import datetime, timedelta

from db import get_connection


# ---------- Plans ----------

def add_plan(name, price_naira, duration_hours, data_cap_mb=None):
    """Create a new voucher plan. Returns the new plan's id."""
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO plans (name, price_naira, duration_hours, data_cap_mb) "
            "VALUES (?, ?, ?, ?)",
            (name, price_naira, duration_hours, data_cap_mb),
        )
        return cur.lastrowid


def get_plan_by_name(name):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM plans WHERE name = ?", (name,)
        ).fetchone()
        return dict(row) if row else None


def deactivate_plan(name):
    """
    Hides a plan from the buy menu (list_active_plans) without deleting it
    or its voucher/sales history. Use this instead of removing a plan from
    seed_plans.py, since that alone won't affect a plan already created in
    the database.
    """
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE plans SET active = 0 WHERE name = ?", (name,)
        )
        return cur.rowcount > 0


def list_active_plans():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM plans WHERE active = 1 ORDER BY price_naira"
        ).fetchall()
        return [dict(r) for r in rows]


# ---------- Importing vouchers ----------

def import_vouchers_from_csv(filepath, plan_name, code_column="code"):
    """
    Reads voucher codes from a CSV file and adds them to the pool under
    the given plan. The plan must already exist (use add_plan first).

    filepath: path to the CSV file
    plan_name: which plan these codes belong to
    code_column: the CSV column header that contains the voucher code
                 (change this if your CSV uses a different header, e.g. "Voucher Code")

    Duplicate codes (already in the database) are skipped, not errored on.
    Returns (imported_count, skipped_count).
    """
    plan = get_plan_by_name(plan_name)
    if not plan:
        raise ValueError(
            f"No plan named '{plan_name}' found. Create it first with add_plan()."
        )

    imported = 0
    skipped = 0

    with open(filepath, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)

        # Case-insensitive, whitespace-tolerant column match - real CSV
        # exports (e.g. from Omada) often use "Code" instead of "code".
        actual_column = next(
            (f_name for f_name in reader.fieldnames if f_name.strip().lower() == code_column.lower()),
            None,
        )
        if not actual_column:
            raise ValueError(
                f"Column '{code_column}' not found in CSV. "
                f"Available columns: {reader.fieldnames}"
            )

        with get_connection() as conn:
            for row in reader:
                code = row[actual_column].strip()
                if not code:
                    continue
                try:
                    conn.execute(
                        "INSERT INTO vouchers (plan_id, code, status) "
                        "VALUES (?, ?, 'available')",
                        (plan["id"], code),
                    )
                    imported += 1
                except Exception:
                    # UNIQUE constraint on code -> already imported before
                    skipped += 1

    return imported, skipped


# ---------- Selling / dispensing ----------

def get_available_voucher(plan_id):
    """Returns one available voucher row for a plan, or None if out of stock."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM vouchers WHERE plan_id = ? AND status = 'available' "
            "LIMIT 1",
            (plan_id,),
        ).fetchone()
        return dict(row) if row else None


def mark_voucher_sold(voucher_id, customer_id):
    """
    Marks a voucher as sold to a customer, and treats it as activated
    immediately (status='active') since dispensing is the only real-world
    event we can observe - there's no live signal for when the customer
    actually starts using their data.

    Sets:
    - sold_to_customer_id, sold_at
    - activated_at (= now)
    - expires_at (= now + plan duration), used by the usage estimator
    """
    with get_connection() as conn:
        plan_row = conn.execute(
            "SELECT p.duration_hours FROM vouchers v "
            "JOIN plans p ON p.id = v.plan_id WHERE v.id = ?",
            (voucher_id,),
        ).fetchone()
        duration_hours = plan_row["duration_hours"]

        now = datetime.utcnow()
        expires_at = now + timedelta(hours=duration_hours)

        conn.execute(
            "UPDATE vouchers SET status = 'active', sold_to_customer_id = ?, "
            "sold_at = ?, activated_at = ?, expires_at = ? WHERE id = ?",
            (customer_id, now.isoformat(), now.isoformat(), expires_at.isoformat(), voucher_id),
        )


def dispense_voucher(plan_id, customer_id):
    """
    Convenience function: grabs an available voucher for a plan and marks it
    sold in one step. Returns the voucher dict, or None if out of stock.
    """
    voucher = get_available_voucher(plan_id)
    if not voucher:
        return None
    mark_voucher_sold(voucher["id"], customer_id)
    voucher["status"] = "active"
    return voucher


# ---------- Stock levels ----------

def count_available(plan_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM vouchers WHERE plan_id = ? AND status = 'available'",
            (plan_id,),
        ).fetchone()
        return row["n"]


def stock_summary():
    """
    Returns a list of {plan_name, available, active, expired, dispensed}
    per plan.

    Note: a voucher's status jumps straight from 'available' to 'active'
    the moment it's dispensed to a customer (see mark_voucher_sold) - the
    'sold' status is never actually used, since dispensing IS treated as
    the start of use (no live feed from the router to know otherwise).
    So "dispensed" = active + expired: any voucher that has ever been
    given to a customer, whether it's still within its time window or not.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT p.name AS plan_name,
                   SUM(CASE WHEN v.status = 'available' THEN 1 ELSE 0 END) AS available,
                   SUM(CASE WHEN v.status = 'active' THEN 1 ELSE 0 END) AS active,
                   SUM(CASE WHEN v.status = 'expired' THEN 1 ELSE 0 END) AS expired
            FROM plans p
            LEFT JOIN vouchers v ON v.plan_id = p.id
            GROUP BY p.id
            ORDER BY p.price_naira
            """
        ).fetchall()
        results = [dict(r) for r in rows]
        for r in results:
            r["dispensed"] = r["active"] + r["expired"]
        return results


if __name__ == "__main__":
    # Quick manual test / demo. Safe to run multiple times.
    print("Active plans:", list_active_plans())

    print(
        "\nTo import vouchers, first create a plan, e.g.:\n"
        "    from voucher_pool import add_plan, import_vouchers_from_csv\n"
        "    add_plan('1 Day - 1GB', price_naira=200, duration_hours=24, data_cap_mb=1000)\n"
        "    import_vouchers_from_csv('vouchers.csv', '1 Day - 1GB')\n"
    )

    print("Current stock summary:", stock_summary())
