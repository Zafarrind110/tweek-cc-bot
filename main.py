import os
import logging
from threading import Thread
from functools import lru_cache
from flask import Flask
import telebot
from telebot import types
from deep_translator import GoogleTranslator

logging.basicConfig(level=logging.INFO)
TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)

# Telegram language codes are used where possible. Users can also send /language
# followed by a language code, e.g. /language fr or /language ur.
BASE = {
    "welcome": "Welcome to <b>Tweek CC</b>! Choose an option below.",
    "packages": "📦 Packages",
    "payment": "💳 Payments",
    "subs": "🔁 Subscriptions",
    "updates": "📢 Updates",
    "support": "🎧 Customer Support",
    "language": "🌐 Language",
    "ask": "Please send your message/details. Our team will review it.",
    "sent": "Thanks! Your request has been received.",
    "no_updates": "No updates have been posted yet.",
    "choose": "Send /language followed by your language code (example: /language fr).",
    "invalid": "Sorry, that language could not be set. Try a two-letter language code, such as en, ur, ar, fr, es, de, tr or zh-CN.",
    "admin": "New request from {name} (@{username}, ID {uid})\nCategory: {category}\n\n{message}",
}
LANG_NAMES = {
    "en": "English", "ur": "Urdu", "ar": "Arabic", "es": "Spanish",
    "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
    "ru": "Russian", "tr": "Turkish", "zh-CN": "Chinese (Simplified)",
    "zh-TW": "Chinese (Traditional)", "ja": "Japanese", "ko": "Korean",
    "hi": "Hindi", "bn": "Bengali", "id": "Indonesian", "ms": "Malay",
    "fa": "Persian", "ps": "Pashto", "pa": "Punjabi", "uk": "Ukrainian",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "no": "Norwegian",
    "da": "Danish", "fi": "Finnish", "el": "Greek", "he": "Hebrew",
    "th": "Thai", "vi": "Vietnamese", "sw": "Swahili"
}
user_lang = {}
pending = {}

def normalize_lang(code):
    code = (code or "en").replace("_", "-")
    if code in LANG_NAMES:
        return code
    short = code.split("-")[0]
    return short if short in LANG_NAMES else "en"

@lru_cache(maxsize=2048)
def translate(text, target):
    if target == "en":
        return text
    try:
        return GoogleTranslator(source="auto", target=target).translate(text)
    except Exception as exc:
        logging.warning("Translation failed for %s: %s", target, exc)
        return text

def tr(key, uid):
    target = user_lang.get(uid, "en")
    return translate(BASE[key], target)

def main_keyboard(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(tr("packages", uid), tr("payment", uid))
    kb.row(tr("subs", uid), tr("updates", uid))
    kb.row(tr("support", uid), tr("language", uid))
    return kb

def send_menu(chat_id, uid):
    bot.send_message(chat_id, tr("welcome", uid), reply_markup=main_keyboard(uid))

@bot.message_handler(commands=["start", "menu"])
def start(message):
    uid = message.from_user.id
    # Detect preferred Telegram app language automatically on first use.
    user_lang.setdefault(uid, normalize_lang(getattr(message.from_user, "language_code", "en")))
    send_menu(message.chat.id, uid)

@bot.message_handler(commands=["language"])
def language_cmd(message):
    parts = message.text.split(maxsplit=1)
    if len(parts) == 1:
        bot.send_message(message.chat.id, tr("choose", message.from_user.id))
        return
    code = parts[1].strip()
    try:
        # Validate language code against translation provider.
        translated = GoogleTranslator(source="auto", target=code).translate("Hello")
        if not translated:
            raise ValueError("Unsupported language")
        user_lang[message.from_user.id] = code
        bot.send_message(message.chat.id, "Language updated: " + code, reply_markup=main_keyboard(message.from_user.id))
    except Exception:
        bot.send_message(message.chat.id, tr("invalid", message.from_user.id))

@bot.message_handler(commands=["packages", "payment", "subscriptions", "updates", "support", "help"])
def commands(message):
    uid = message.from_user.id
    mapping = {
        "/packages": "packages", "/payment": "payment",
        "/subscriptions": "subs", "/updates": "updates",
        "/support": "support", "/help": "support"
    }
    category = mapping.get(message.text.split()[0])
    if category == "updates":
        bot.send_message(message.chat.id, tr("no_updates", uid), reply_markup=main_keyboard(uid))
    else:
        pending[uid] = category
        bot.send_message(message.chat.id, tr("ask", uid))

@bot.message_handler(func=lambda m: True, content_types=["text"])
def handle_text(message):
    uid = message.from_user.id
    if message.text.startswith("/language"):
        language_cmd(message)
        return
    labels = {
        tr("packages", uid): "packages",
        tr("payment", uid): "payment",
        tr("subs", uid): "subs",
        tr("support", uid): "support",
        tr("updates", uid): "updates",
    }
    if message.text in labels:
        category = labels[message.text]
        if category == "updates":
            bot.send_message(message.chat.id, tr("no_updates", uid), reply_markup=main_keyboard(uid))
        else:
            pending[uid] = category
            bot.send_message(message.chat.id, tr("ask", uid))
        return
    if message.text == tr("language", uid):
        bot.send_message(message.chat.id, tr("choose", uid))
        return

    category = pending.get(uid)
    if not category:
        send_menu(message.chat.id, uid)
        return

    if ADMIN_ID:
        name = message.from_user.full_name
        username = message.from_user.username or "no_username"
        admin_text = BASE["admin"].format(
            name=name, username=username, uid=uid,
            category=category, message=message.text
        )
        # Admin receives original customer message; translate if desired in a later version.
        bot.send_message(ADMIN_ID, admin_text)
    bot.send_message(message.chat.id, tr("sent", uid), reply_markup=main_keyboard(uid))
    pending.pop(uid, None)

@app.get("/")
def health():
    return "Tweek CC bot is running", 200

if __name__ == "__main__":
    Thread(target=lambda: app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000"))), daemon=True).start()
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
