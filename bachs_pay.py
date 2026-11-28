"""
bachs_pay.py
Bachs equivalent of paystack.py - creates a checkout link and lets bot.py
poll it until payment succeeds.

Flow (same shape as paystack.py):
1. Customer picks a plan in the bot
2. initialize_transaction() creates a unique checkout link for that amount
3. Bot sends the link to the customer
4. Customer pays on Bachs' checkout page
5. bot.py polls verify_transaction() (by checkout_id) until it succeeds
   or times out
"""

import uuid

import bachs

import config

_client = bachs.BachsClient(api_key=config.BACHS_API_KEY)


def generate_reference():
    """Creates a unique reference to tie a payment to an order."""
    return f"hive_{uuid.uuid4().hex[:12]}"


def initialize_transaction(email, amount_naira, reference=None):
    """
    Creates a Bachs checkout session.

    email: customer's email (Bachs requires one; same placeholder approach
           as paystack.py works fine for sandbox testing)
    amount_naira: price in whole Naira (e.g. 1000 for N1,000)
    reference: optional; auto-generated if not provided

    Returns a dict: {"authorization_url": ..., "reference": ..., "checkout_id": ...}
    Raises an exception if Bachs rejects the request.
    """
    reference = reference or generate_reference()

    session = _client.checkouts.create_checkout_session(
        pricing=bachs.MerchantIntent(
            currency="NGN",
            amount=f"{amount_naira:.2f}",
            price_type="fixed",
        ),
        customer=bachs.NewCustomerRequest(
            email=email,
            name=f"Telegram user {email.split('@')[0]}",
        ),
        reference=reference,
    )

    return {
        "authorization_url": session.checkout_url,
        "reference": reference,
        "checkout_id": session.checkout_id,
    }


def verify_transaction(checkout_id):
    """
    Checks whether a checkout was paid.

    checkout_id: the id returned by initialize_transaction() - NOT the
                 same as `reference`. bot.py must pass checkout_id here,
                 not the hive_... reference.

    Returns a dict: {"success": bool, "amount_naira": int, "status": str}
    """
    session = _client.checkouts.get_checkout_session(checkout_id)

    success = session.payment_status in ("paid", "succeeded") or session.status in (
        "paid",
        "succeeded",
        "complete",
    )
    amount_naira = int(float(session.amount)) if session.amount else 0

    return {
        "success": success,
        "amount_naira": amount_naira,
        "status": session.payment_status or session.status,
    }


if __name__ == "__main__":
    # Quick manual test: creates a real sandbox checkout link for N100.
    result = initialize_transaction("test@thehive.ng", 100)
    print("Payment link:", result["authorization_url"])
    print("Reference:", result["reference"])
    print("Checkout ID:", result["checkout_id"])
    print("\nOpen that link, pay with a Bachs sandbox test card, then run:")
    print(
        f'  python -c "from bachs_pay import verify_transaction; '
        f'print(verify_transaction(\'{result["checkout_id"]}\'))"'
    )
