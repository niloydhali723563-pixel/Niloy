# Telegram Channel Join + Password Delivery Bot

Admin ID: 8665018437

Users send /start, join both channels, then press Verify Membership. If both memberships are confirmed, the bot sends the current password privately.

Admin commands:
- /setpassword NEW_PASSWORD
- /changepassword NEW_PASSWORD
- /stats

Render:
Build: pip install -r requirements.txt
Start: uvicorn app:api --host 0.0.0.0 --port $PORT
Environment: BOT_TOKEN and WEBHOOK_SECRET.

Add the bot as administrator in both channels so it can check membership.

Storage warning: SQLite on Render Free is ephemeral and can be lost on restart/redeploy/spin-down. Use PostgreSQL for durable storage. The password is stored in the database because the bot needs to send it to users; protect database access.
