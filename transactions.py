"""
transactions.py
Tracks payment attempts in the database - one row per purchase attempt,
tied to a Paystack reference so we can verify it later.
"""

from db import get_connection


def create_transaction(customer_id, plan_id, amount_naira, reference, checkout_id=None):
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO transactions (customer_id, plan_id, amount_naira, "
            "paystack_reference, checkout_id, status) VALUES (?, ?, ?, ?, ?, 'pending')",
            (customer_id, plan_id, amount_naira, reference, checkout_id),
        )
        return cur.lastrowid


def get_transaction_by_reference(reference):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE paystack_reference = ?", (reference,)
        ).fetchone()
        return dict(row) if row else None


def mark_transaction_success(reference, voucher_id):
    with get_connection() as conn:
        conn.execute(
            "UPDATE transactions SET status = 'success', voucher_id = ? "
            "WHERE paystack_reference = ?",
            (voucher_id, reference),
        )


def mark_transaction_failed(reference):
    with get_connection() as conn:
        conn.execute(
            "UPDATE transactions SET status = 'failed' WHERE paystack_reference = ?",
            (reference,),
        )


def get_transactions_to_reconcile(hours=24):
    """
    Returns recent 'failed' transactions that still have a checkout_id -
    candidates for the reconciliation job, which re-checks Bachs in case
    the customer actually paid after the bot gave up waiting (e.g. they
    took longer than the 6-minute polling window).

    Only looks at the last `hours` hours so this doesn't retry forever on
    orders that were genuinely abandoned.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT t.id AS transaction_id,
                   t.paystack_reference AS reference,
                   t.checkout_id,
                   t.customer_id,
                   t.plan_id,
                   c.telegram_id,
                   p.name AS plan_name
            FROM transactions t
            JOIN customers c ON c.id = t.customer_id
            JOIN plans p ON p.id = t.plan_id
            WHERE t.status = 'failed'
              AND t.checkout_id IS NOT NULL
              AND t.created_at >= datetime('now', ?)
            """,
            (f"-{hours} hours",),
        ).fetchall()
        return [dict(r) for r in rows]


def get_revenue_summary():
    """
    Returns total revenue from successful transactions, broken down into
    today / this week / this month / all time. Uses SQLite's built-in
    date functions so it always compares against the current date.
    """
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN date(created_at) = date('now')
                    THEN amount_naira ELSE 0 END) AS today,
                SUM(CASE WHEN date(created_at) >= date('now', '-6 days')
                    THEN amount_naira ELSE 0 END) AS this_week,
                SUM(CASE WHEN strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
                    THEN amount_naira ELSE 0 END) AS this_month,
                SUM(amount_naira) AS all_time,
                COUNT(*) AS total_sales
            FROM transactions
            WHERE status = 'success'
            """
        ).fetchone()

        result = dict(row)
        # SUM() returns NULL (None) if there are zero matching rows - clean that up
        for key in ("today", "this_week", "this_month", "all_time"):
            result[key] = result[key] or 0
        result["total_sales"] = result["total_sales"] or 0
        return result


def get_today_sales_breakdown():
    """
    Returns today's successful sales grouped by plan:
    [{"plan_name": ..., "count": ..., "revenue": ...}, ...]
    plus overall totals for today.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT p.name AS plan_name,
                   COUNT(*) AS count,
                   SUM(t.amount_naira) AS revenue
            FROM transactions t
            JOIN plans p ON p.id = t.plan_id
            WHERE t.status = 'success' AND date(t.created_at) = date('now')
            GROUP BY p.id
            ORDER BY revenue DESC
            """
        ).fetchall()
        breakdown = [dict(r) for r in rows]

        total_count = sum(r["count"] for r in breakdown)
        total_revenue = sum(r["revenue"] for r in breakdown)

        return {
            "breakdown": breakdown,
            "total_count": total_count,
            "total_revenue": total_revenue,
        }


def get_customer_history(customer_id, limit=10):
    """Returns a customer's past successful purchases, most recent first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT t.amount_naira, t.created_at, p.name AS plan_name
            FROM transactions t
            JOIN plans p ON p.id = t.plan_id
            WHERE t.customer_id = ? AND t.status = 'success'
            ORDER BY t.created_at DESC
            LIMIT ?
            """,
            (customer_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
