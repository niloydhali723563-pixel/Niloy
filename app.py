import os, sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, Request, HTTPException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatMemberStatus
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

BOT_TOKEN=os.getenv("BOT_TOKEN","").strip()
WEBHOOK_SECRET=os.getenv("WEBHOOK_SECRET","").strip()
ADMIN_ID=8665018437
DB_FILE=os.getenv("DB_FILE","bot_data.sqlite3")
CHANNELS=[
 {"id":-1005985049843,"url":"https://t.me/+0zV-7IdWAiYwMTM1","title":"Channel 1"},
 {"id":-1006082968836,"url":"https://t.me/+BotfS8y-B8FhOWVl","title":"Channel 2"},
]
if not BOT_TOKEN or not WEBHOOK_SECRET:
 raise RuntimeError("Set BOT_TOKEN and WEBHOOK_SECRET in Render Environment Variables.")

def connect(): return sqlite3.connect(DB_FILE)
def init_db():
 with connect() as d:
  d.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
  d.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY,username TEXT,joined_at TEXT NOT NULL)")
  d.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('password','')")
def get_password():
 with connect() as d:
  r=d.execute("SELECT value FROM settings WHERE key='password'").fetchone()
 return r[0] if r else ""
def set_password(p):
 with connect() as d: d.execute("UPDATE settings SET value=? WHERE key='password'",(p,))
def save_user(u):
 with connect() as d:
  d.execute("""INSERT INTO users VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET username=excluded.username""",
   (u.id,u.username or "",datetime.now(timezone.utc).isoformat()))
def keyboard():
 rows=[[InlineKeyboardButton("Join "+c["title"],url=c["url"])] for c in CHANNELS]
 rows.append([InlineKeyboardButton("✅ Verify Membership",callback_data="verify")])
 return InlineKeyboardMarkup(rows)
async def membership(bot,uid):
 for c in CHANNELS:
  try:
   m=await bot.get_chat_member(c["id"],uid)
   if m.status not in {ChatMemberStatus.MEMBER,ChatMemberStatus.ADMINISTRATOR,ChatMemberStatus.OWNER}:
    return False,c["title"]
  except Exception: return False,c["title"]
 return True,""
async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
 u=update.effective_user; save_user(u)
 if u.id==ADMIN_ID:
  await update.effective_message.reply_text("👑 Admin Panel\n/setpassword YOUR_PASSWORD\n/stats")
 else:
  await update.effective_message.reply_text("স্বাগতম! নিচের দুটি Channel-এ Join করুন, তারপর Verify Membership চাপুন।",reply_markup=keyboard())
async def verify(update:Update,context:ContextTypes.DEFAULT_TYPE):
 q=update.callback_query; await q.answer(); save_user(q.from_user)
 ok,missing=await membership(context.bot,q.from_user.id)
 if not ok:
  await q.message.reply_text(f"❌ {missing}-এ Join পাওয়া যায়নি। Join করে আবার Verify করুন।",reply_markup=keyboard()); return
 p=get_password()
 if not p:
  await q.message.reply_text("✅ Membership verified, কিন্তু Admin এখনো Password সেট করেননি। পরে আবার চেষ্টা করুন।"); return
 await q.message.reply_text(f"🎉 দুটি Channel-এ Join Verify হয়েছে!\n\n🔐 Password: {p}")
async def setpassword(update:Update,context:ContextTypes.DEFAULT_TYPE):
 if update.effective_user.id!=ADMIN_ID:
  await update.effective_message.reply_text("⛔ Admin only."); return
 if not context.args:
  await update.effective_message.reply_text("ব্যবহার: /setpassword YOUR_NEW_PASSWORD"); return
 p=" ".join(context.args).strip()
 if len(p)<4 or len(p)>200:
  await update.effective_message.reply_text("Password 4-200 অক্ষরের মধ্যে দিন।"); return
 set_password(p)
 await update.effective_message.reply_text("✅ Password পরিবর্তন হয়েছে। এখন থেকে Verify করা User-রা নতুন Password পাবে।")
async def stats(update:Update,context:ContextTypes.DEFAULT_TYPE):
 if update.effective_user.id!=ADMIN_ID:
  await update.effective_message.reply_text("⛔ Admin only."); return
 with connect() as d: n=d.execute("SELECT COUNT(*) FROM users").fetchone()[0]
 await update.effective_message.reply_text(f"📊 মোট Bot Users: {n}")

bot=Application.builder().token(BOT_TOKEN).updater(None).build()
bot.add_handler(CommandHandler("start",start))
bot.add_handler(CommandHandler("setpassword",setpassword))
bot.add_handler(CommandHandler("changepassword",setpassword))
bot.add_handler(CommandHandler("stats",stats))
bot.add_handler(CallbackQueryHandler(verify,pattern="^verify$"))

@asynccontextmanager
async def lifespan(api:FastAPI):
 init_db(); await bot.initialize(); await bot.start()
 url=os.getenv("RENDER_EXTERNAL_URL","").rstrip("/")
 if not url: raise RuntimeError("RENDER_EXTERNAL_URL missing")
 await bot.bot.set_webhook(url+"/telegram",secret_token=WEBHOOK_SECRET,allowed_updates=Update.ALL_TYPES)
 yield
 await bot.bot.delete_webhook(); await bot.stop(); await bot.shutdown()
api=FastAPI(lifespan=lifespan)
@api.get("/")
async def home(): return {"status":"running"}
@api.post("/telegram")
async def webhook(request:Request):
 if request.headers.get("X-Telegram-Bot-Api-Secret-Token","")!=WEBHOOK_SECRET:
  raise HTTPException(status_code=403,detail="Invalid secret")
 await bot.process_update(Update.de_json(await request.json(),bot.bot))
 return {"ok":True}
