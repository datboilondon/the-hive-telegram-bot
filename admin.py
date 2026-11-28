"""
admin.py
Single /admin command that shows a button menu. Tapping a button shows
that section's content. Restricted to Telegram IDs listed in ADMIN_IDS.

Includes:
- Today's Sales / Stock Levels / Revenue Summary views
- Add Vouchers flow: pick a plan, then upload a CSV file directly in
  Telegram - no coding or VS Code needed for day-to-day restocking
- Low-stock alert function, called by bot.py after every sale
"""

import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import config
from voucher_pool import stock_summary, list_active_plans, import_vouchers_from_csv
from transactions import get_revenue_summary, get_today_sales_breakdown

# If a plan's available stock drops to this number or below after a sale,
# all admins get an automatic warning message.
LOW_STOCK_THRESHOLD = 5

# Where uploaded CSV files are temporarily saved before importing
UPLOAD_DIR = "temp_uploads"


def is_admin(telegram_id):
    return telegram_id in config.ADMIN_IDS


def build_admin_menu():
    buttons = [
        [InlineKeyboardButton("\U0001F4C5 Today's Sales", callback_data="admin:today")],
        [InlineKeyboardButton("\U0001F4E6 Stock Levels", callback_data="admin:stock")],
        [InlineKeyboardButton("\U0001F4B0 Revenue Summary", callback_data="admin:revenue")],
        [InlineKeyboardButton("\u2795 Add Vouchers", callback_data="admin:addvouchers")],
    ]
    return InlineKeyboardMarkup(buttons)


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return  # silently ignore non-admins

    await update.message.reply_text(
        "\U0001F41D The Hive Admin Panel\n\nChoose an option:",
        reply_markup=build_admin_menu(),
    )


def _format_today_sales():
    data = get_today_sales_breakdown()
    lines = ["\U0001F4C5 Today's Sales\n"]

    if not data["breakdown"]:
        lines.append("No sales yet today.")
    else:
        for row in data["breakdown"]:
            lines.append(f"{row['plan_name']}: {row['count']} sold - N{row['revenue']:,}")
        lines.append(f"\nTotal: {data['total_count']} sales - N{data['total_revenue']:,}")

    return "\n".join(lines)


def _format_stock():
    summary = stock_summary()
    if not summary:
        return "No plans found."

    lines = ["\U0001F4E6 Stock Levels\n"]
    for row in summary:
        flag = " \u26A0\uFE0F LOW" if row["available"] <= LOW_STOCK_THRESHOLD else ""
        lines.append(
            f"{row['plan_name']}\n"
            f"  Available (not yet sold): {row['available']}{flag}\n"
            f"  Sold: {row['dispensed']}\n"
            f"    \u21B3 Active: {row['active']}  Expired: {row['expired']}"
        )
    return "\n\n".join(lines)


def _format_revenue():
    r = get_revenue_summary()
    return (
        f"\U0001F4B0 Revenue Summary\n\n"
        f"Today: N{r['today']:,}\n"
        f"This week: N{r['this_week']:,}\n"
        f"This month: N{r['this_month']:,}\n"
        f"All time: N{r['all_time']:,}\n\n"
        f"Total successful sales: {r['total_sales']}"
    )


def _build_plan_picker_for_import():
    """Buttons for picking which plan a CSV upload should go into."""
    buttons = []
    for plan in list_active_plans():
        buttons.append(
            [InlineKeyboardButton(plan["name"], callback_data=f"addplan:{plan['name']}")]
        )
    buttons.append([InlineKeyboardButton("\u2B05\uFE0F Cancel", callback_data="admin:menu")])
    return InlineKeyboardMarkup(buttons)


async def admin_menu_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fires when an admin taps a button in the /admin menu."""
    query = update.callback_query

    if not is_admin(query.from_user.id):
        await query.answer()
        return

    await query.answer()

    choice = query.data.split("admin:", 1)[1]

    if choice == "menu":
        context.user_data.pop("awaiting_csv_for_plan", None)  # cancel any pending import
        await query.edit_message_text(
            "\U0001F41D The Hive Admin Panel\n\nChoose an option:",
            reply_markup=build_admin_menu(),
        )
        return

    if choice == "addvouchers":
        await query.edit_message_text(
            "Which plan are these vouchers for?",
            reply_markup=_build_plan_picker_for_import(),
        )
        return

    if choice == "today":
        text = _format_today_sales()
    elif choice == "stock":
        text = _format_stock()
    elif choice == "revenue":
        text = _format_revenue()
    else:
        text = "Unknown option."

    back_button = InlineKeyboardMarkup(
        [[InlineKeyboardButton("\u2B05\uFE0F Back to menu", callback_data="admin:menu")]]
    )
    await query.edit_message_text(text, reply_markup=back_button)


async def import_plan_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin picked which plan to import vouchers into - now wait for their CSV upload."""
    query = update.callback_query

    if not is_admin(query.from_user.id):
        await query.answer()
        return

    await query.answer()

    plan_name = query.data.split("addplan:", 1)[1]
    context.user_data["awaiting_csv_for_plan"] = plan_name

    cancel_button = InlineKeyboardMarkup(
        [[InlineKeyboardButton("\u2B05\uFE0F Cancel", callback_data="admin:menu")]]
    )
    await query.edit_message_text(
        f"\U0001F4E4 Now send me the CSV file for *{plan_name}*.\n\n"
        f"The file needs a column called `code` containing the voucher codes.",
        reply_markup=cancel_button,
        parse_mode="Markdown",
    )


async def handle_csv_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Fires on any document upload. Only acts if this admin currently has a
    pending import (set by import_plan_selected) - otherwise ignores it,
    so random file uploads from customers don't do anything.
    """
    user_id = update.effective_user.id

    if not is_admin(user_id):
        return

    plan_name = context.user_data.get("awaiting_csv_for_plan")
    if not plan_name:
        return  # admin wasn't in the middle of an import - ignore

    document = update.message.document
    if not document.file_name.lower().endswith(".csv"):
        await update.message.reply_text("That doesn't look like a CSV file. Please send a .csv file.")
        return

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    local_path = os.path.join(UPLOAD_DIR, document.file_name)

    tg_file = await context.bot.get_file(document.file_id)
    await tg_file.download_to_drive(local_path)

    try:
        imported, skipped = import_vouchers_from_csv(local_path, plan_name)
        await update.message.reply_text(
            f"\u2705 Import complete for {plan_name}\n\n"
            f"Imported: {imported} new vouchers\n"
            f"Skipped (duplicates): {skipped}"
        )
    except Exception as e:
        await update.message.reply_text(f"\u274C Import failed: {e}")
    finally:
        context.user_data.pop("awaiting_csv_for_plan", None)
        if os.path.exists(local_path):
            os.remove(local_path)


async def notify_low_stock_if_needed(bot, plan_name, remaining):
    """
    Call this right after a voucher is sold. If stock for that plan is at
    or below the threshold, pings every admin so they can restock.
    """
    if remaining > LOW_STOCK_THRESHOLD:
        return

    text = (
        f"\u26A0\uFE0F Low stock alert\n\n"
        f"{plan_name} has only {remaining} voucher(s) left.\n"
        f"Use /admin \u2192 Add Vouchers to restock from Telegram."
    )
    for admin_id in config.ADMIN_IDS:
        try:
            await bot.send_message(chat_id=admin_id, text=text)
        except Exception:
            pass
