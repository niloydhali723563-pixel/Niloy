# Telegram Channel + Password Bot (Render Web Service)

## Features
- Requires membership in both configured Telegram channels.
- Verifies membership using `get_chat_member`.
- Admin ID: `8665018437`.
- Admin commands: `/setpassword YOUR_PASSWORD`, `/changepassword YOUR_PASSWORD`, `/stats`.
- Password is stored as a PBKDF2 hash, not plaintext.
- Changing the password revokes previously granted access.

## Deploy on Render
1. Upload these files to a GitHub repository.
2. In Render, choose **New + → Web Service** and connect the repository.
3. Render detects `render.yaml`, or use:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn app:api --host 0.0.0.0 --port $PORT`
4. Add environment variable `BOT_TOKEN` with the token from @BotFather.
5. Add `WEBHOOK_SECRET` with a long random value containing only letters, digits, `_` or `-`.
   (If using the included render.yaml, Render can generate it automatically.)
6. Deploy.

## Important Telegram setup
- Add the bot as an **administrator** in both channels. It needs permission to read membership.
- Keep the channel IDs and invite links in `app.py` unchanged unless you intentionally change channels.
- Only the configured admin Telegram user ID can change the password.

## Important free-plan storage warning
This sample uses SQLite in the service filesystem. Render Free web services have ephemeral storage, so the database can be lost after a restart, redeploy, or spin-down. For persistent users/passwords, connect a managed PostgreSQL database and change the database layer, or use a paid persistent disk. Do not assume SQLite data will survive on Render Free.

## Security
- Never publish your bot token or webhook secret.
- Set the password privately in the admin chat using `/setpassword ...`.
- Avoid sending your bot password in public groups.
