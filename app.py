import os
import sqlite3
import hashlib
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request, HTTPException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatMemberStatus
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = 8665018437
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
DB_FILE = os.getenv("DB_FILE", "bot_data.sqlite3")
PBKDF2_ITERATIONS = 310_000

CHANNELS = [
    {"id": -1005985049843, "url": "https://t.me/+0zV-7IdWAiYwMTM1", "title": "Channel 1"},
    {"id": -1006082968836, "url": "https://t.me/+BotfS8y-B8FhOWVl", "title": "Channel 2"},
]

if not BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in Render Environment Variables.")
if not WEBHOOK_SECRET:
    raise RuntimeError("Set WEBHOOK_SECRET in Render Environment Variables (a-z, A-Z, 0-9, _ or -; 1-256 chars).")

def connect():
    return sqlite3.connect(DB_FILE)

def init_db():
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT, joined_at TEXT NOT NULL,
            password_version INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS password_data (
            id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB NOT NULL,
            password_hash BLOB NOT NULL, version INTEGER NOT NULL)""")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('password_version','0')")

def password_version():
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key='password_version'").fetchone()
    return int(row[0]) if row else 0

def set_password(password):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    version = password_version() + 1
    with connect() as db:
        db.execute("""INSERT INTO password_data(id,salt,password_hash,version)
            VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET
            salt=excluded.salt,password_hash=excluded.password_hash,version=excluded.version""",
            (salt, digest, version))
        db.execute("UPDATE settings SET value=? WHERE key='password_version'", (str(version),))
    return version

def check_password(password):
    with connect() as db:
        row = db.execute("SELECT salt,password_hash FROM password_data WHERE id=1").fetchone()
    if not row:
        return False
    salt, saved = row
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return hmac.compare_digest(candidate, saved)

def save_user(user_id, username):
    with connect() as db:
        db.execute("""INSERT INTO users(user_id,username,joined_at,password_version)
            VALUES(?,?,?,0) ON CONFLICT(user_id) DO UPDATE SET username=excluded.username""",
            (user_id, username or "", datetime.now(timezone.utc).isoformat()))

def grant_access(user_id):
    with connect() as db:
        db.execute("UPDATE users SET password_version=? WHERE user_id=?",
                   (password_version(), user_id))

def has_access(user_id):
    version = password_version()
    if version == 0:
        return False
    with connect() as db:
        row = db.execute("SELECT password_version FROM users WHERE user_id=?", (user_id,)).fetchone()
    return bool(row and row[0] == version)

def join_keyboard():
    rows = [[InlineKeyboardButton(f"Join {c['title']}", url=c["url"])] for c in CHANNELS]
    rows.append([InlineKeyboardButton("✅ Verify Membership", callback_data="verify")])
    return InlineKeyboardMarkup(rows)

async def membership_ok(bot, user_id):
    for channel in CHANNELS:
        try:
            member = await bot.get_chat_member(channel["id"], user_id)
            if member.status not in {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}:
                return False, channel["title"]
        except Exception:
            return False, channel["title"]
    return True, ""

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user.id, user.username)
    if user.id == ADMIN_ID:
        await update.effective_message.reply_text(
            "Admin panel\n/setpassword YOUR_NEW_PASSWORD\n/stats")
    elif has_access(user.id):
        await update.effective_message.reply_text("✅ Your access is active.")
    else:
        context.user_data.pop("awaiting_password", None)
        await update.effective_message.reply_text(
            "প্রথমে দুটি Channel-এ Join করুন, তারপর Verify Membership চাপুন।",
            reply_markup=join_keyboard())

async def verify_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    if uid == ADMIN_ID:
        await query.message.reply_text("✅ Admin access active.")
        return
    ok, missing = await membership_ok(context.bot, uid)
    if not ok:
        await query.message.reply_text(
            f"❌ {missing}-এ Join পাওয়া যায়নি। Join করে আবার Verify করুন।",
            reply_markup=join_keyboard())
        return
    context.user_data["awaiting_password"] = True
    await query.message.reply_text("✅ Membership verified. এখন Admin-এর দেওয়া Password পাঠান।")

async def setpassword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.effective_message.reply_text("⛔ Admin only.")
        return
    if not context.args:
        await update.effective_message.reply_text("ব্যবহার: /setpassword YOUR_NEW_PASSWORD")
        return
    password = " ".join(context.args).strip()
    if len(password) < 6:
        await update.effective_message.reply_text("Password কমপক্ষে 6 অক্ষরের হতে হবে।")
        return
    version = set_password(password)
    await update.effective_message.reply_text(
        f"✅ Password updated (version {version}). আগের access বাতিল হয়েছে।")

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.effective_message.reply_text("⛔ Admin only.")
        return
    with connect() as db:
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        active = db.execute("SELECT COUNT(*) FROM users WHERE password_version=?",
                            (password_version(),)).fetchone()[0] if password_version() else 0
    await update.effective_message.reply_text(f"📊 Users: {total}\nActive access: {active}")

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.effective_message
    if not user or not msg or not msg.text:
        return
    save_user(user.id, user.username)
    if user.id == ADMIN_ID:
        await msg.reply_text("Admin commands:\n/setpassword YOUR_NEW_PASSWORD\n/stats")
        return
    if has_access(user.id):
        await msg.reply_text("✅ Your access is active.")
        return
    if not context.user_data.get("awaiting_password"):
        await msg.reply_text("আগে দুটি Channel Join করে Verify করুন।", reply_markup=join_keyboard())
        return
    ok, missing = await membership_ok(context.bot, user.id)
    if not ok:
        context.user_data["awaiting_password"] = False
        await msg.reply_text(f"❌ {missing}-এ Membership পাওয়া যায়নি।",
                             reply_markup=join_keyboard())
        return
    if check_password(msg.text.strip()):
        grant_access(user.id)
        context.user_data["awaiting_password"] = False
        await msg.reply_text("🎉 Password সঠিক! তোমার Access চালু হয়েছে।")
    else:
        await msg.reply_text("❌ ভুল Password। আবার চেষ্টা করো।")

async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("awaiting_password", None)
    await update.effective_message.reply_text("Cancelled. /start চাপুন।")

telegram_app = Application.builder().token(BOT_TOKEN).updater(None).build()
telegram_app.add_handler(CommandHandler("start", start_cmd))
telegram_app.add_handler(CommandHandler("setpassword", setpassword_cmd))
telegram_app.add_handler(CommandHandler("changepassword", setpassword_cmd))
telegram_app.add_handler(CommandHandler("stats", stats_cmd))
telegram_app.add_handler(CommandHandler("cancel", cancel_cmd))
telegram_app.add_handler(CallbackQueryHandler(verify_cmd, pattern="^verify$"))
telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await telegram_app.initialize()
    await telegram_app.start()
    public_url = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not public_url:
        raise RuntimeError("RENDER_EXTERNAL_URL was not provided by Render.")
    await telegram_app.bot.set_webhook(
        url=f"{public_url}/telegram",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=Update.ALL_TYPES,
    )
    yield
    await telegram_app.bot.delete_webhook()
    await telegram_app.stop()
    await telegram_app.shutdown()

api = FastAPI(lifespan=lifespan)

@api.get("/")
async def home():
    return {"status": "running", "service": "telegram-membership-password-bot"}

@api.post("/telegram")
async def telegram_webhook(request: Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    payload = await request.json()
    update = Update.de_json(payload, telegram_app.bot)
    await telegram_app.process_update(update)
    return {"ok": True}
