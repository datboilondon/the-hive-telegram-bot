"""
paystack.py
Handles creating payment links and verifying whether a payment succeeded.

Flow:
1. Customer picks a plan in the bot
2. initialize_transaction() creates a unique payment link for that amount
3. Bot sends the link to the customer
4. Customer pays on Paystack's page
5. Bot calls verify_transaction() to confirm before dispensing a voucher
   (bot.py will poll this a few times after the customer says "I've paid")
"""

import uuid

import requests

import config

BASE_URL = "https://api.paystack.co"


def _headers():
    return {
        "Authorization": f"Bearer {config.PAYSTACK_SECRET_KEY}",
        "Content-Type": "application/json",
    }


def generate_reference():
    """Creates a unique transaction reference to tie a payment to an order."""
    return f"hive_{uuid.uuid4().hex[:12]}"


def initialize_transaction(email, amount_naira, reference=None):
    """
    Creates a Paystack payment session.

    email: customer's email (Paystack requires one; if you don't collect
           it from Telegram users, a placeholder like "customer@thehive.ng"
           works fine for test mode)
    amount_naira: price in whole Naira (e.g. 1000 for N1,000)
    reference: optional; auto-generated if not provided

    Returns a dict: {"authorization_url": ..., "reference": ...}
    Raises an exception if Paystack rejects the request.
    """
    reference = reference or generate_reference()

    payload = {
        "email": email,
        "amount": amount_naira * 100,  # Paystack expects amount in kobo
        "reference": reference,
    }

    response = requests.post(
        f"{BASE_URL}/transaction/initialize",
        json=payload,
        headers=_headers(),
        timeout=15,
    )
    data = response.json()

    if not data.get("status"):
        raise RuntimeError(f"Paystack init failed: {data.get('message')}")

    return {
        "authorization_url": data["data"]["authorization_url"],
        "reference": data["data"]["reference"],
    }


def verify_transaction(reference):
    """
    Checks whether a payment was completed successfully.

    Returns a dict: {"success": bool, "amount_naira": int, "status": str}
    """
    response = requests.get(
        f"{BASE_URL}/transaction/verify/{reference}",
        headers=_headers(),
        timeout=15,
    )
    data = response.json()

    if not data.get("status"):
        return {"success": False, "amount_naira": 0, "status": "error"}

    tx = data["data"]
    paystack_status = tx.get("status")  # "success", "failed", "abandoned"

    return {
        "success": paystack_status == "success",
        "amount_naira": tx.get("amount", 0) // 100,
        "status": paystack_status,
    }


if __name__ == "__main__":
    # Quick manual test: creates a real test-mode payment link for N100.
    result = initialize_transaction("test@thehive.ng", 100)
    print("Payment link:", result["authorization_url"])
    print("Reference:", result["reference"])
    print("\nOpen that link, use Paystack's test card to pay, then run:")
    print(f'  python -c "from paystack import verify_transaction; print(verify_transaction(\'{result["reference"]}\'))"')
