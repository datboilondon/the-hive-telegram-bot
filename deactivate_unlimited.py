"""
deactivate_unlimited.py
One-off script: hides the "Unlimited - 30 Days" plan from the buy menu.
Safe to run more than once.

Run with:
    python deactivate_unlimited.py
"""

from voucher_pool import deactivate_plan

PLAN_NAME = "Unlimited - 30 Days"

if __name__ == "__main__":
    if deactivate_plan(PLAN_NAME):
        print(f"Deactivated: {PLAN_NAME}")
    else:
        print(f"No plan found named '{PLAN_NAME}' (already deactivated or renamed?).")
