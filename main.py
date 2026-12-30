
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

user_lang = {}
pending = {}

PACKAGES = (
    "📦 <b>TWEEK CC — PREMIUM PLANS</b>\n\n"
    "🥇 <b>GOLD</b>\n"
    "⏳ Duration: 1 Month\n"
    "💵 Price: $30\n"
    "⚙️ Options: 8\n\n"
    "💎 <b>PLATINUM</b>\n"
    "⏳ Duration: 6 Months\n"
    "💵 Price: $120\n"
    "⚙️ Options: 12\n\n"
    "👑 <b>DIAMOND</b>\n"
    "⏳ Duration: 1 Year\n"
    "💵 Price: $200\n"
    "♾️ All available features — Unlimited\n\n"
    "📩 Contact Support to upgrade."
)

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
    "choose": "Send /language followed by your language code (example: /language ur).",
    "invalid": "Sorry, that language could not be set. Try en, ur, ar, fr, es, de or tr.",
    "info": "🤖 <b>Tweek CC</b>\nYour all-in-one packages and customer support bot.",
    "wallpapers": "🖼 Premium Wallpapers\nPlease contact Support to request wallpaper access.",
    "admin": (
        "📩 <b>New Customer Request</b>\n\n"
        "Name: {name}\n"
        "Username: @{username}\n"
        "User ID: {uid}\n"
        "Category: {category}\n\n"
        "Message:\n{message}"
    ),
}

LANG_NAMES = {
    "en": "English", "ur": "Urdu", "ar": "Arabic",
    "es": "Spanish", "fr": "French", "de": "German",
    "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "tr": "Turkish", "zh-CN": "Chinese",
    "zh-TW": "Traditional Chinese", "ja": "Japanese",
    "ko": "Korean", "hi": "Hindi", "bn": "Bengali",
    "id": "Indonesian", "ms": "Malay", "fa": "Persian",
    "ps": "Pashto", "pa": "Punjabi", "uk": "Ukrainian",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish",
    "no": "Norwegian", "da": "Danish", "fi": "Finnish",
    "el": "Greek", "he": "Hebrew", "th": "Thai",
    "vi": "Vietnamese", "sw": "Swahili"
}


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
        return GoogleTranslator(
            source="auto", target=target
        ).translate(text)
    except Exception as exc:
        logging.warning("Translation failed: %s", exc)
        return text


def tr(key, uid):
    target = user_lang.get(uid, "en")
    return translate(BASE[key], target)


def main_keyboard(uid):
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )
    kb.add(
        types.KeyboardButton(tr("packages", uid)),
        types.KeyboardButton(tr("payment", uid)),
        types.KeyboardButton(tr("subs", uid)),
        types.KeyboardButton(tr("updates", uid)),
        types.KeyboardButton(tr("support", uid)),
        types.KeyboardButton(tr("language", uid))
    )
    return kb


def send_menu(chat_id, uid):
    bot.send_message(
        chat_id,
        tr("welcome", uid),
        reply_markup=main_keyboard(uid)
    )


def show_packages(chat_id, uid):
    bot.send_message(
        chat_id,
        PACKAGES,
        reply_markup=main_keyboard(uid)
    )


def send_request_prompt(message, category):
    uid = message.from_user.id
    pending[uid] = category
    bot.send_message(
        message.chat.id,
        tr("ask", uid),
        reply_markup=types.ReplyKeyboardRemove()
    )


@bot.message_handler(commands=["start", "menu"])
def start(message):
    uid = message.from_user.id
    user_lang.setdefault(
        uid,
        normalize_lang(
            getattr(message.from_user, "language_code", "en")
        )
    )
    send_menu(message.chat.id, uid)


@bot.message_handler(commands=["packages", "plan"])
def packages_cmd(message):
    show_packages(message.chat.id, message.from_user.id)


@bot.message_handler(commands=["payment"])
def payment_cmd(message):
    send_request_prompt(message, "payment")


@bot.message_handler(commands=["subscriptions"])
def subscriptions_cmd(message):
    send_request_prompt(message, "subscriptions")


@bot.message_handler(commands=["support", "help"])
def support_cmd(message):
    send_request_prompt(message, "support")


@bot.message_handler(commands=["updates"])
def updates_cmd(message):
    bot.send_message(
        message.chat.id,
        tr("no_updates", message.from_user.id),
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.message_handler(commands=["info"])
def info_cmd(message):
    bot.send_message(
        message.chat.id,
        tr("info", message.from_user.id),
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.message_handler(commands=["img"])
def wallpaper_cmd(message):
    bot.send_message(
        message.chat.id,
        tr("wallpapers", message.from_user.id),
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.message_handler(commands=["language"])
def language_cmd(message):
    parts = message.text.split(maxsplit=1)

    if len(parts) == 1:
        bot.send_message(
            message.chat.id,
            tr("choose", message.from_user.id)
        )
        return

    code = normalize_lang(parts[1].strip())

    try:
        translated = GoogleTranslator(
            source="auto", target=code
        ).translate("Hello")

        if not translated:
            raise ValueError("Unsupported language")

        user_lang[message.from_user.id] = code

        bot.send_message(
            message.chat.id,
            "🌐 Language updated: " + LANG_NAMES.get(code, code),
            reply_markup=main_keyboard(message.from_user.id)
        )

    except Exception:
        bot.send_message(
            message.chat.id,
            tr("invalid", message.from_user.id)
        )


@bot.message_handler(content_types=["text"])
def handle_text(message):
    uid = message.from_user.id
    text = message.text.strip()

    labels = {
        tr("packages", uid): "packages",
        tr("payment", uid): "payment",
        tr("subs", uid): "subscriptions",
        tr("updates", uid): "updates",
        tr("support", uid): "support",
        tr("language", uid): "language",
    }

    if text in labels:
        category = labels[text]

        if category == "packages":
            show_packages(message.chat.id, uid)
        elif category == "updates":
            bot.send_message(
                message.chat.id,
                tr("no_updates", uid),
                reply_markup=main_keyboard(uid)
            )
        elif category == "language":
            bot.send_message(
                message.chat.id,
                tr("choose", uid)
            )
        else:
            send_request_prompt(message, category)

        return

    category = pending.get(uid)

    if not category:
        send_menu(message.chat.id, uid)
        return

    if ADMIN_ID:
        name = message.from_user.full_name
        username = message.from_user.username or "no_username"

        admin_text = BASE["admin"].format(
            name=name,
            username=username,
            uid=uid,
            category=category,
            message=text
        )

        try:
            bot.send_message(ADMIN_ID, admin_text)
        except Exception:
            logging.exception("Could not forward request to admin")

    bot.send_message(
        message.chat.id,
        tr("sent", uid),
        reply_markup=main_keyboard(uid)
    )

    pending.pop(uid, None)


@app.get("/")
def health():
    return "Tweek CC bot is running", 200


if __name__ == "__main__":
    Thread(
        target=lambda: app.run(
            host="0.0.0.0",
            port=int(os.getenv("PORT", "10000"))
        ),
        daemon=True
    ).start()

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
