# The Hive

The Hive is a Telegram bot that sells internet data vouchers (for example, **5GB for 30 days at N1,000**) and delivers them automatically. A customer opens the bot, picks a plan, pays through Bachs Pay, and the voucher is sent straight to their Telegram chat as soon as the payment is confirmed. No manual checking, no waiting on an admin.

## What it does

1. The customer sends `/start` and sees the available data plans.
2. They pick a plan and tap **Pay Now**, which opens a secure Bachs Pay checkout.
3. Bachs Pay confirms the payment to the bot (via webhook).
4. The bot takes a voucher from the stock pool and sends it to the customer in the chat.
5. The sale is recorded, and stock levels update automatically.

If a payment is not detected in time, the customer is shown a payment reference (e.g. `hive_xxxxxxxxxxxx`) they can send to support.

## Features

- Browse and buy data plans directly inside Telegram
- Automated payment processing via Bachs Pay, with instant voucher delivery
- Voucher pool management with stock tracking
- Customer and transaction records stored in SQLite
- Admin panel: sales summary, stock levels, voucher uploads
- CSV import for bulk voucher and customer data
- Usage estimator to help customers pick the right plan
- Built-in support contact details so customers can get help with failed payments

## Tech Stack

- Python 3
- python-telegram-bot 21.4 (with job-queue)
- python-dotenv
- requests
- SQLite
- Bachs Pay API
- Hosted on a DigitalOcean Droplet (Nginx + HTTPS for payment webhooks)

## Getting Started

1. Clone the repo
   ```bash
   git clone https://github.com/datboilondon/the-hive-telegram-bot.git
   cd the-hive-telegram-bot
   ```
2. Create a virtual environment and install dependencies

   Windows:
   ```bash
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
   Linux / DigitalOcean Droplet:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in your values

   Windows:
   ```bash
   copy .env.example .env
   ```
   Linux:
   ```bash
   cp .env.example .env
   ```
4. Seed the database with plans
   ```bash
   python -m scripts.seed_plans
   ```
5. Run the bot
   ```bash
   python bot.py
   ```

## Configuration

| Variable | Description |
|----------|-------------|
| `BOT_TOKEN` | Token from @BotFather |
| `ADMIN_IDS` | Comma-separated Telegram user IDs allowed to use admin commands |
| `BACHS_API_KEY` | API key from your Bachs dashboard (use the **live** key in production, the **sandbox** key for testing) |
| `BACHS_WEBHOOK_SECRET` | Signing secret shown when you add a webhook endpoint (used to verify that confirmations really come from Bachs Pay) |
| `SUPPORT_CONTACTS` | Support phone number(s) shown to customers in `/help` and on failed-payment messages |
| `DB_PATH` | SQLite database filename (default `hive.db`) |

> Never commit your `.env` file or paste live keys into chats, issues, or screenshots.

## Going Live (Payments)

The bot can only confirm payments if Bachs Pay can reach it. Before switching to live keys:

1. **Point a domain at your server.** Payment webhooks need an HTTPS URL, not a bare IP. Add an A record to your Droplet's IP, or use a tunnel such as Cloudflare Tunnel.
2. **Set up HTTPS** on the Droplet (Nginx + Let's Encrypt/Certbot).
3. **Register the webhook.** In the Bachs dashboard, go to **Developer Portal > Webhooks > Add endpoint** and enter your URL, for example `https://yourdomain.com/webhook/bachs`. Subscribe to the payment success event.
4. **Copy the webhook signing secret** into `BACHS_WEBHOOK_SECRET` in `.env`.
5. **Test in sandbox first** with the sandbox API key, then switch `BACHS_API_KEY` to the live key.
6. **Restart the bot** and make a small real purchase to confirm the voucher is delivered.

You can check delivery attempts and errors under **Developer Portal > Events / Logs** in the Bachs dashboard.

## Commands

**Users**
- `/start` - open the main menu and browse plans
- `/help` - show support contact details

**Admins**
- `/admin` - open the admin panel

## Project Structure

```
bot.py              Main entry point and handlers
admin.py            Admin panel logic
bachs_pay.py        Payment integration and webhook handling
config.py           Loads environment variables
customers.py        Customer records
transactions.py     Transaction records
voucher_pool.py     Voucher stock management
usage_estimator.py  Plan recommendation helper
db.py               Database setup and helpers
scripts/            One-off setup and maintenance scripts
```

## Troubleshooting

| Problem | Likely cause |
|---------|--------------|
| "We didn't detect a payment for this order in time" even though the customer paid | No webhook registered in Bachs, webhook URL unreachable, or the bot is using the wrong (sandbox vs live) key |
| Webhook shows errors in Bachs Logs | Wrong URL, no HTTPS, or the bot process is down |
| Voucher not delivered | Voucher stock is empty, so upload more via the admin panel |

## Screenshots

(Add 2-3 screenshots here, with customer details blurred.)

## License

MIT