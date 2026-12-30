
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
from threading import Thread

# ==================================================
# T W E E K CC BOT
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
Mass cc Checker (Upload .txt file)
Stripe Auth Card
Braintree (B3) Charge $1
Plan Upgrade to VIP
Feature 9
Feature 10
Feature 11
Feature 12
Feature 13
"""

FEATURES = [
    x.strip()
    for x in FEATURE_NAMES.strip().splitlines()
    if x.strip()
]

if len(FEATURES) != 13:
    raise RuntimeError("Exactly 13 feature names are required.")


def slug(name):
    return re.sub(
        r"_+",
        "_",
        re.sub(r"[^a-z0-9]+", "_", name.lower())
    ).strip("_")[:32]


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

    # Persistent crypto amounts
    cur.execute("""
    CREATE TABLE IF NOT EXISTS crypto_amounts (
        package TEXT,
        method TEXT,
        amount TEXT,
        PRIMARY KEY (package, method)
    )
    """)

    # Editable welcome message
    cur.execute("""
    CREATE TABLE IF NOT EXISTS bot_settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT
    )
    """)

    # Admin-managed quick messages
    cur.execute("""
    CREATE TABLE IF NOT EXISTS quick_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        message TEXT
    )
    """)

    cur.execute("""
    INSERT OR IGNORE INTO bot_settings
    (setting_key, setting_value)
    VALUES (?, ?)
    """, (
        "welcome_message",
        "🔥 <b>We're Back Again!</b>\n\n"
        "Welcome to <b>Tweek CC</b> 😎\n\n"
        "All tools. All features. One place.\n\n"
        "🚀 Let's get started!"
    ))

    con.commit()
    con.close()


init_db()

# ==================================================
# USER STATE
# ==================================================

STATES = {}

# ==================================================
# USER FUNCTIONS
# ==================================================

def save_user(user):
    con = connect()

    con.execute("""
    INSERT OR IGNORE INTO users
    (user_id, username, first_name, language, joined)
    VALUES (?, ?, ?, 'en', ?)
    """, (
        user.id,
        user.username or "",
        user.first_name or "",
        datetime.utcnow().isoformat()
    ))

    con.execute("""
    UPDATE users
    SET username=?, first_name=?
    WHERE user_id=?
    """, (
        user.username or "",
        user.first_name or "",
        user.id
    ))

    con.commit()
    con.close()


def get_language(user_id):
    con = connect()

    row = con.execute(
        "SELECT language FROM users WHERE user_id=?",
        (user_id,)
    ).fetchone()

    con.close()

    return row[0] if row else "en"


def is_admin(user_id):
    return int(user_id) == int(ADMIN_ID)


def get_subscription(user_id):
    con = connect()

    row = con.execute("""
    SELECT package
    FROM subscriptions
    WHERE user_id=? AND active=1
    """, (user_id,)).fetchone()

    con.close()

    if not row:
        return None

    return row[0]


def has_access(user_id, command):
    if is_admin(user_id):
        return True

    package = get_subscription(user_id)

    if not package or package not in PACKAGES:
        return False

    if command not in COMMANDS:
        return False

    feature_index = list(COMMANDS.keys()).index(command)

    return feature_index < PACKAGES[package]["features"]


def get_welcome_message():
    con = connect()

    row = con.execute("""
    SELECT setting_value
    FROM bot_settings
    WHERE setting_key='welcome_message'
    """).fetchone()

    con.close()

    if row:
        return row[0]

    return "🔥 <b>We're Back Again!</b>\n\nWelcome to <b>Tweek CC</b> 😎\n\nAll tools. All features. One place.\n\n🚀 Let's get started!"


# ==================================================
# MAIN KEYBOARD
# ==================================================

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True
    )

    kb.row(
        types.KeyboardButton("Start Tweek CC"),
        types.KeyboardButton("Open main menu")
    )

    return kb


# ==================================================
# FEATURE KEYBOARD
# ==================================================

def features_keyboard():
    kb = types.InlineKeyboardMarkup(
        row_width=2
    )

    for command, name in COMMANDS.items():
        kb.add(
            types.InlineKeyboardButton(
                name,
                callback_data="feature:" + command
            )
        )

    return kb


# ==================================================
# MAIN MENU KEYBOARD
# ==================================================

def main_menu_keyboard():
    kb = types.InlineKeyboardMarkup(
        row_width=2
    )

    buttons = [
        ("Browse packages", "menu:packages"),
        ("Payment options", "menu:payment"),
        ("Manage subscriptions", "menu:subscriptions"),
        ("Latest updates", "menu:updates"),
        ("Customer support", "menu:support"),
        ("Change language", "menu:language"),
        ("Get help", "menu:help")
    ]

    for label, callback in buttons:
        kb.add(
            types.InlineKeyboardButton(
                label,
                callback_data=callback
            )
        )

    return kb


# ==================================================
# PACKAGES KEYBOARD
# ==================================================

def packages_keyboard():
    kb = types.InlineKeyboardMarkup(
        row_width=1
    )

    for key, package in PACKAGES.items():
        kb.add(
            types.InlineKeyboardButton(
                f"{package['name']} - {package['price']}",
                callback_data="package:" + key
            )
        )

    return kb


# ==================================================
# PAYMENT KEYBOARD
# ==================================================

def payment_keyboard():
    kb = types.InlineKeyboardMarkup(
        row_width=2
    )

    for key, value in PAYMENTS.items():
        kb.add(
            types.InlineKeyboardButton(
                value[0],
                callback_data="paymethod:" + key
            )
        )

    return kb


# ==================================================
# ADMIN MENU
# ==================================================

def admin_menu():
    kb = types.InlineKeyboardMarkup(
        row_width=2
    )

    buttons = [
        ("Users", "admin:users"),
        ("Payments", "admin:payments"),
        ("Subscriptions", "admin:subs"),
        ("Updates", "admin:updates"),
        ("Edit Welcome", "admin:welcome"),
        ("Quick Messages", "admin:quick")
    ]

    for label, callback in buttons:
        kb.add(
            types.InlineKeyboardButton(
                label,
                callback_data=callback
            )
        )

    return kb


# ==================================================
# START COMMAND
# ==================================================

@bot.message_handler(commands=["start"])
def start_command(message):
    save_user(message.from_user)

    welcome = get_welcome_message()

    bot.send_message(
        message.chat.id,
        welcome,
        reply_markup=main_keyboard()
    )

    bot.send_message(
        message.chat.id,
        "<b>Available Features</b>\n\n"
        "Choose a feature below:",
        reply_markup=features_keyboard()
    )


# ==================================================
# START BUTTON
# ==================================================

@bot.message_handler(
    func=lambda m: m.text == "Start Tweek CC"
)
def start_button(message):
    start_command(message)


# ==================================================
# OPEN MAIN MENU BUTTON
# ==================================================

@bot.message_handler(
    func=lambda m: m.text == "Open main menu"
)
def open_main_menu(message):
    bot.send_message(
        message.chat.id,
        "<b>Tweek CC — Main Menu</b>\n\n"
        "Choose an option:",
        reply_markup=main_menu_keyboard()
    )


# ==================================================
# MENU COMMAND
# ==================================================

@bot.message_handler(commands=["menu"])
def menu_command(message):
    open_main_menu(message)


# ==================================================
# MAIN MENU CALLBACKS
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("menu:")
)
def main_menu_callback(call):
    action = call.data.split(":", 1)[1]

    bot.answer_callback_query(call.id)

    if action == "packages":
        bot.send_message(
            call.message.chat.id,
            "<b>Browse Packages</b>",
            reply_markup=packages_keyboard()
        )

    elif action == "payment":
        bot.send_message(
            call.message.chat.id,
            "Please select a package first:",
            reply_markup=packages_keyboard()
        )

    elif action == "subscriptions":
        package = get_subscription(call.from_user.id)

        if not package:
            bot.send_message(
                call.message.chat.id,
                "You currently have no active subscription.",
                reply_markup=packages_keyboard()
            )
        else:
            con = connect()

            row = con.execute(
                "SELECT expires FROM subscriptions WHERE user_id=?",
                (call.from_user.id,)
            ).fetchone()

            con.close()

            expiry = row[0] if row else "Unknown"

            bot.send_message(
                call.message.chat.id,
                "<b>Your Subscription</b>\n\n"
                f"Package: {package.title()}\n"
                f"Expiry: {expiry}"
            )

    elif action == "updates":
        show_updates_for_user(call.message)

    elif action == "support":
        STATES[call.from_user.id] = {
            "step": "support"
        }

        bot.send_message(
            call.message.chat.id,
            "Send your support message."
        )

    elif action == "language":
        bot.send_message(
            call.message.chat.id,
            "<b>Select Your Language</b>",
            reply_markup=language_keyboard()
        )

    elif action == "help":
        bot.send_message(
            call.message.chat.id,
            "<b>Tweek CC Help</b>\n\n"
            "Use the feature buttons to access available tools.\n"
            "Use Open main menu for packages, payments, "
            "subscriptions, updates, support and language."
        )


# ==================================================
# FEATURE BUTTON CALLBACK
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("feature:")
)
def feature_callback(call):
    command = call.data.split(":", 1)[1]

    if command not in COMMANDS:
        bot.answer_callback_query(
            call.id,
            "Feature not found."
        )
        return

    if not has_access(call.from_user.id, command):
        bot.answer_callback_query(
            call.id,
            "This feature requires an active package.",
            show_alert=True
        )
        return

    bot.answer_callback_query(
        call.id,
        "Command: /" + command
    )

    bot.send_message(
        call.message.chat.id,
        f"<b>{COMMANDS[command]}</b>\n\n"
        f"Use command: <code>/{command}</code>"
    )

# ==================================================
# SUBSCRIPTION ACCESS CHECK
# ==================================================

def get_subscription(user_id):
    con = connect()

    row = con.execute("""
    SELECT package, expires, active
    FROM subscriptions
    WHERE user_id=?
    """, (user_id,)).fetchone()

    if not row or not row[2]:
        con.close()
        return None

    try:
        expiry = datetime.fromisoformat(row[1])

        if expiry <= datetime.utcnow():
            con.execute(
                "UPDATE subscriptions SET active=0 WHERE user_id=?",
                (user_id,)
            )
            con.commit()
            con.close()
            return None

    except (ValueError, TypeError):
        con.close()
        return None

    con.close()
    return row[0]


def has_access(user_id, feature):
    if is_admin(user_id):
        return True

    package = get_subscription(user_id)

    if not package or package not in PACKAGES:
        return False

    # Accept either command name or feature name
    if feature in COMMANDS:
        command = feature
    else:
        command = next(
            (
                cmd for cmd, name in COMMANDS.items()
                if name == feature
            ),
            None
        )

    if command is None:
        return False

    feature_commands = list(COMMANDS.keys())
    feature_index = feature_commands.index(command)

    return feature_index < PACKAGES[package]["features"]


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
        if message.from_user.username
        else "Not available"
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
        "Account Status: Active"
    )

    bot.send_message(message.chat.id, text)


# ==================================================
# BIN LOOKUP
# ==================================================

def bin_lookup(message):
    parts = (message.text or "").split()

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
            "<i>BIN data does not confirm card validity "
            "or 3D Secure status.</i>"
        )

        bot.reply_to(message, result)

    except Exception:
        bot.reply_to(
            message,
            "BIN service is temporarily unavailable."
        )


# ==================================================
# MASS CC CHECKER - BIN PREFIX TXT FILE
# ==================================================

def mass_cc_checker(message):
    if not message.document:
        bot.reply_to(
            message,
            "Upload a TXT file containing BIN/IIN prefixes, "
            "one per line."
        )
        return

    filename = message.document.file_name or ""

    if not filename.lower().endswith(".txt"):
        bot.reply_to(message, "Only TXT files are supported.")
        return

    if message.document.file_size > 500_000:
        bot.reply_to(
            message,
            "File is too large. Maximum 500 KB."
        )
        return

    try:
        file_info = bot.get_file(message.document.file_id)
        downloaded = bot.download_file(file_info.file_path)
        content = downloaded.decode("utf-8")

    except Exception:
        bot.reply_to(
            message,
            "Unable to read this file. Please upload a UTF-8 TXT file."
        )
        return

    bins = []

    for line in content.splitlines():
        value = line.strip()

        if re.fullmatch(r"\d{6,8}", value):
            bins.append(value)

    bins = list(dict.fromkeys(bins))[:100]

    if not bins:
        bot.reply_to(
            message,
            "No valid 6–8 digit BIN prefixes found."
        )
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

                bank = (data.get("bank") or {}).get(
                    "name", "Unknown"
                )

                country = (data.get("country") or {}).get(
                    "name", "Unknown"
                )

                scheme = data.get("scheme") or "Unknown"
                card_type = data.get("type") or "Unknown"

                results.append(
                    f"{value} | {bank} | {country} | "
                    f"{scheme} | {card_type}"
                )

            else:
                results.append(f"{value} | No data found")

        except Exception:
            results.append(f"{value} | Lookup failed")

    output = (
        "BIN | BANK | COUNTRY | SCHEME | TYPE\n"
        + "\n".join(results)
    )

    result_file = io.BytesIO(output.encode("utf-8"))
    result_file.name = "mass_card_checker_results.txt"

    bot.send_document(
        message.chat.id,
        result_file,
        caption="Mass BIN Lookup Results"
    )


# ==================================================
# FEATURE COMMAND HANDLERS
# ==================================================

def feature_handler(command, feature):

    def handler(message):
        save_user(message.from_user)

        if not has_access(message.from_user.id, command):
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

        elif command == "3d_secure_card_lookup":
            bot.reply_to(
                message,
                "3D Secure information is not verified here.\n"
                "Only public BIN/IIN metadata lookup is supported."
            )

        elif command == "2d_non_vbv_card_lookup":
            bot.reply_to(
                message,
                "Only public BIN/IIN metadata is supported.\n"
                "Live card testing is not available."
            )

        elif command == "mass_cc_checker":
            mass_cc_checker(message)

        elif command == "stripe_auth_card":
            bot.reply_to(
                message,
                "Stripe Test selected.\n\n"
                "This feature is reserved for official Stripe "
                "sandbox testing only."
            )

        elif command == "braintree_b3_charge_1":
            bot.reply_to(
                message,
                "Braintree Test selected.\n\n"
                "This feature is reserved for official Braintree "
                "sandbox testing only."
            )

        elif command == "plan_upgrade_to_vip":
            bot.send_message(
                message.chat.id,
                "<b>Upgrade Your Plan</b>\n"
                "Choose a package:",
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
# PACKAGE SELECTION
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("package:")
)
def choose_package(call):
    package = call.data.split(":", 1)[1]

    if package not in PACKAGES:
        bot.answer_callback_query(call.id, "Invalid package.")
        return

    STATES[call.from_user.id] = {
        "step": "payment_method",
        "package": package
    }

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        f"<b>{PACKAGES[package]['name']} Package</b>\n\n"
        f"Price: {PACKAGES[package]['price']}\n"
        f"Duration: {PACKAGES[package]['days']} days\n\n"
        "Select your payment network:",
        reply_markup=payment_keyboard()
    )


# ==================================================
# GET CRYPTO AMOUNT FROM DATABASE
# ==================================================

def get_crypto_amount(package, method):
    con = connect()

    row = con.execute("""
    SELECT amount
    FROM crypto_amounts
    WHERE package=? AND method=?
    """, (package, method)).fetchone()

    con.close()

    return row[0] if row else None


# ==================================================
# SAVE CRYPTO AMOUNT
# ==================================================

def save_crypto_amount(package, method, amount):
    con = connect()

    con.execute("""
    INSERT OR REPLACE INTO crypto_amounts
    (package, method, amount)
    VALUES (?, ?, ?)
    """, (package, method, amount))

    con.commit()
    con.close()


# ==================================================
# SELECT PAYMENT NETWORK
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("paymethod:")
)
def choose_payment_method(call):
    uid = call.from_user.id

    state = STATES.get(uid)

    if not state or state.get("step") != "payment_method":
        bot.answer_callback_query(
            call.id,
            "Please select a package first.",
            show_alert=True
        )
        return

    method = call.data.split(":", 1)[1]
    package = state["package"]

    if method not in PAYMENTS:
        bot.answer_callback_query(call.id, "Invalid network.")
        return

    amount = get_crypto_amount(package, method)

    if not amount:
        bot.answer_callback_query(
            call.id,
            "Amount not configured.",
            show_alert=True
        )

        bot.send_message(
            call.message.chat.id,
            "Admin has not configured the crypto amount "
            "for this network and package yet."
        )
        return

    network_name, wallet = PAYMENTS[method]

    bot.answer_callback_query(call.id)

    text = (
        "<b>Payment Details</b>\n\n"
        f"Package: {PACKAGES[package]['name']}\n"
        f"Network: {network_name}\n"
        f"Amount: <code>{amount}</code>\n\n"
        f"Wallet Address:\n<code>{wallet}</code>\n\n"
        "Send the exact amount using the selected network.\n"
        "Then send your transaction ID or payment proof here."
    )

    bot.send_message(
        call.message.chat.id,
        text
    )

    try:
        qr = qrcode.make(wallet)
        image = io.BytesIO()
        qr.save(image, format="PNG")
        image.seek(0)
        image.name = "payment_qr.png"

        bot.send_photo(
            call.message.chat.id,
            image,
            caption=f"{network_name} Wallet QR"
        )

    except Exception:
        logging.exception("QR generation failed.")

    STATES[uid] = {
        "step": "payment_proof",
        "package": package,
        "method": method,
        "amount": amount
    }


# ==================================================
# RECEIVE PAYMENT PROOF
# ==================================================

@bot.message_handler(
    content_types=["text", "photo", "document"],
    func=lambda m: (
        m.from_user.id in STATES
        and STATES[m.from_user.id].get("step") == "payment_proof"
    )
)
def receive_payment_proof(message):
    uid = message.from_user.id
    state = STATES.get(uid)

    if not state:
        return

    if message.text:
        proof = message.text.strip()

    elif message.photo:
        proof = message.photo[-1].file_id

    elif message.document:
        proof = message.document.file_id

    else:
        bot.reply_to(
            message,
            "Send a transaction ID, screenshot or proof document."
        )
        return

    if len(proof) > 1000:
        bot.reply_to(message, "Proof is too long.")
        return

    con = connect()

    cursor = con.execute("""
    INSERT INTO payments
    (user_id, package, method, amount, proof, status, created)
    VALUES (?, ?, ?, ?, ?, 'pending', ?)
    """, (
        uid,
        state["package"],
        state["method"],
        state["amount"],
        proof,
        datetime.utcnow().isoformat()
    ))

    payment_id = cursor.lastrowid

    con.commit()
    con.close()

    STATES.pop(uid, None)

    bot.reply_to(
        message,
        "<b>Payment Submitted!</b>\n\n"
        f"Payment ID: <code>{payment_id}</code>\n"
        "Your payment is pending admin review."
    )

    try:
        bot.send_message(
            ADMIN_ID,
            "<b>New Payment Submission</b>\n\n"
            f"Payment ID: {payment_id}\n"
            f"User ID: <code>{uid}</code>\n"
            f"Package: {state['package']}\n"
            f"Network: {state['method']}\n"
            f"Amount: {state['amount']}\n"
            f"Proof: {proof}\n\n"
            f"Review using /admin"
        )

        if message.photo:
            bot.send_photo(
                ADMIN_ID,
                message.photo[-1].file_id,
                caption=f"Payment proof #{payment_id}"
            )

        elif message.document:
            bot.send_document(
                ADMIN_ID,
                message.document.file_id,
                caption=f"Payment proof #{payment_id}"
            )

    except Exception:
        logging.exception("Admin payment notification failed.")


# ==================================================
# ADMIN SET CRYPTO AMOUNT
# ==================================================

@bot.message_handler(commands=["setamount"])
def set_crypto_amount(message):
    if not is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()

    if len(parts) != 4:
        bot.reply_to(
            message,
            "Format:\n"
            "/setamount gold BTC 0.0005\n\n"
            "Packages: gold, platinum, diamond\n"
            "Networks: BTC, USDT_TRC20, USDT_BEP20, "
            "USDT_ERC20, USDC_BEP20, SOL, TRX"
        )
        return

    package = parts[1].lower()
    method = parts[2].upper()
    amount = parts[3]

    if package not in PACKAGES:
        bot.reply_to(message, "Invalid package.")
        return

    if method not in PAYMENTS:
        bot.reply_to(message, "Invalid payment network.")
        return

    if not re.fullmatch(r"\d+(\.\d{1,8})?", amount):
        bot.reply_to(message, "Invalid amount.")
        return

    if float(amount) <= 0:
        bot.reply_to(message, "Amount must be greater than zero.")
        return

    save_crypto_amount(package, method, amount)

    bot.reply_to(
        message,
        "<b>Payment Amount Saved!</b>\n\n"
        f"Package: {package.title()}\n"
        f"Network: {method}\n"
        f"Amount: {amount}\n\n"
        "This amount will remain saved after bot restart."
    )


# ==================================================
# ADMIN VIEW CRYPTO AMOUNTS
# ==================================================

@bot.message_handler(commands=["amounts"])
def view_crypto_amounts(message):
    if not is_admin(message.from_user.id):
        return

    con = connect()

    rows = con.execute("""
    SELECT package, method, amount
    FROM crypto_amounts
    ORDER BY package, method
    """).fetchall()

    con.close()

    if not rows:
        bot.reply_to(
            message,
            "No payment amounts configured yet."
        )
        return

    output = "<b>Configured Payment Amounts</b>\n\n"

    for package, method, amount in rows:
        output += (
            f"{package.title()} | {method}\n"
            f"Amount: <code>{amount}</code>\n\n"
        )

    bot.send_message(message.chat.id, output)

# ==================================================
# LANGUAGE MENU
# ==================================================

def language_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=3)

    for code, name in LANGUAGES.items():
        kb.add(
            types.InlineKeyboardButton(
                name,
                callback_data="lang:" + code
            )
        )

    return kb


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("lang:")
)
def change_language(call):
    code = call.data.split(":", 1)[1]

    if code not in LANGUAGES:
        bot.answer_callback_query(call.id, "Invalid language.")
        return

    con = connect()

    con.execute(
        "UPDATE users SET language=? WHERE user_id=?",
        (code, call.from_user.id)
    )

    con.commit()
    con.close()

    bot.answer_callback_query(call.id, "Language saved.")

    bot.send_message(
        call.message.chat.id,
        f"Language set to {LANGUAGES[code]}."
    )


# ==================================================
# SUPPORT
# ==================================================

@bot.message_handler(commands=["support"])
def support_command(message):
    STATES[message.from_user.id] = {"step": "support"}

    bot.send_message(
        message.chat.id,
        "Send your support message."
    )


@bot.message_handler(
    func=lambda m: (
        m.from_user.id in STATES
        and STATES[m.from_user.id].get("step") == "support"
        and bool(m.text)
    )
)
def receive_support(message):
    uid = message.from_user.id
    support_message = message.text.strip()

    con = connect()

    con.execute("""
    INSERT INTO support (user_id, message, created)
    VALUES (?, ?, ?)
    """, (
        uid,
        support_message,
        datetime.utcnow().isoformat()
    ))

    con.commit()
    con.close()

    STATES.pop(uid, None)

    bot.reply_to(
        message,
        "Your support request has been submitted."
    )

    bot.send_message(
        ADMIN_ID,
        "<b>New Support Request</b>\n\n"
        f"User ID: <code>{uid}</code>\n"
        f"Message: {support_message}\n\n"
        f"Reply using:\n/reply {uid} Your message"
    )


# ==================================================
# SHOW LATEST UPDATES
# ==================================================

def show_updates_for_user(message):
    con = connect()

    rows = con.execute("""
    SELECT message, created
    FROM updates
    ORDER BY id DESC
    LIMIT 10
    """).fetchall()

    con.close()

    if not rows:
        bot.send_message(
            message.chat.id,
            "No updates available."
        )
        return

    output = "<b>Latest Updates</b>\n\n"

    for row in rows:
        output += f"{row[1]}\n{row[0]}\n\n"

    bot.send_message(message.chat.id, output)


@bot.message_handler(commands=["updates"])
def show_updates(message):
    show_updates_for_user(message)


# ==================================================
# ADMIN PANEL
# ==================================================

@bot.message_handler(commands=["admin"])
def admin_panel(message):
    if not is_admin(message.from_user.id):
        return

    bot.send_message(
        message.chat.id,
        "<b>Tweek CC Admin Panel</b>",
        reply_markup=admin_menu()
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("admin:")
)
def admin_callback(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Access denied.")
        return

    action = call.data.split(":", 1)[1]

    if action == "users":
        con = connect()

        count = con.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        con.close()

        bot.send_message(
            call.message.chat.id,
            f"Total Users: {count}"
        )

    elif action == "payments":
        con = connect()

        rows = con.execute("""
        SELECT id, user_id, package, amount
        FROM payments
        WHERE status='pending'
        ORDER BY id DESC
        LIMIT 20
        """).fetchall()

        con.close()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "No pending payments."
            )
        else:
            kb = types.InlineKeyboardMarkup()

            for row in rows:
                kb.add(
                    types.InlineKeyboardButton(
                        f"Payment #{row[0]} - {row[2]}",
                        callback_data=f"paymentview:{row[0]}"
                    )
                )

            bot.send_message(
                call.message.chat.id,
                "<b>Pending Payments</b>",
                reply_markup=kb
            )

    elif action == "subs":
        con = connect()

        rows = con.execute("""
        SELECT user_id, package, expires
        FROM subscriptions
        WHERE active=1
        ORDER BY expires
        LIMIT 30
        """).fetchall()

        con.close()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "No active subscriptions."
            )
        else:
            output = "<b>Active Subscriptions</b>\n\n"

            for row in rows:
                output += (
                    f"User: <code>{row[0]}</code>\n"
                    f"Package: {row[1]}\n"
                    f"Expiry: {row[2]}\n\n"
                )

            bot.send_message(call.message.chat.id, output)

    elif action == "updates":
        bot.send_message(
            call.message.chat.id,
            "Send an update using:\n/update Your message"
        )

    elif action == "welcome":
        STATES[call.from_user.id] = {
            "step": "edit_welcome"
        }

        bot.send_message(
            call.message.chat.id,
            "Send the new Welcome Message."
        )

    elif action == "quick":
        kb = types.InlineKeyboardMarkup()

        kb.row(
            types.InlineKeyboardButton(
                "Add Quick Message",
                callback_data="quick:add"
            )
        )

        kb.row(
            types.InlineKeyboardButton(
                "View Quick Messages",
                callback_data="quick:view"
            )
        )

        bot.send_message(
            call.message.chat.id,
            "<b>Quick Messages Manager</b>",
            reply_markup=kb
        )

    bot.answer_callback_query(call.id)


# ==================================================
# ADMIN EDIT WELCOME MESSAGE
# ==================================================

@bot.message_handler(
    func=lambda m: (
        m.from_user.id in STATES
        and is_admin(m.from_user.id)
        and STATES[m.from_user.id].get("step") == "edit_welcome"
        and bool(m.text)
    )
)
def save_welcome_message(message):
    welcome = message.text.strip()

    if len(welcome) > 3500:
        bot.reply_to(
            message,
            "Welcome message is too long. Maximum 3500 characters."
        )
        return

    con = connect()

    con.execute("""
    INSERT OR REPLACE INTO bot_settings
    (setting_key, setting_value)
    VALUES ('welcome_message', ?)
    """, (welcome,))

    con.commit()
    con.close()

    STATES.pop(message.from_user.id, None)

    bot.reply_to(
        message,
        "Welcome Message updated successfully."
    )


# ==================================================
# QUICK MESSAGE CALLBACKS
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("quick:")
)
def quick_callback(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Access denied.")
        return

    action = call.data.split(":", 1)[1]

    if action == "add":
        STATES[call.from_user.id] = {
            "step": "quick_title"
        }

        bot.send_message(
            call.message.chat.id,
            "Send the Quick Message title."
        )

    elif action == "view":
        con = connect()

        rows = con.execute("""
        SELECT id, title, message
        FROM quick_messages
        ORDER BY id DESC
        """).fetchall()

        con.close()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "No Quick Messages saved."
            )
        else:
            for row in rows:
                kb = types.InlineKeyboardMarkup()

                kb.add(
                    types.InlineKeyboardButton(
                        "Delete",
                        callback_data=f"quick:delete:{row[0]}"
                    )
                )

                bot.send_message(
                    call.message.chat.id,
                    f"<b>{row[1]}</b>\n\n{row[2]}",
                    reply_markup=kb
                )

    elif action.startswith("delete:"):
        try:
            quick_id = int(action.split(":")[1])

            con = connect()

            con.execute(
                "DELETE FROM quick_messages WHERE id=?",
                (quick_id,)
            )

            con.commit()
            con.close()

            bot.answer_callback_query(
                call.id,
                "Quick Message deleted."
            )

        except Exception:
            bot.answer_callback_query(
                call.id,
                "Unable to delete message."
            )

        return

    bot.answer_callback_query(call.id)


# ==================================================
# QUICK MESSAGE TITLE AND CONTENT
# ==================================================

@bot.message_handler(
    func=lambda m: (
        m.from_user.id in STATES
        and is_admin(m.from_user.id)
        and STATES[m.from_user.id].get("step") == "quick_title"
        and bool(m.text)
    )
)
def receive_quick_title(message):
    STATES[message.from_user.id] = {
        "step": "quick_content",
        "title": message.text.strip()
    }

    bot.reply_to(
        message,
        "Now send the Quick Message content."
    )


@bot.message_handler(
    func=lambda m: (
        m.from_user.id in STATES
        and is_admin(m.from_user.id)
        and STATES[m.from_user.id].get("step") == "quick_content"
        and bool(m.text)
    )
)
def receive_quick_content(message):
    uid = message.from_user.id
    state = STATES[uid]

    con = connect()

    con.execute("""
    INSERT INTO quick_messages (title, message)
    VALUES (?, ?)
    """, (
        state["title"],
        message.text.strip()
    ))

    con.commit()
    con.close()

    STATES.pop(uid, None)

    bot.reply_to(
        message,
        "Quick Message saved successfully."
    )


# ==================================================
# ADMIN PAYMENT REVIEW
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("paymentview:")
)
def payment_view(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Access denied.")
        return

    try:
        payment_id = int(call.data.split(":", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "Invalid payment ID.")
        return

    con = connect()

    row = con.execute("""
    SELECT user_id, package, method, amount, proof, status
    FROM payments
    WHERE id=?
    """, (payment_id,)).fetchone()

    con.close()

    if not row:
        bot.answer_callback_query(call.id, "Payment not found.")
        return

    uid, package, method, amount, proof, status = row

    if status != "pending":
        bot.answer_callback_query(
            call.id,
            "This payment has already been reviewed."
        )
        return

    kb = types.InlineKeyboardMarkup()

    kb.row(
        types.InlineKeyboardButton(
            "Approve",
            callback_data=f"approve:{payment_id}"
        ),
        types.InlineKeyboardButton(
            "Reject",
            callback_data=f"reject:{payment_id}"
        )
    )

    bot.send_message(
        call.message.chat.id,
        "<b>Payment Review</b>\n\n"
        f"Payment ID: {payment_id}\n"
        f"User ID: <code>{uid}</code>\n"
        f"Package: {package}\n"
        f"Network: {method}\n"
        f"Amount: {amount}\n"
        f"Proof: {proof}\n"
        f"Status: {status}",
        reply_markup=kb
    )

    if str(proof).startswith("Ag"):
        try:
            bot.send_photo(
                call.message.chat.id,
                proof,
                caption=f"Payment proof #{payment_id}"
            )
        except Exception:
            pass

    bot.answer_callback_query(call.id)


# ==================================================
# APPROVE OR REJECT PAYMENT
# ==================================================

@bot.callback_query_handler(
    func=lambda c: (
        c.data.startswith("approve:")
        or c.data.startswith("reject:")
    )
)
def review_payment(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Access denied.")
        return

    action, payment_id_text = call.data.split(":", 1)

    try:
        payment_id = int(payment_id_text)
    except ValueError:
        bot.answer_callback_query(call.id, "Invalid payment ID.")
        return

    con = connect()

    row = con.execute("""
    SELECT user_id, package, status
    FROM payments
    WHERE id=?
    """, (payment_id,)).fetchone()

    if not row or row[2] != "pending":
        con.close()

        bot.answer_callback_query(
            call.id,
            "Payment already reviewed or not found."
        )
        return

    uid, package, status = row

    if action == "approve":
        if package not in PACKAGES:
            con.close()
            bot.answer_callback_query(
                call.id,
                "Invalid package."
            )
            return

        days = PACKAGES[package]["days"]
        now = datetime.utcnow()

        existing = con.execute("""
        SELECT expires
        FROM subscriptions
        WHERE user_id=? AND active=1
        """, (uid,)).fetchone()

        if existing:
            try:
                old_expiry = datetime.fromisoformat(existing[0])

                if old_expiry > now:
                    now = old_expiry

            except (ValueError, TypeError):
                pass

        expiry = (now + timedelta(days=days)).isoformat()

        con.execute("""
        INSERT OR REPLACE INTO subscriptions
        (user_id, package, expires, active)
        VALUES (?, ?, ?, 1)
        """, (uid, package, expiry))

        con.execute(
            "UPDATE payments SET status='approved' WHERE id=?",
            (payment_id,)
        )

        con.commit()
        con.close()

        bot.send_message(
            uid,
            "<b>Payment Approved!</b>\n\n"
            f"Your {package.title()} package is now active.\n"
            f"Expiry: {expiry}"
        )

        bot.answer_callback_query(
            call.id,
            "Payment approved."
        )

    else:
        con.execute(
            "UPDATE payments SET status='rejected' WHERE id=?",
            (payment_id,)
        )

        con.commit()
        con.close()

        bot.send_message(
            uid,
            "Your payment request was rejected. "
            "Please contact Support if you need help."
        )

        bot.answer_callback_query(
            call.id,
            "Payment rejected."
        )


# ==================================================
# ADMIN REPLY
# ==================================================

@bot.message_handler(commands=["reply"])
def admin_reply(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split(maxsplit=2)

    if len(parts) < 3:
        bot.reply_to(
            message,
            "Format:\n/reply USER_ID Your message"
        )
        return

    try:
        uid = int(parts[1])

        bot.send_message(
            uid,
            "<b>Support Reply</b>\n\n" + parts[2]
        )

        bot.reply_to(message, "Reply sent.")

    except Exception:
        bot.reply_to(
            message,
            "Unable to send reply. Check the User ID."
        )


# ==================================================
# ADMIN BROADCAST
# ==================================================

@bot.message_handler(commands=["broadcast"])
def broadcast(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split(maxsplit=1)

    if len(parts) < 2:
        bot.reply_to(
            message,
            "Format:\n/broadcast Your announcement"
        )
        return

    con = connect()

    users = con.execute(
        "SELECT user_id FROM users"
    ).fetchall()

    con.close()

    sent = 0

    for row in users:
        try:
            bot.send_message(row[0], parts[1])
            sent += 1
        except Exception:
            pass

    bot.reply_to(
        message,
        f"Broadcast completed.\nSent to: {sent} users."
    )


# ==================================================
# ADMIN POST UPDATE
# ==================================================

@bot.message_handler(commands=["update"])
def post_update(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split(maxsplit=1)

    if len(parts) < 2:
        bot.reply_to(
            message,
            "Format:\n/update Your update message"
        )
        return

    update_text = parts[1]

    con = connect()

    con.execute("""
    INSERT INTO updates (message, created)
    VALUES (?, ?)
    """, (
        update_text,
        datetime.utcnow().isoformat()
    ))

    users = con.execute(
        "SELECT user_id FROM users"
    ).fetchall()

    con.commit()
    con.close()

    sent = 0

    for row in users:
        try:
            bot.send_message(
                row[0],
                "<b>Bot Update</b>\n\n" + update_text
            )
            sent += 1
        except Exception:
            pass

    bot.reply_to(
        message,
        f"Update published to {sent} users." )
    
# ==================================================
# HELP COMMAND
# ==================================================

@bot.message_handler(commands=["help"])
def help_command(message):
    bot.send_message(
        message.chat.id,
        "<b>Tweek CC Help</b>\n\n"
        "Use the buttons to navigate the bot.\n\n"
        "• /start - Start Tweek CC\n"
        "• /menu - Open main menu\n\n"
        "For assistance, use Customer Support."
    )


# ==================================================
# SUBSCRIPTION STATUS
# ==================================================

@bot.message_handler(commands=["subscription"])
def subscription_status(message):
    uid = message.from_user.id

    sub = get_subscription(uid)

    if not sub:
        bot.send_message(
            message.chat.id,
            "You don't have an active subscription."
        )
        return

    package = sub.get("package", "Unknown")
    expires = sub.get("expires", "Unknown")

    bot.send_message(
        message.chat.id,
        "<b>Your Subscription</b>\n\n"
        f"Package: {package.title()}\n"
        f"Expires: {expires}"
    )


# ==================================================
# QUICK MESSAGE LIST COMMAND
# ==================================================

@bot.message_handler(commands=["quicklist"])
def quick_list_command(message):
    if not is_admin(message.from_user.id):
        return

    con = connect()

    rows = con.execute("""
    SELECT id, title, message
    FROM quick_messages
    ORDER BY id DESC
    """).fetchall()

    con.close()

    if not rows:
        bot.reply_to(message, "No Quick Messages saved.")
        return

    for row in rows:
        bot.send_message(
            message.chat.id,
            f"<b>{row[1]}</b>\n\n{row[2]}"
        )


# ==================================================
# TELEGRAM BOT COMMANDS MENU
# ==================================================

def configure_bot_commands():
    try:
        bot.set_my_commands([
            types.BotCommand(
                "start",
                "Start Tweek CC"
            ),
            types.BotCommand(
                "menu",
                "Open main menu"
            )
        ])

        logging.info("Bot commands menu configured.")

    except Exception as error:
        logging.error(
            "Unable to configure bot commands: %s",
            error
        )


# ==================================================
# FLASK HEALTH CHECK
# ==================================================

@app.route("/")
def home():
    return "Tweek CC is running."


@app.route("/health")
def health():
    return {
        "status": "online",
        "bot": "Tweek CC"
    }


# ==================================================
# START FLASK SERVER
# ==================================================

def run_flask():
    port = int(os.getenv("PORT", "8080"))

    app.run(
        host="0.0.0.0",
        port=port,
        use_reloader=False
    )


# ==================================================
# MAIN STARTUP
# ==================================================

if __name__ == "__main__":

    logging.info("Starting Tweek CC...")

    init_db()

    configure_bot_commands()

    Thread(
        target=run_flask,
        daemon=True
    ).start()

    logging.info("Tweek CC is now online.")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
