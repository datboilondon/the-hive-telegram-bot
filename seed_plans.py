"""
seed_plans.py
Creates all the standard voucher plans in the database. Safe to run more
than once - it skips any plan that already exists by name.

Run with:
    python seed_plans.py
"""

from voucher_pool import add_plan, get_plan_by_name, list_active_plans

# (name, price_naira, duration_hours, data_cap_mb)
# All plans last 30 days = 720 hours. data_cap_mb = None means unlimited data.
PLANS = [
    ("1GB - 30 Days", 300, 720, 1000),
    ("5GB - 30 Days", 1000, 720, 5000),
    ("20GB - 30 Days", 3000, 720, 20000),
    ("40GB - 30 Days", 5000, 720, 40000),
    ("90GB - 30 Days", 10000, 720, 90000),
    ("250GB - 30 Days", 20000, 720, 250000),
]


def seed():
    created = 0
    skipped = 0
    for name, price, hours, cap in PLANS:
        if get_plan_by_name(name):
            print(f"Skipping (already exists): {name}")
            skipped += 1
            continue
        add_plan(name, price_naira=price, duration_hours=hours, data_cap_mb=cap)
        print(f"Created: {name} - N{price:,}")
        created += 1

    print(f"\nDone. Created {created}, skipped {skipped} (already existed).")
    print("\nAll active plans now in the database:")
    for p in list_active_plans():
        cap = f"{p['data_cap_mb']}MB" if p["data_cap_mb"] else "Unlimited"
        print(f"  - {p['name']}: N{p['price_naira']:,} | {cap}")


if __name__ == "__main__":
    seed()
