"""
import_csv.py
Quick command-line tool to import a batch of voucher codes from a CSV
into a specific plan's pool. Use this whenever you have a new CSV of
codes to add.

Usage:
    python import_csv.py "vouchers.csv" "5GB - 30 Days"

If your CSV's code column isn't literally named "code", pass the real
column name as a third argument, e.g.:
    python import_csv.py "vouchers.csv" "5GB - 30 Days" "Voucher Code"
"""

import sys

from voucher_pool import import_vouchers_from_csv, list_active_plans


def main():
    if len(sys.argv) < 3:
        print('Usage: python import_csv.py "<csv_file>" "<plan name>" [code_column]')
        print("\nAvailable plans:")
        for p in list_active_plans():
            print(f"  - {p['name']}")
        return

    filepath = sys.argv[1]
    plan_name = sys.argv[2]
    code_column = sys.argv[3] if len(sys.argv) > 3 else "code"

    try:
        imported, skipped = import_vouchers_from_csv(filepath, plan_name, code_column)
        print(f"Imported: {imported} new vouchers")
        print(f"Skipped (duplicates): {skipped}")
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    main()
