"""
usage_estimator.py
Estimates how much of an active voucher's time/data has been used, based
on elapsed time since activation (no live router feed - this is a time-
based estimate, as agreed). Sends alerts at 75%, 90%, and 100% with a
"Buy More" button, and marks vouchers expired once they hit 100%.

This runs as a background job inside bot.py (see check_usage_and_alert,
scheduled with app.job_queue.run_repeating).
"""

from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

import config
from db import get_connection

# How often bot.py should run this check. Kept here so it's easy to find
# alongside the rest of the usage logic.
CHECK_INTERVAL_SECONDS = 300  # every 5 minutes


def get_active_vouchers_with_details():
    """
    Returns all currently-active vouchers joined with their plan duration
    and the customer's Telegram ID, so we have everything needed to
    compute usage % and send an alert in one query.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT v.id AS voucher_id,
                   v.code,
                   v.activated_at,
                   p.id AS plan_id,
                   p.name AS plan_name,
                   p.duration_hours,
                   c.telegram_id
            FROM vouchers v
            JOIN plans p ON p.id = v.plan_id
            JOIN customers c ON c.id = v.sold_to_customer_id
            WHERE v.status = 'active'
            """
        ).fetchall()
        return [dict(r) for r in rows]


def compute_usage_percent(voucher):
    """Returns estimated % used (0-100) based on elapsed time vs plan duration."""
    activated = datetime.fromisoformat(voucher["activated_at"])
    elapsed_hours = (datetime.utcnow() - activated).total_seconds() / 3600
    percent = (elapsed_hours / voucher["duration_hours"]) * 100
    return min(100, max(0, percent))


def has_alert_been_sent(voucher_id, threshold):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM usage_alerts_sent WHERE voucher_id = ? AND threshold = ?",
            (voucher_id, threshold),
        ).fetchone()
        return row is not None


def record_alert_sent(voucher_id, threshold):
    with get_connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO usage_alerts_sent (voucher_id, threshold) VALUES (?, ?)",
            (voucher_id, threshold),
        )


def mark_voucher_expired(voucher_id):
    """
    Marks a voucher expired. Guarded so this can only ever happen to a
    voucher that has actually been sold (sold_to_customer_id IS NOT NULL)
    - a voucher still sitting unsold in the pool can never be marked
    expired, no matter where this function is called from.
    """
    with get_connection() as conn:
        conn.execute(
            "UPDATE vouchers SET status = 'expired' "
            "WHERE id = ? AND sold_to_customer_id IS NOT NULL",
            (voucher_id,),
        )


def get_active_vouchers_for_customer(customer_id):
    """
    Returns all currently-active vouchers for a specific customer, with
    plan details attached - used by the Check Balance feature.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT v.id AS voucher_id,
                   v.code,
                   v.activated_at,
                   v.expires_at,
                   p.name AS plan_name,
                   p.duration_hours
            FROM vouchers v
            JOIN plans p ON p.id = v.plan_id
            WHERE v.status = 'active' AND v.sold_to_customer_id = ?
            """,
            (customer_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def _build_alert_message(voucher, threshold):
    if threshold >= 100:
        text = (
            f"\U0001F534 Your {voucher['plan_name']} voucher has expired.\n\n"
            f"Grab a new plan to stay connected:"
        )
    else:
        text = (
            f"\u26A1 You've used about {threshold}% of your {voucher['plan_name']} plan.\n\n"
            f"Want to top up before it runs out?"
        )

    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(
            "\U0001F6D2 Buy More", callback_data=f"plan:{voucher['plan_name']}"
        )]]
    )
    return text, keyboard


async def check_usage_and_alert(context):
    """
    Background job (scheduled in bot.py). Scans every active voucher,
    estimates usage %, and sends alerts at 75/90/100% - each sent only
    once per voucher, tracked in usage_alerts_sent.
    """
    vouchers = get_active_vouchers_with_details()

    for voucher in vouchers:
        percent = compute_usage_percent(voucher)

        for threshold in config.USAGE_ALERT_THRESHOLDS:  # [75, 90, 100]
            if percent >= threshold and not has_alert_been_sent(voucher["voucher_id"], threshold):
                text, keyboard = _build_alert_message(voucher, threshold)
                try:
                    await context.bot.send_message(
                        chat_id=voucher["telegram_id"],
                        text=text,
                        reply_markup=keyboard,
                    )
                except Exception:
                    # customer may have blocked the bot - don't crash the job
                    pass
                record_alert_sent(voucher["voucher_id"], threshold)

        if percent >= 100:
            mark_voucher_expired(voucher["voucher_id"])
