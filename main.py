import asyncio
import httpx
import re
import logging
from fastapi import FastAPI
from groq import Groq

import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# ================== SOZLAMALAR ==================

if not TELEGRAM_TOKEN or not GROQ_API_KEY:
    raise ValueError("TOKEN yoki API KEY topilmadi (.env ishlat!)")

TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
DEEPSEEK_MODEL = "llama-3.1-8b-instant"
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

groq_client = Groq(api_key=GROQ_API_KEY)

# Har user uchun xotira
user_conversations: dict[int, list] = {}

# ================== TELEGRAM FUNKSIYALAR ==================

async def send_message(chat_id: int, text: str):
    async with httpx.AsyncClient() as client:
        try:
            await client.post(
                f"{TELEGRAM_API_URL}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            )
        except:
            await client.post(
                f"{TELEGRAM_API_URL}/sendMessage",
                json={"chat_id": chat_id, "text": text},
                timeout=10,
            )


async def send_typing(chat_id: int):
    async with httpx.AsyncClient() as client:
        await client.post(
            f"{TELEGRAM_API_URL}/sendChatAction",
            json={"chat_id": chat_id, "action": "typing"},
        )

# ================== AI ==================

def ask_ai(user_id: int, text: str) -> str:
    if user_id not in user_conversations:
        user_conversations[user_id] = []

    user_conversations[user_id].append({"role": "user", "content": text})

    response = groq_client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {
                "role": "system",
                "content": "Qisqa, aniq va foydali javob ber."
            }
        ] + user_conversations[user_id],
        max_tokens=1000,
    )

    reply = response.choices[0].message.content

    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()

    user_conversations[user_id].append({"role": "assistant", "content": reply})

    # limit
    if len(user_conversations[user_id]) > 20:
        user_conversations[user_id] = user_conversations[user_id][-20:]

    return reply

# ================== MESSAGE HANDLER ==================

async def handle_update(update: dict):
    message = update.get("message")
    if not message:
        return

    chat_id = message["chat"]["id"]
    text = message.get("text", "")

    if not text:
        return

    # COMMANDS
    if text == "/start":
        user_conversations[chat_id] = []
        await send_message(chat_id, "Salom! Savolingizni yuboring 🚀")
        return

    if text == "/clear":
        user_conversations[chat_id] = []
        await send_message(chat_id, "Tozalandi ✅")
        return

    if text == "/model":
        await send_message(chat_id, f"Model: {DEEPSEEK_MODEL}")
        return

    # NORMAL CHAT
    await send_typing(chat_id)

    try:
        reply = ask_ai(chat_id, text)
        await send_message(chat_id, reply)
    except Exception as e:
        logger.error(e)
        await send_message(chat_id, "Xatolik yuz berdi ❌")

# ================== POLLING ==================

offset = 0

async def polling():
    global offset

    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            try:
                res = await client.get(
                    f"{TELEGRAM_API_URL}/getUpdates",
                    params={"offset": offset, "timeout": 20},
                )

                data = res.json()

                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    await handle_update(update)

            except Exception as e:
                logger.error(f"Polling error: {e}")
                await asyncio.sleep(2)

# ================== FASTAPI ==================

app = FastAPI()

@app.get("/")
async def root():
    return {"status": "running"}

@app.on_event("startup")
async def startup():
    asyncio.create_task(polling())