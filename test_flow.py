from bachs_pay import initialize_transaction, verify_transaction

result = initialize_transaction("test@thehive.ng", 100)
print("Pay here:", result["authorization_url"])
print("Checkout ID:", result["checkout_id"])

input("\nPay it in your browser, then press Enter here to check...")

status = verify_transaction(result["checkout_id"])
print(status)
