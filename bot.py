"""
bot.py
Main entry point for The Hive Telegram bot.

Run with:
    python bot.py

Customer flow:
- /start shows the main menu: Buy Data, History, Help
- Buy Data -> pick a plan -> Bachs payment link -> auto-checked in the
  background -> voucher sent automatically the moment payment succeeds
- History -> past purchases
- Usage alerts (75/90/100%, sent by usage_estimator.py) include a
  Buy More button that reuses the same purchase flow

Admin flow (see admin.py):
- /admin -> Today's Sales / Stock Levels / Revenue Summary / Add Vouchers
- Add Vouchers lets an admin upload a CSV straight into Telegram - no
  coding needed for day-to-day restocking
"""

import logging
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config
from voucher_pool import list_active_plans, get_plan_by_name, dispense_voucher, count_available
from customers import get_or_create_customer
from transactions import (
    create_transaction,
    mark_transaction_success,
    mark_transaction_failed,
    get_customer_history,
    get_transactions_to_reconcile,
)
from bachs_pay import initialize_transaction, verify_transaction, generate_reference
from admin import (
    admin_command,
    admin_menu_selected,
    import_plan_selected,
    handle_csv_upload,
    notify_low_stock_if_needed,
)
from usage_estimator import (
    check_usage_and_alert,
    CHECK_INTERVAL_SECONDS as USAGE_CHECK_INTERVAL,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# How often to check Bachs for a pending payment, and how long to keep trying.
CHECK_INTERVAL_SECONDS = 8
MAX_CHECKS = 45  # 45 x 8s = 6 minutes before giving up


# ---------- Keyboards ----------

def build_main_menu():
    buttons = [
        [InlineKeyboardButton("\U0001F4F6 Buy Data", callback_data="menu:buy")],
        [InlineKeyboardButton("\U0001F4DC History", callback_data="menu:history")],
        [InlineKeyboardButton("\u2753 Help", callback_data="menu:help")],
    ]
    return InlineKeyboardMarkup(buttons)


def build_plans_keyboard():
    plans = list_active_plans()
    buttons = []
    for plan in plans:
        cap = f"{plan['data_cap_mb'] // 1000}GB" if plan["data_cap_mb"] else "Unlimited"
        label = f"{cap} - N{plan['price_naira']:,}"
        buttons.append(
            [InlineKeyboardButton(label, callback_data=f"plan:{plan['name']}")]
        )
    buttons.append([InlineKeyboardButton("\u2B05\uFE0F Back", callback_data="menu:main")])
    return InlineKeyboardMarkup(buttons)


def build_post_voucher_keyboard():
    """Shown under a freshly delivered voucher code."""
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("\U0001F6D2 Buy More", callback_data="menu:buy")],
        ]
    )


# ---------- Main menu ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to The Hive \U0001F41D\n\nWhat would you like to do?",
        reply_markup=build_main_menu(),
    )


async def buy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Direct entry point to plans - since Buy isn't on the main /start menu."""
    await update.message.reply_text(
        "Pick a data plan below:",
        reply_markup=build_plans_keyboard(),
    )


def _format_history(customer_id):
    history = get_customer_history(customer_id)
    if not history:
        return "\U0001F4DC You haven't made any purchases yet."

    lines = ["\U0001F4DC Your Purchase History\n"]
    for h in history:
        date = datetime.fromisoformat(h["created_at"]).strftime("%d %b %Y")
        lines.append(f"{date} - {h['plan_name']} - N{h['amount_naira']:,}")
    return "\n".join(lines)


HELP_TEXT = (
    "\u2753 Help\n\n"
    "\U0001F4F6 Buy Data - pick a plan and pay to get a voucher code instantly\n"
    "\U0001F4DC History - view your past purchases\n\n"
    "Need more help? Call us:\n"
    "\U0001F4DE 09049282633\n"
    "\U0001F4DE 08145984042\n"
    "\U0001F4DE 08127365517"
)


async def main_menu_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fires when a customer taps a button in the main /start menu."""
    query = update.callback_query
    await query.answer()

    choice = query.data.split("menu:", 1)[1]
    telegram_user = update.effective_user
    customer = get_or_create_customer(telegram_user.id, telegram_user.username)

    back_button = InlineKeyboardMarkup(
        [[InlineKeyboardButton("\u2B05\uFE0F Back", callback_data="menu:main")]]
    )

    if choice == "main":
        await query.edit_message_text(
            "Welcome to The Hive \U0001F41D\n\nWhat would you like to do?",
            reply_markup=build_main_menu(),
        )
    elif choice == "buy":
        await query.edit_message_text(
            "Pick a data plan below:",
            reply_markup=build_plans_keyboard(),
        )
    elif choice == "history":
        await query.edit_message_text(_format_history(customer["id"]), reply_markup=back_button)
    elif choice == "help":
        await query.edit_message_text(HELP_TEXT, reply_markup=back_button)


# ---------- Purchase flow ----------

async def plan_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Customer tapped a plan: create the payment link and start watching for payment."""
    query = update.callback_query
    await query.answer()

    plan_name = query.data.split("plan:", 1)[1]
    plan = get_plan_by_name(plan_name)
    if not plan:
        await query.edit_message_text("Sorry, that plan is no longer available.")
        return

    telegram_user = update.effective_user
    customer = get_or_create_customer(telegram_user.id, telegram_user.username)

    # Telegram doesn't give us an email, so we use a placeholder tied to
    # their Telegram ID - Bachs requires an email field but doesn't
    # need it to be real/contactable for this use case.
    placeholder_email = f"tg{telegram_user.id}@thehive.ng"

    reference = generate_reference()

    try:
        payment = initialize_transaction(
            email=placeholder_email,
            amount_naira=plan["price_naira"],
            reference=reference,
        )
    except Exception as e:
        logger.error(f"Bachs init failed: {e}")
        await query.edit_message_text(
            "Sorry, something went wrong creating your payment link. Please try again."
        )
        return

    create_transaction(
        customer_id=customer["id"],
        plan_id=plan["id"],
        amount_naira=plan["price_naira"],
        reference=reference,
        checkout_id=payment["checkout_id"],
    )

    cap = f"{plan['data_cap_mb']}MB" if plan["data_cap_mb"] else "Unlimited data"
    days = plan["duration_hours"] // 24

    text = (
        f"\U0001F4E1 {plan['name']}\n\n"
        f"Price: N{plan['price_naira']:,}\n"
        f"Data: {cap}\n"
        f"Valid for: {days} days\n\n"
        f"Tap below to pay. Your voucher will be sent here automatically "
        f"as soon as payment is confirmed \u2014 no need to come back and check."
    )
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("\U0001F4B3 Pay Now", url=payment["authorization_url"])]]
    )
    await query.edit_message_text(text, reply_markup=keyboard)

    # Start background polling for this specific payment
    context.job_queue.run_repeating(
        check_payment,
        interval=CHECK_INTERVAL_SECONDS,
        first=CHECK_INTERVAL_SECONDS,
        data={
            "reference": reference,
            "checkout_id": payment["checkout_id"],
            "chat_id": query.message.chat_id,
            "plan_id": plan["id"],
            "customer_id": customer["id"],
            "checks_done": 0,
        },
        name=reference,
    )


async def check_payment(context: ContextTypes.DEFAULT_TYPE):
    """Background job: checks Bachs, dispenses voucher on success, stops when done."""
    job = context.job
    data = job.data
    reference = data["reference"]

    result = verify_transaction(data["checkout_id"])

    if result["success"]:
        job.schedule_removal()

        voucher = dispense_voucher(data["plan_id"], data["customer_id"])

        if voucher is None:
            mark_transaction_failed(reference)
            await context.bot.send_message(
                chat_id=data["chat_id"],
                text=(
                    "\u26A0\uFE0F Payment received, but we're out of stock for this plan "
                    "right now. Please contact support \u2014 your payment is safe and "
                    "will be resolved."
                ),
            )
            logger.warning(f"Out of stock after payment! reference={reference}")
            return

        mark_transaction_success(reference, voucher["id"])

        await context.bot.send_message(
            chat_id=data["chat_id"],
            text=(
                f"\u2705 Payment confirmed!\n\n"
                f"Here is your voucher code:\n\n"
                f"`{voucher['code']}`\n\n"
                f"Enjoy \U0001F41D"
            ),
            parse_mode="Markdown",
            reply_markup=build_post_voucher_keyboard(),
        )
        logger.info(f"Voucher {voucher['code']} dispensed for reference={reference}")

        remaining = count_available(data["plan_id"])
        matching_plan = next(
            (p for p in list_active_plans() if p["id"] == data["plan_id"]), None
        )
        if matching_plan:
            await notify_low_stock_if_needed(
                context.bot, matching_plan["name"], remaining
            )
        return

    # Not paid yet - check if we've been trying too long
    data["checks_done"] += 1
    if data["checks_done"] >= MAX_CHECKS:
        job.schedule_removal()
        mark_transaction_failed(reference)
        await context.bot.send_message(
            chat_id=data["chat_id"],
            text=(
                "\u23F1\uFE0F We didn't detect a payment for this order in time. "
                "If you did pay, please contact support with your reference:\n"
                f"`{reference}`"
            ),
            parse_mode="Markdown",
        )
        logger.info(f"Gave up waiting for payment, reference={reference}")


# Reconciliation window / frequency - how far back to look, and how often
# to re-check. 24h is generous; most late payments complete within minutes
# of the bot giving up, not hours.
RECONCILE_INTERVAL_SECONDS = 600  # every 10 minutes
RECONCILE_WINDOW_HOURS = 24


async def reconcile_pending_payments(context: ContextTypes.DEFAULT_TYPE):
    """
    Background job (runs every RECONCILE_INTERVAL_SECONDS): catches payments
    that actually succeeded on Bachs after bot.py's normal 6-minute polling
    window gave up on them (e.g. the customer took longer than that to
    finish paying). Without this, a transaction marked 'failed' for timing
    out stays that way forever even if the customer did pay.

    Safe to run repeatedly - a transaction already marked 'success' is never
    picked up again (see get_transactions_to_reconcile), and a still-unpaid
    one is simply left alone until the next run or until it ages out of the
    RECONCILE_WINDOW_HOURS window.
    """
    candidates = get_transactions_to_reconcile(hours=RECONCILE_WINDOW_HOURS)

    for txn in candidates:
        try:
            result = verify_transaction(txn["checkout_id"])
        except Exception as e:
            logger.error(f"Reconcile check failed for reference={txn['reference']}: {e}")
            continue

        if not result["success"]:
            continue  # still not paid - leave it, try again next cycle

        voucher = dispense_voucher(txn["plan_id"], txn["customer_id"])
        if voucher is None:
            # Paid, but still out of stock - leave as 'failed', retry next cycle
            # in case stock is topped up before the window expires.
            logger.warning(
                f"Reconcile found a late payment but no stock! "
                f"reference={txn['reference']}"
            )
            continue

        mark_transaction_success(txn["reference"], voucher["id"])

        try:
            await context.bot.send_message(
                chat_id=txn["telegram_id"],
                text=(
                    f"\u2705 Good news! We found your payment for {txn['plan_name']}.\n\n"
                    f"Here is your voucher code:\n\n"
                    f"`{voucher['code']}`\n\n"
                    f"Sorry for the delay \u2014 enjoy \U0001F41D"
                ),
                parse_mode="Markdown",
                reply_markup=build_post_voucher_keyboard(),
            )
        except Exception:
            pass  # customer may have blocked the bot - don't crash the job

        logger.info(
            f"Reconciled late payment: voucher {voucher['code']} dispensed "
            f"for reference={txn['reference']}"
        )

        remaining = count_available(txn["plan_id"])
        matching_plan = next(
            (p for p in list_active_plans() if p["id"] == txn["plan_id"]), None
        )
        if matching_plan:
            await notify_low_stock_if_needed(context.bot, matching_plan["name"], remaining)


def main():
    config.validate()

    app = Application.builder().token(config.BOT_TOKEN).connect_timeout(30).read_timeout(30).write_timeout(30).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("buy", buy_command))
    app.add_handler(CommandHandler("admin", admin_command))

    app.add_handler(CallbackQueryHandler(main_menu_selected, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(plan_selected, pattern=r"^plan:"))
    app.add_handler(CallbackQueryHandler(admin_menu_selected, pattern=r"^admin:"))
    app.add_handler(CallbackQueryHandler(import_plan_selected, pattern=r"^addplan:"))

    # Admin CSV uploads for restocking vouchers
    app.add_handler(MessageHandler(filters.Document.ALL, handle_csv_upload))

    # Recurring background check for usage alerts (75/90/100%)
    app.job_queue.run_repeating(
        check_usage_and_alert,
        interval=USAGE_CHECK_INTERVAL,
        first=15,
    )

    # Recurring check for late payments the normal 6-minute polling window
    # gave up on (customer paid, but took longer than that to finish)
    app.job_queue.run_repeating(
        reconcile_pending_payments,
        interval=RECONCILE_INTERVAL_SECONDS,
        first=90,
    )

    logger.info("Bot starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
