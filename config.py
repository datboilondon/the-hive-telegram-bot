"""
config.py
Loads settings from the .env file so the rest of the app can just import
these values instead of calling os.getenv() everywhere.
"""

import os
from dotenv import load_dotenv

load_dotenv()  # reads the .env file in the project root

# --- Telegram ---
BOT_TOKEN = os.getenv("BOT_TOKEN")  # from BotFather

# --- Admin access ---
# Comma-separated list of Telegram user IDs allowed to use admin commands.
# Example in .env: ADMIN_IDS=123456789,987654321
_admin_ids_raw = os.getenv("ADMIN_IDS", "")
ADMIN_IDS = [int(x.strip()) for x in _admin_ids_raw.split(",") if x.strip()]

# --- Paystack (kept for reference / rollback; no longer used by bot.py) ---
PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY")
PAYSTACK_PUBLIC_KEY = os.getenv("PAYSTACK_PUBLIC_KEY")

# --- Bachs ---
BACHS_API_KEY = os.getenv("BACHS_API_KEY")

# --- Database ---
DB_PATH = os.getenv("DB_PATH", "hive.db")

# --- Alert thresholds (percentage of data/time used) ---
USAGE_ALERT_THRESHOLDS = [75, 90, 100]


def validate():
    """
    Call this on startup to fail fast if something important is missing.
    BOT_TOKEN and ADMIN_IDS are required to run at all. BACHS_API_KEY is
    only warned about for now, since it becomes required once you reach
    the payment step.
    """
    missing = []
    if not BOT_TOKEN:
        missing.append("BOT_TOKEN")
    if not ADMIN_IDS:
        missing.append("ADMIN_IDS")
    if missing:
        raise RuntimeError(
            f"Missing required .env values: {', '.join(missing)}. "
            "Check your .env file."
        )

    if not BACHS_API_KEY:
        print(
            "Warning: BACHS_API_KEY is not set yet. "
            "Payment features won't work until you add it."
        )
