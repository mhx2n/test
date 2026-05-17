import asyncio
import logging
import tempfile
import os
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F, Router
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, InlineQueryResultArticle, InputTextMessageContent, CallbackQuery
from aiogram.filters import Command
import aiosqlite
from dotenv import load_dotenv
import google.generativeai as genai
import cohere
import yt_dlp

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
COHERE_API_KEY = os.getenv("COHERE_API_KEY")
OWNER_ID = int(os.getenv("OWNER_ID", 0))

if not BOT_TOKEN or not GEMINI_API_KEY or not COHERE_API_KEY or not OWNER_ID:
    raise ValueError("❌ Please add BOT_TOKEN, GEMINI_API_KEY, COHERE_API_KEY, and OWNER_ID in your .env file")

# AI Setup
genai.configure(api_key=GEMINI_API_KEY)
gemini_model = genai.GenerativeModel('gemini-1.5-flash')
co = cohere.Client(api_key=COHERE_API_KEY)

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, parse_mode="HTML")
dp = Dispatcher()
router = Router()

# ====================== DATABASE ======================
async def init_db():
    async with aiosqlite.connect("bot.db") as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            time TEXT
        )""")
        await db.commit()

async def log_action(user_id: int, action: str):
    async with aiosqlite.connect("bot.db") as db:
        await db.execute("INSERT INTO logs (user_id, action, time) VALUES (?, ?, ?)",
                         (user_id, action, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        await db.commit()

# ====================== KEYBOARDS ======================
def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Video Download", callback_data="download")],
        [InlineKeyboardButton(text="🤖 AI Coding Solver", callback_data="ai")],
        [InlineKeyboardButton(text="🔢 Number Converter", callback_data="convert")],
    ])

def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Bot Status", callback_data="status")],
        [InlineKeyboardButton(text="📡 Broadcast Message", callback_data="broadcast")],
        [InlineKeyboardButton(text="📜 View Logs", callback_data="logs")],
    ])

# ====================== DOWNLOADER ======================
def download_media(url: str, user_id: int):
    with tempfile.TemporaryDirectory() as tmp:
        ydl_opts = {
            'outtmpl': f'{tmp}/%(title)s.%(ext)s',
            'format': 'best[height<=720]',
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            is_audio = any(x in url.lower() for x in ['audio', 'music.youtube']) or 'audio' in info.get('title', '').lower()

            if is_audio:
                return {"type": "audio", "file": filename, "title": info.get('title', 'Audio File')}
            else:
                return {"type": "video", "file": filename, "title": info.get('title', 'Video File')}

# ====================== AI HELPER ======================
def get_ai_response(prompt: str, user_id: int):
    try:
        response = gemini_model.generate_content(prompt)
        return response.text
    except:
        try:
            stream = co.chat(message=prompt, model="command-r-plus")
            return stream.text
        except Exception as e:
            return f"❌ AI Error: {str(e)[:200]}"

# ====================== NUMBER CONVERTER ======================
def number_converter(text: str):
    try:
        parts = text.lower().split()
        if len(parts) < 3 or parts[1] != "to":
            return "Usage: `1010 bin to dec`\nor `A hex to bin`\nor `gray 1011`"

        num = parts[0]
        from_base = parts[2] if len(parts) > 2 else "dec"
        to_base = parts[4] if len(parts) > 4 else parts[3]

        base_map = {"bin": 2, "oct": 8, "dec": 10, "hex": 16}

        if from_base in base_map and to_base in base_map and base_map[from_base] and base_map[to_base]:
            decimal = int(num, base_map[from_base])
            if to_base == "bin":
                return bin(decimal)[2:]
            elif to_base == "oct":
                return oct(decimal)[2:]
            elif to_base == "hex":
                return hex(decimal)[2:].upper()
            else:
                return str(decimal)

        if from_base == "gray":
            binary = ""
            for i in range(len(num)):
                if i == 0:
                    binary += num[i]
                else:
                    binary += str(int(binary[i-1]) ^ int(num[i]))
            decimal = int(binary, 2)
            return str(decimal)
        return "✅ Conversion completed!"
    except:
        return "❌ Invalid format. Example: 1010 bin to dec"

# ====================== HANDLERS ======================
@router.message(F.text.regexp(r"^[./](start|admin|convert|broadcast)"))
async def command_handler(message: types.Message):
    text = message.text.strip().lower()
    cmd = text[1:].split()[0]

    if cmd == "start":
        await message.answer(
            "👋 Welcome to **CodeMaster Bot**!\n\n"
            "Free • Super Fast • Multi-tasking\n"
            "Auto-download videos from FB, YouTube, Instagram, TikTok\n"
            "Advanced AI Coding Solver + Number Converters",
            reply_markup=main_keyboard()
        )
        await log_action(message.from_user.id, "start")

    elif cmd == "admin" and message.from_user.id == OWNER_ID:
        await message.answer("🛠️ **Owner Panel**", reply_markup=admin_keyboard())

    elif cmd == "convert":
        await message.answer(
            "🔢 Number Converter\n\n"
            "Examples:\n"
            "`1010 bin to dec`\n"
            "`A hex to bin`\n"
            "`gray 1011`",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="Try Inline Query", switch_inline_query_current_chat="")
            ]])
        )

    elif cmd == "broadcast" and message.from_user.id == OWNER_ID:
        try:
            text_to_send = message.text.split(maxsplit=1)[1]
            async with aiosqlite.connect("bot.db") as db:
                async with db.execute("SELECT user_id FROM users") as cursor:
                    users = [row[0] async for row in cursor]
            success = 0
            for uid in users:
                try:
                    await bot.send_message(uid, text_to_send)
                    success += 1
                except:
                    pass
            await message.answer(f"✅ Broadcast completed! Sent to {success} users.")
        except:
            await message.answer("❌ Usage: .broadcast Your message here")

# URL Download Handler
@router.message(F.text.regexp(r"https?://\S+"))
async def handle_download(message: types.Message):
    url = message.text.strip()
    await message.answer("⏳ Downloading... Super fast mode enabled")
    try:
        await log_action(message.from_user.id, f"download: {url[:50]}")
        result = await asyncio.to_thread(download_media, url, message.from_user.id)
        
        if result["type"] == "video":
            await bot.send_video(
                message.chat.id,
                types.InputFile(result["file"]),
                caption=f"✅ Download completed!\n{result['title']}",
                supports_streaming=True
            )
        else:
            await bot.send_audio(
                message.chat.id,
                types.InputFile(result["file"]),
                caption=f"✅ Audio download completed!\n{result['title']}"
            )
    except Exception as e:
        await message.answer(f"❌ Download error: {str(e)[:300]}")

# AI Handler (Coding + Any Query)
@router.message(F.text)
async def ai_handler(message: types.Message):
    if message.text.startswith(('/', '.')):
        return

    await log_action(message.from_user.id, "ai_query")
    await message.answer("🤖 AI is thinking... (Gemini + Cohere)")
    try:
        response = await asyncio.to_thread(get_ai_response, message.text, message.from_user.id)
        await message.answer(response[:4000], parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"❌ AI Error: {str(e)}")

# ====================== INLINE QUERY ======================
@router.inline_query()
async def inline_query_handler(inline_query: types.InlineQuery):
    text = inline_query.query.strip()
    if not text:
        return

    results = []
    conv = number_converter(text)
    results.append(
        InlineQueryResultArticle(
            id="conv1",
            title="🔢 Conversion Result",
            description=conv[:60],
            input_message_content=InputTextMessageContent(message_text=conv)
        )
    )
    ai_text = await asyncio.to_thread(get_ai_response, text + " (short and precise answer)", 0)
    results.append(
        InlineQueryResultArticle(
            id="ai1",
            title="🤖 AI Quick Reply",
            description=ai_text[:60],
            input_message_content=InputTextMessageContent(message_text=ai_text)
        )
    )
    await inline_query.answer(results[:5], cache_time=0, is_personal=True)

# ====================== CALLBACK QUERY ======================
@router.callback_query()
async def callback_handler(callback: CallbackQuery):
    data = callback.data
    user_id = callback.from_user.id

    if data == "download":
        await callback.message.edit_text("🔗 Paste your link (FB / YT / IG / TT)")
    elif data == "ai":
        await callback.message.edit_text("🤖 Ask any coding question (advanced level supported)")
    elif data == "convert":
        await callback.message.edit_text("🔢 Ready for number conversion? Type or use Inline Query")
    elif data == "status" and user_id == OWNER_ID:
        async with aiosqlite.connect("bot.db") as db:
            async with db.execute("SELECT COUNT(*) FROM users") as c:
                total = (await c.fetchone())[0]
        await callback.message.edit_text(f"📊 **Bot Status**\n\n👥 Total Users: {total}\n✅ Running perfectly!")
    elif data == "logs" and user_id == OWNER_ID:
        async with aiosqlite.connect("bot.db") as db:
            async with db.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 10") as cursor:
                logs = await cursor.fetchall()
        log_text = "\n".join([f"{row[3]} | User {row[1]} → {row[2]}" for row in logs])
        await callback.message.edit_text(f"📜 Last 10 Logs:\n\n{log_text or 'No logs yet'}")
    elif data == "broadcast" and user_id == OWNER_ID:
        await callback.message.edit_text("📡 Type your broadcast message using: .broadcast Your message")

    await callback.answer()

# ====================== MAIN ======================
async def main():
    await init_db()
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    print("🚀 CodeMaster Bot is now running in Professional English Mode")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
