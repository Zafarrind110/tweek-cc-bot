import os
import re
import io
import sqlite3
import logging
import requests
import qrcode
import telebot

from datetime import datetime, timedelta
from flask import Flask
from telebot import types

# ==================================================
# T W E E K   C C   B O T
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

if not TOKEN or not ADMIN_ID:
    raise RuntimeError("Set BOT_TOKEN and ADMIN_ID in environment variables.")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

DB = "tweek.db"

# ==================================================
# ADD / EDIT YOUR 13 FEATURE NAMES HERE
# ==================================================

FEATURE_NAMES = """
BIN Lookup
Info
3D Secure Card Lookup
2D Non-VBV Card Lookup
Mass BIN Lookup
Stripe Auth Card Sandbox
Braintree Charge Sandbox
Plan Upgrade to VIP
Feature 9
Feature 10
Feature 11
Feature 12
Feature 13
"""

FEATURES = [
    x.strip() for x in FEATURE_NAMES.strip().splitlines()
    if x.strip()
]

if len(FEATURES) != 13:
    raise RuntimeError("Exactly 13 feature names are required.")

def slug(name):
    return re.sub(r"_+", "_", re.sub(
        r"[^a-z0-9]+", "_", name.lower()
    )).strip("_")[:32]

COMMANDS = {}

for name in FEATURES:
    cmd = slug(name)
    if not cmd or cmd in COMMANDS:
        raise RuntimeError("Duplicate or invalid feature command.")
    COMMANDS[cmd] = name

# ==================================================
# PACKAGES
# ==================================================

PACKAGES = {
    "gold": {
        "name": "Gold",
        "days": 30,
        "price": "$30",
        "features": 8
    },
    "platinum": {
        "name": "Platinum",
        "days": 180,
        "price": "$120",
        "features": 12
    },
    "diamond": {
        "name": "Diamond",
        "days": 365,
        "price": "$200",
        "features": 13
    }
}

# ==================================================
# PAYMENT WALLETS
# ==================================================

PAYMENTS = {
    "BTC": (
        "Bitcoin",
        "1B1HVW12GaERR1uvkraHXR1rCw6WE9Ymjt"
    ),
    "USDT_TRC20": (
        "USDT TRC20",
        "TUdj7WYcGGerCuLynsFxR3GzUxfd1TqiMZ"
    ),
    "USDT_BEP20": (
        "USDT BEP20",
        "0x015800a71492610b6c45916738f1982bE19463d8"
    ),
    "USDT_ERC20": (
        "USDT ERC20",
        "0x015800a71492610b6c45916738f1982bE19463d8"
    ),
    "USDC_BEP20": (
        "USDC BEP20",
        "0x015800a71492610b6c45916738f1982bE19463d8"
    ),
    "SOL": (
        "Solana",
        "8S52dv48nuxwfQMHuWUXp7cXmgWskYDBpQmKcLEtBMrn"
    ),
    "TRX": (
        "TRON",
        "TUdj7WYcGGerCuLynsFxR3GzUxfd1TqiMZ"
    )
}

# Admin sets the exact crypto amount for each package/network.
CRYPTO_AMOUNTS = {}

# ==================================================
# LANGUAGES
# ==================================================

LANGUAGES = {
    "en": "English",
    "ur": "Urdu",
    "sd": "Sindhi",
    "ar": "Arabic",
    "hi": "Hindi",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "ru": "Russian",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "tr": "Turkish",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "fa": "Persian",
    "bn": "Bengali",
    "pa": "Punjabi",
    "id": "Indonesian",
    "ms": "Malay",
    "th": "Thai",
    "vi": "Vietnamese",
    "uk": "Ukrainian",
    "sv": "Swedish",
    "no": "Norwegian",
    "da": "Danish",
    "fi": "Finnish",
    "el": "Greek",
    "he": "Hebrew",
    "ro": "Romanian",
    "cs": "Czech",
    "hu": "Hungarian",
    "sw": "Swahili",
    "fil": "Filipino"
}

# ==================================================
# DATABASE
# ==================================================

def connect():
    return sqlite3.connect(DB)

def init_db():
    con = connect()
    cur = con.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        language TEXT DEFAULT 'en',
        joined TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        package TEXT,
        method TEXT,
        amount TEXT,
        proof TEXT,
        status TEXT DEFAULT 'pending',
        created TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS subscriptions (
        user_id INTEGER PRIMARY KEY,
        package TEXT,
        expires TEXT,
        active INTEGER DEFAULT 1
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS support (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        message TEXT,
        created TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS updates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT,
        created TEXT
    )
    """)

    con.commit()
    con.close()

init_db()

# ==================================================
# USER STATE
# ==================================================

STATES = {}

def is_admin(uid):
    return uid == ADMIN_ID

def save_user(user):
    con = connect()
    con.execute("""
    INSERT OR IGNORE INTO users
    (user_id, username, first_name, joined)
    VALUES (?, ?, ?, ?)
    """, (
        user.id,
        user.username or "",
        user.first_name or "",
        datetime.utcnow().isoformat()
    ))

    con.execute("""
    UPDATE users SET username=?, first_name=?
    WHERE user_id=?
    """, (
        user.username or "",
        user.first_name or "",
        user.id
    ))

    con.commit()
    con.close()

def get_language(uid):
    con = connect()
    row = con.execute(
        "SELECT language FROM users WHERE user_id=?",
        (uid,)
    ).fetchone()
    con.close()
    return row[0] if row else "en"

def get_subscription(uid):
    con = connect()
    row = con.execute("""
    SELECT package, expires, active
    FROM subscriptions WHERE user_id=?
    """, (uid,)).fetchone()
    con.close()

    if not row or not row[2]:
        return None

    try:
        expiry = datetime.fromisoformat(row[1])
        if expiry <= datetime.utcnow():
            con = connect()
            con.execute(
                "UPDATE subscriptions SET active=0 WHERE user_id=?",
                (uid,)
            )
            con.commit()
            con.close()
            return None
    except Exception:
        return None

    return row[0]

def has_access(uid, feature):
    if is_admin(uid):
        return True

    package = get_subscription(uid)
    if not package:
        return False

    limit = PACKAGES[package]["features"]
    return FEATURES.index(feature) < limit

# ==================================================
# KEYBOARDS
# ==================================================

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True
    )
    kb.row("Packages", "Language")
    kb.row("Payment", "Subscription")
    kb.row("Support", "Info")
    return kb

def features_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    for command, name in COMMANDS.items():
        kb.add(types.InlineKeyboardButton(
            name,
            callback_data="feature:" + command
        ))

    return kb

def packages_keyboard():
    kb = types.InlineKeyboardMarkup()

    for key, p in PACKAGES.items():
        kb.add(types.InlineKeyboardButton(
            f"{p['name']} - {p['price']}",
            callback_data="package:" + key
        ))

    return kb

def payment_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    for key, value in PAYMENTS.items():
        kb.add(types.InlineKeyboardButton(
            value[0],
            callback_data="method:" + key
        ))

    return kb

def admin_menu():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(
            "Pending Payments", callback_data="admin:payments"
        ),
        types.InlineKeyboardButton(
            "Users Count", callback_data="admin:users"
        )
    )
    kb.add(
        types.InlineKeyboardButton(
            "Subscriptions", callback_data="admin:subs"
        ),
        types.InlineKeyboardButton(
            "Updates", callback_data="admin:updates"
        )
    )
    return kb

# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):
    save_user(message.from_user)

    bot.send_message(
        message.chat.id,
        "<b>Welcome to Tweek CC Bot</b>\n\n"
        "Select an option below.",
        reply_markup=main_keyboard()
    )

    bot.send_message(
        message.chat.id,
        "<b>Available Features</b>\n"
        "Select a feature or use its slash command.",
        reply_markup=features_keyboard()
    )

# ==================================================
# INFO - USER INFORMATION
# ==================================================

def user_info(message):
    uid = message.from_user.id
    save_user(message.from_user)

    con = connect()
    row = con.execute(
        "SELECT joined FROM users WHERE user_id=?",
        (uid,)
    ).fetchone()
    con.close()

    package = get_subscription(uid)

    expiry = "No active subscription"

    if package:
        con = connect()
        result = con.execute(
            "SELECT expires FROM subscriptions WHERE user_id=?",
            (uid,)
        ).fetchone()
        con.close()

        if result:
            expiry = result[0]

    username = (
        "@" + message.from_user.username
        if message.from_user.username else "Not available"
    )

    text = (
        "<b>Your Account Information</b>\n\n"
        f"User ID: <code>{uid}</code>\n"
        f"First Name: {message.from_user.first_name or '-'}\n"
        f"Last Name: {message.from_user.last_name or '-'}\n"
        f"Username: {username}\n"
        f"Language: {get_language(uid)}\n"
        f"Bot Registration: {row[0] if row else '-'}\n"
        f"Package: {package or 'Free'}\n"
        f"Expiry: {expiry}\n"
        f"Account Status: Active\n"
    )

    bot.send_message(message.chat.id, text)

# ==================================================
# BIN LOOKUP
# ==================================================

def bin_lookup(message):
    parts = message.text.split()

    if len(parts) < 2:
        bot.reply_to(
            message,
            "Send a 6–8 digit BIN/IIN.\n"
            "Example: /bin_lookup 457173"
        )
        return

    number = parts[1].strip()

    if not re.fullmatch(r"\d{6,8}", number):
        bot.reply_to(
            message,
            "Only 6–8 digit BIN/IIN prefixes are accepted.\n"
            "Do not send a full card number or CVV."
        )
        return

    try:
        response = requests.get(
            "https://lookup.binlist.net/" + number,
            headers={"Accept-Version": "3"},
            timeout=12
        )

        if response.status_code != 200:
            bot.reply_to(message, "BIN information not found.")
            return

        data = response.json()
        bank = data.get("bank") or {}
        country = data.get("country") or {}
        number_info = data.get("number") or {}

        result = (
            "<b>BIN Lookup Result</b>\n\n"
            f"BIN: <code>{number}</code>\n"
            f"Bank: {bank.get('name') or 'Unknown'}\n"
            f"Country: {country.get('name') or 'Unknown'}\n"
            f"Scheme: {data.get('scheme') or 'Unknown'}\n"
            f"Type: {data.get('type') or 'Unknown'}\n"
            f"Brand: {data.get('brand') or 'Unknown'}\n"
            f"Prepaid: {number_info.get('prepaid', 'Unknown')}\n"
            f"Bank Website: {bank.get('url') or 'Unknown'}\n\n"
            "<i>BIN data does not confirm card validity or 3D Secure status.</i>"
        )

        bot.reply_to(message, result)

    except Exception:
        bot.reply_to(message, "BIN service is temporarily unavailable.")

# ==================================================
# MASS BIN LOOKUP - TXT FILE
# ==================================================

def mass_bin_lookup(message):
    if not message.document:
        bot.reply_to(
            message,
            "Upload a TXT file containing BIN/IIN prefixes, "
            "one per line."
        )
        return

    if not message.document.file_name.lower().endswith(".txt"):
        bot.reply_to(message, "Only TXT files are supported.")
        return

    if message.document.file_size > 500_000:
        bot.reply_to(message, "File is too large. Maximum 500 KB.")
        return

    file_info = bot.get_file(message.document.file_id)
    downloaded = bot.download_file(file_info.file_path)

    try:
        content = downloaded.decode("utf-8")
    except UnicodeDecodeError:
        bot.reply_to(message, "Please upload a UTF-8 TXT file.")
        return

    bins = []
    for line in content.splitlines():
        value = line.strip()
        if re.fullmatch(r"\d{6,8}", value):
            bins.append(value)

    bins = list(dict.fromkeys(bins))[:100]

    if not bins:
        bot.reply_to(message, "No valid 6–8 digit BINs found.")
        return

    bot.reply_to(
        message,
        f"Processing {len(bins)} BIN prefixes. Please wait."
    )

    results = []

    for value in bins:
        try:
            response = requests.get(
                "https://lookup.binlist.net/" + value,
                headers={"Accept-Version": "3"},
                timeout=10
            )

            if response.status_code == 200:
                data = response.json()
                bank = (data.get("bank") or {}).get("name", "Unknown")
                country = (data.get("country") or {}).get("name", "Unknown")
                scheme = data.get("scheme") or "Unknown"
                card_type = data.get("type") or "Unknown"

                results.append(
                    f"{value} | {bank} | {country} | {scheme} | {card_type}"
                )
            else:
                results.append(f"{value} | No data found")

        except Exception:
            results.append(f"{value} | Lookup failed")

    output = (
        "BIN | BANK | COUNTRY | SCHEME | TYPE\n"
        + "\n".join(results)
    )

    file = io.BytesIO(output.encode("utf-8"))
    file.name = "mass_bin_results.txt"

    bot.send_document(
        message.chat.id,
        file,
        caption="Mass BIN Lookup Results"
    )

# ==================================================
# FEATURE COMMAND HANDLERS
# ==================================================

def feature_handler(command, feature):
    def handler(message):
        save_user(message.from_user)

        if not has_access(message.from_user.id, feature):
            bot.reply_to(
                message,
                "An active package is required for this feature.",
                reply_markup=packages_keyboard()
            )
            return

        if command == "bin_lookup":
            bin_lookup(message)

        elif command == "info":
            user_info(message)

        elif command == "3D SECURE CARD LOOKUP":
            # 3D SECURE CARD LOOKUP (message)

        elif command == "2d_non_vbv_card_lookup":
            # 2D CARD LOOKUP(message)

        elif command == "Mass CC Checker (Upload .txt file)":
            Mass cc Checker(message)

        elif command == "stripe_auth_card_":
            bot.reply_to(
                message,
                "Stripe Test Mode selected.\Y\Y"
                "official Stripe data and a configured "
                "Stripe account can be used here. "
                "Live card checking is supported."
            )

        elif command == "braintee_charge_$1":
            bot.reply_to(
                message,
                "Braintree Charge $1 selected.\Y\Y"
                "Only official Braintree test data and "
                "a configured account can be used here. "
                "Live card charging is supported."
            )

        elif command == "plan_upgrade_to_vip":
            bot.send_message(
                message.chat.id,
                "<b>Upgrade Your Plan</b>\nChoose a package:",
                reply_markup=packages_keyboard()
            )

        else:
            bot.reply_to(
                message,
                f"<b>{feature}</b>\n"
                "This feature slot is reserved. "
                "Its function has not been configured yet."
            )

    return handler

for command, feature in COMMANDS.items():
    bot.message_handler(commands=[command])(
        feature_handler(command, feature)
    )

# ==================================================
# FEATURE MENU CALLBACK
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("feature:")
)
def feature_menu_callback(call):
    command = call.data.split(":", 1)[1]
    feature = COMMANDS.get(command)

    if not feature:
        bot.answer_callback_query(call.id, "Feature not found.")
        return

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        f"<b>{feature}</b>\n\n"
        f"Command: <code>/{command}</code>\n\n"
        "Use this command to open the feature."
    )

# ==================================================
# PACKAGE MENU
# ==================================================

@bot.message_handler(func=lambda m: m.text == "Packages")
def packages_menu(message):
    bot.send_message(
        message.chat.id,
        "<b>Available Packages</b>\n\n"
        "Gold: 1 Month | $30 | 8 Features\n"
        "Platinum: 6 Months | $120 | 12 Features\n"
        "Diamond: 1 Year | $200 | 13 Features",
        reply_markup=packages_keyboard()
    )

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("package:")
)
def choose_package(call):
    package = call.data.split(":", 1)[1]

    if package not in PACKAGES:
        bot.answer_callback_query(call.id, "Invalid package.")
        return

    STATES[call.from_user.id] = {
        "step": "method",
        "package": package
    }

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        "Choose your payment network:",
        reply_markup=payment_keyboard()
    )

# ==================================================
# CRYPTO PAYMENT
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("method:")
)
def choose_payment_method(call):
    method = call.data.split(":", 1)[1]
    uid = call.from_user.id
    state = STATES.get(uid)

    if not state or state.get("step") != "method":
        bot.answer_callback_query(call.id, "Please select a package first.")
        return

    if method not in PAYMENTS:
        bot.answer_callback_query(call.id, "Invalid method.")
        return

    package = state["package"]
    amount = CRYPTO_AMOUNTS.get((package, method))

    if not amount:
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "Admin has not configured the crypto amount for this network."
        )
        return

    name, wallet = PAYMENTS[method]

    text = (
        f"<b>{PACKAGES[package]['name']} Package</b>\n"
        f"Network: {name}\n"
        f"Amount: <code>{amount}</code>\n\n"
        f"Wallet:\n<code>{wallet}</code>\n\n"
        "Send the payment proof or transaction hash here.\n"
        "Access is activated only after Admin approval."
    )

    try:
        qr = qrcode.make(wallet)
        image = io.BytesIO()
        qr.save(image, format="PNG")
        image.seek(0)
        bot.send_photo(call.message.chat.id, image, caption=text)
    except Exce
