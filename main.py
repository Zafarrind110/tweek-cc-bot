
import os
import re
import io
import sqlite3
import logging
import time
import requests
import qrcode
import telebot

from datetime import datetime, timedelta
from threading import Thread
from flask import Flask
from telebot import types

# ==================================================
# T W E E K CC BOT
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

if not TOKEN or not ADMIN_ID:
    raise RuntimeError(
        "Set BOT_TOKEN and ADMIN_ID in environment variables."
    )

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

DB = "tweek.db"

# Per-user conversation state (support, payment flow, admin forms).
STATES = {}

# ==================================================
# 13 FEATURES - ORIGINAL NAMES PRESERVED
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
Kill the Card
"""

FEATURES = [
    x.strip()
    for x in FEATURE_NAMES.strip().splitlines()
    if x.strip()
]

if len(FEATURES) != 14:
    raise RuntimeError("Exactly 13 feature names are required.")

# Short commands for feature buttons

COMMANDS = {
    "bin": "BIN Lookup",
    "info": "Info",
    "secure3ds": "3D Secure Card Lookup",
    "nonvbv": "2D Non-VBV Card Lookup",
    "massbin": "Mass cc Checker (Upload .txt file)",
    "stripe": "Stripe Auth Card",
    "braintree": "Braintree (B3) Charge $1",
    "upgrade": "Plan Upgrade to VIP",
    "feature9": "Feature 9",
    "feature10": "Feature 10",
    "feature11": "Feature 11",
    "feature12": "Feature 12",
    "feature13": "Feature 13",
    "killthecard": "Kill the Card"
}

# ==================================================
# PACKAGES - ORIGINAL PRICES PRESERVED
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
        "features": 14
    }
}

# ==================================================
# PAYMENT WALLETS - ORIGINAL ADDRESSES PRESERVED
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

# ==================================================
# LANGUAGES - ORIGINAL LIST PRESERVED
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

    cur.execute("""
    CREATE TABLE IF NOT EXISTS killed_card_refs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        label TEXT NOT NULL,
        last4 TEXT NOT NULL,
        status TEXT DEFAULT 'archived',
        created TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS crypto_amounts (
        package TEXT,
        method TEXT,
        amount TEXT,
        PRIMARY KEY (package, method)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS bot_settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS quick_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        message TEXT
    )
    """)

    
    # Default welcome message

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

    # Default USDT prices for all three USDT networks

    for package, amount in {
        "gold": "30",
        "platinum": "120",
        "diamond": "200"
    }.items():

        for network in (
            "USDT_TRC20",
            "USDT_BEP20",
            "USDT_ERC20"
        ):

            cur.execute("""
            INSERT OR IGNORE INTO crypto_amounts
            (package, method, amount)
            VALUES (?, ?, ?)
            """, (package, network, amount))

        con.commit()
    con.close()


init_db()


def get_welcome_message():
    """Return the configured welcome text, falling back to a safe default."""
    con = connect()
    try:
        row = con.execute(
            "SELECT setting_value FROM bot_settings WHERE setting_key = ?",
            ("welcome_message",)
        ).fetchone()
        return row[0] if row and row[0] else (
            "Welcome to <b>Tweek CC</b>!\\n\\nChoose an option to continue."
        )
    finally:
        con.close()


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
    return int(user_id) == ADMIN_ID


def get_subscription(user_id):
    con = connect()

    row = con.execute("""
    SELECT package, expires
    FROM subscriptions
    WHERE user_id=? AND active=1
    """, (user_id,)).fetchone()

    con.close()

    if not row:
        return None

    try:
        expiry = datetime.fromisoformat(row[1])

        if expiry <= datetime.utcnow():
            con = connect()
            con.execute(
                "UPDATE subscriptions SET active=0 WHERE user_id=?",
                (user_id,)
            )
            con.commit()
            con.close()
            return None

    except (ValueError, TypeError):
        return None

    return {
        "package": row[0],
        "expires": row[1]
    }


def has_access(user_id, feature_index):
    sub = get_subscription(user_id)

    if not sub:
        return False

    package = sub["package"].lower()

    if package not in PACKAGES:
        return False

    return feature_index < PACKAGES[package]["features"]


# ==================================================
# MAIN REPLY KEYBOARD
# ==================================================

def main_keyboard():
    # Keep the persistent home keyboard simple: exactly four buttons.
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    kb.row(
        types.KeyboardButton("🚀 Start Tweek CC"),
        types.KeyboardButton("📋 Main Menu")
    )
    kb.row(
        types.KeyboardButton("💳 Payment"),
        types.KeyboardButton("🎧 Support")
    )

    return kb


# ==================================================
# MAIN MENU REPLY KEYBOARD
# ==================================================

def main_menu_keyboard():
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    menu_options = [
        "Browse packages",
        "Payment options",
        "Manage subscriptions",
        "Latest updates",
        "Customer support",
        "Change language",
        "Get help"
    ]

    for i in range(0, len(menu_options), 2):
        kb.row(*[
            types.KeyboardButton(x)
            for x in menu_options[i:i + 2]
        ])

    kb.row(
        types.KeyboardButton("Back to features")
    )

    return kb


# ==================================================
# PACKAGE KEYBOARD
# ==================================================

def packages_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=1)

    for key, package in PACKAGES.items():
        kb.add(
            types.InlineKeyboardButton(
                f"{package['name']} - {package['price']}",
                callback_data=f"package:{key}"
            )
        )

    return kb


# ==================================================
# PAYMENT NETWORK KEYBOARD
# ==================================================

def payment_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    for key, value in PAYMENTS.items():
        kb.add(
            types.InlineKeyboardButton(
                value[0],
                callback_data=f"paymethod:{key}"
            )
        )

    return kb


# ==================================================
# ADMIN KEYBOARD
# ==================================================

def admin_menu():
    kb = types.InlineKeyboardMarkup(row_width=2)

    options = [
        ("Users", "admin:users"),
        ("Payments", "admin:payments"),
        ("Subscriptions", "admin:subs"),
        ("Updates", "admin:updates"),
        ("Edit Welcome", "admin:welcome"),
        ("Quick Messages", "admin:quick")
    ]

    for title, callback in options:
        kb.add(
            types.InlineKeyboardButton(
                title,
                callback_data=callback
            )
        )

    return kb


# ==================================================
# FEATURE COMMAND INSTRUCTIONS
# ==================================================

FEATURE_COMMANDS = {
    "BIN Lookup": "/bin",
    "Info": "/info",
    "3D Secure Card Lookup": "/secure3ds",
    "2D Non-VBV Card Lookup": "/nonvbv",
    "Mass cc Checker (Upload .txt file)": "/massbin",
    "Stripe Auth Card": "/stripe",
    "Braintree (B3) Charge $1": "/braintree",
    "Plan Upgrade to VIP": "/upgrade",
    "Feature 9": "/feature9",
    "Feature 10": "/feature10",
    "Feature 11": "/feature11",
    "Feature 12": "/feature12",
    "Feature 13": "/feature13",
    "Kill the Card": "/killthecard"
}


def show_feature_instruction(message, feature):
    command = FEATURE_COMMANDS.get(feature)

    if not command:
        return

    bot.send_message(
        message.chat.id,
        f"<b>{feature}</b>\n\n"
        "To use this feature, enter its command:\n\n"
        f"<code>{command}</code>\n\n"
        "Tap the command or type it in the chat."
    )


# ==================================================
# START COMMAND
# ==================================================

@bot.message_handler(commands=["start"])
def start_command(message):
    save_user(message.from_user)

    bot.send_message(
        message.chat.id,
        get_welcome_message(),
        reply_markup=main_keyboard()
    )


# ==================================================
# OPEN MAIN MENU COMMAND
# ==================================================

@bot.message_handler(commands=["menu"])
def open_main_menu(message):
    save_user(message.from_user)

    bot.send_message(
        message.chat.id,
        "<b>Tweek CC Main Menu</b>\n\nChoose an option:",
        reply_markup=main_menu_keyboard()
    )


# ==================================================
# REPLY KEYBOARD BUTTON HANDLER
# ==================================================

@bot.message_handler(
    func=lambda m: (
        bool(m.text)
        and m.text in (
            ["🚀 Start Tweek CC", "📋 Main Menu", "💳 Payment", "🎧 Support",
             "Start Tweek CC", "Open main menu", "Payment options",
             "Customer support", "Back to features"]
            + FEATURES
            + [
                "Browse packages",
                "Payment options",
                "Manage subscriptions",
                "Latest updates",
                "Customer support",
                "Change language",
                "Get help"
            ]
        )
    )
)
def keyboard_button_handler(message):
    save_user(message.from_user)

    text = message.text

    if text in ("🚀 Start Tweek CC", "Start Tweek CC"):
        bot.send_message(
            message.chat.id,
            get_welcome_message(),
            reply_markup=main_keyboard()
        )

    elif text in ("📋 Main Menu", "Open main menu"):
        bot.send_message(
            message.chat.id,
            "<b>Tweek CC Main Menu</b>\n\nChoose an option:",
            reply_markup=main_menu_keyboard()
        )

    elif text == "Back to features":
        bot.send_message(
            message.chat.id,
            "Choose a feature:",
            reply_markup=main_keyboard()
        )

    elif text in FEATURES:
        show_feature_instruction(message, text)

    elif text == "Browse packages":
        bot.send_message(
            message.chat.id,
            "<b>Choose your package:</b>",
            reply_markup=packages_keyboard()
        )

    elif text in ("💳 Payment", "Payment options"):
        bot.send_message(
            message.chat.id,
            "Select a package first:",
            reply_markup=packages_keyboard()
        )

    elif text == "Manage subscriptions":
        sub = get_subscription(message.from_user.id)

        if sub:
            bot.send_message(
                message.chat.id,
                "<b>Your Subscription</b>\n\n"
                f"Package: {sub['package'].title()}\n"
                f"Expiry: {sub['expires']}"
            )
        else:
            bot.send_message(
                message.chat.id,
                "You don't have an active subscription."
            )

    elif text == "Latest updates":
        show_updates_for_user(message)

    elif text in ("🎧 Support", "Customer support"):
        STATES[message.from_user.id] = {
            "step": "support"
        }

        bot.send_message(
            message.chat.id,
            "Send your support message."
        )

    elif text == "Change language":
        bot.send_message(
            message.chat.id,
            "Choose your language:",
            reply_markup=language_keyboard()
        )

    elif text == "Get help":
        bot.send_message(
            message.chat.id,
            "<b>Tweek CC Help</b>\n\n"
            "Choose a feature button to see its command.\n"
            "Use /menu to open the main menu.\n"
            "Contact Customer Support for assistance."
        )
        
# ==================================================
# FEATURE ACCESS AND COMMAND HANDLERS
# ==================================================

def feature_index(feature_name):
    try:
        return FEATURES.index(feature_name)
    except ValueError:
        return -1


def archive_card_reference(message):
    """Archive a non-sensitive card reference; never accept full card data."""
    parts = (message.text or "").split()
    if len(parts) != 3:
        bot.reply_to(
            message,
            "Usage: <code>/killthecard label last4</code>\n"
            "Example: <code>/killthecard sample 1234</code>\n\n"
            "Only a label and the last 4 digits are saved. Never send a full card number, CVV, PIN, or expiry."
        )
        return

    label = parts[1][:40]
    last4 = parts[2]
    if not label or not re.fullmatch(r"\d{4}", last4):
        bot.reply_to(message, "Please provide a short label and exactly 4 digits for the last-four reference.")
        return

    con = connect()
    try:
        con.execute(
            "INSERT INTO killed_card_refs (user_id, label, last4, status, created) VALUES (?, ?, ?, ?, ?)",
            (message.from_user.id, label, last4, "archived", datetime.now().isoformat(timespec="seconds"))
        )
        con.commit()
    finally:
        con.close()

    bot.reply_to(
        message,
        f"Archived reference <b>{label}</b> ending in <code>{last4}</code>.\n"
        "This only saves an inactive reference in this bot; it does not block or deactivate a bank-issued card."
    )


def run_feature(message, feature_name):
    uid = message.from_user.id
    index = feature_index(feature_name)

    if index < 0:
        return

    if not has_access(uid, index):
        bot.reply_to(
            message,
            "This feature requires an active subscription."
        )
        return

    # Safe informational/archive feature handling only.
    # No live card testing, authorization or charging.

    if feature_name == "Kill the Card":
        archive_card_reference(message)

    elif feature_name == "BIN Lookup":
        bin_lookup(message)

    elif feature_name == "Info":
        user_info(message)

    elif feature_name == "Mass cc Checker (Upload .txt file)":
        mass_bin_lookup(message)

    else:
        bot.reply_to(
            message,
            f"<b>{feature_name}</b>\n\n"
            "This feature is currently available as an "
            "information-only or official sandbox option."
        )


# ==================================================
# USER INFORMATION
# ==================================================

def user_info(message):
    user = message.from_user

    bot.reply_to(
        message,
        "<b>Your Information</b>\n\n"
        f"User ID: <code>{user.id}</code>\n"
        f"Username: @{user.username or 'Not set'}\n"
        f"Name: {user.first_name or 'User'}\n"
        f"Language: {get_language(user.id)}"
    )


# ==================================================
# PUBLIC BIN INFORMATION LOOKUP
# ==================================================

def lookup_bin_data(bin_number):
    if not re.fullmatch(r"\d{6,8}", bin_number):
        return None

    try:
        response = requests.get(
            f"https://lookup.binlist.net/{bin_number}",
            headers={"Accept-Version": "3"},
            timeout=12
        )

        if response.status_code != 200:
            return None

        return response.json()

    except requests.RequestException:
        return None


def bin_lookup(message):
    parts = message.text.split(maxsplit=1)

    if len(parts) < 2:
        bot.reply_to(
            message,
            "Usage:\n/bin 457173"
        )
        return

    bin_number = parts[1].strip()

    if not re.fullmatch(r"\d{6,8}", bin_number):
        bot.reply_to(
            message,
            "Please enter a valid 6-8 digit BIN/IIN prefix."
        )
        return

    data = lookup_bin_data(bin_number)

    if not data:
        bot.reply_to(
            message,
            "BIN information is unavailable."
        )
        return

    country = data.get("country") or {}
    bank = data.get("bank") or {}
    number = data.get("number") or {}

    country_name = country.get("name", "Unknown")
    country_code = country.get("alpha2", "Unknown")
    bank_name = bank.get("name", "Unknown")
    scheme = data.get("scheme") or "Unknown"
    card_type = data.get("type") or "Unknown"
    brand = data.get("brand") or "Unknown"

    output = (
        "<b>BIN Information</b>\n\n"
        f"BIN: <code>{bin_number}</code>\n"
        f"Country: {country_name}\n"
        f"Country Code: {country_code}\n"
        f"Bank: {bank_name}\n"
        f"Scheme: {scheme}\n"
        f"Type: {card_type}\n"
        f"Brand: {brand}\n"
        f"Prepaid: {data.get('prepaid', 'Unknown')}"
    )

    bot.reply_to(message, output)


# ==================================================
# MASS BIN INFORMATION
# ==================================================

def mass_bin_lookup(message):
    bot.reply_to(
        message,
        "Upload a .txt file containing only public "
        "6-8 digit BIN/IIN prefixes.\n\n"
        "Full card numbers and security codes are not accepted."
    )


@bot.message_handler(
    content_types=["document"],
    func=lambda m: (
        m.from_user.id in STATES
        and STATES[m.from_user.id].get("step") == "massbin"
    )
)
def receive_mass_bin_file(message):
    document = message.document

    if not document.file_name.lower().endswith(".txt"):
        bot.reply_to(message, "Please upload a .txt file.")
        return

    try:
        file_info = bot.get_file(document.file_id)
        downloaded = bot.download_file(file_info.file_path)

        if len(downloaded) > 1024 * 1024:
            bot.reply_to(message, "File is too large. Maximum 1 MB.")
            return

        content = downloaded.decode(
            "utf-8",
            errors="ignore"
        )

        values = []

        for line in content.splitlines():
            value = line.strip()

            if re.fullmatch(r"\d{6,8}", value):
                values.append(value)

        values = list(dict.fromkeys(values))[:50]

        if not values:
            bot.reply_to(
                message,
                "No valid BIN/IIN prefixes found."
            )
            return

        output = "<b>BIN Information Results</b>\n\n"

        for value in values:
            data = lookup_bin_data(value)

            if not data:
                output += f"{value}: Unavailable\n"
                continue

            country = (data.get("country") or {}).get(
                "name", "Unknown"
            )

            bank = (data.get("bank") or {}).get(
                "name", "Unknown"
            )

            output += (
                f"BIN: <code>{value}</code>\n"
                f"Country: {country}\n"
                f"Bank: {bank}\n\n"
            )

        bot.send_message(message.chat.id, output)

    except Exception:
        bot.reply_to(
            message,
            "Unable to process this file."
        )


# ==================================================
# SHORT FEATURE COMMANDS
# ==================================================

def register_feature_command(command, feature_name):

    def handler(message):
        run_feature(message, feature_name)

    bot.message_handler(
        commands=[command]
    )(handler)


for command, feature_name in COMMANDS.items():
    register_feature_command(command, feature_name)


# ==================================================
# MASS BIN COMMAND STATE
# ==================================================

@bot.message_handler(commands=["massbin"])
def massbin_command(message):
    index = feature_index(
        "Mass cc Checker (Upload .txt file)"
    )

    if not has_access(message.from_user.id, index):
        bot.reply_to(
            message,
            "This feature requires an active subscription."
        )
        return

    STATES[message.from_user.id] = {
        "step": "massbin"
    }

    bot.reply_to(
        message,
        "Upload your .txt file with public 6-8 digit BIN/IIN prefixes."
    )


# ==================================================
# OTHER FEATURE COMMANDS
# ==================================================

@bot.message_handler(commands=[
    "secure3ds",
    "nonvbv",
    "stripe",
    "braintree",
    "upgrade",
    "feature9",
    "feature10",
    "feature11",
    "feature12",
    "feature13",
    "killthecard"
])
def safe_feature_placeholder(message):
    command = message.text.split()[0].replace("/", "").lower()

    feature_name = COMMANDS.get(command)

    if not feature_name:
        bot.reply_to(message, "Unknown feature.")
        return

    run_feature(message, feature_name)

# ==================================================
# PAYMENT AMOUNT MANAGEMENT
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


def save_crypto_amount(package, method, amount):
    con = connect()

    con.execute("""
    INSERT OR REPLACE INTO crypto_amounts
    (package, method, amount)
    VALUES (?, ?, ?)
    """, (package, method, str(amount)))

    con.commit()
    con.close()


# ==================================================
# BTC LIVE PRICE
# ==================================================

def get_btc_usd_price():
    try:
        response = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "bitcoin", "vs_currencies": "usd"},
            timeout=12
        )

        response.raise_for_status()

        price = response.json()["bitcoin"]["usd"]

        if float(price) <= 0:
            return None

        return float(price)

    except Exception as error:
        logging.warning("BTC price unavailable: %s", error)
        return None


def calculate_btc_amount(package):
    package_price = float(
        PACKAGES[package]["price"].replace("$", "")
    )

    btc_price = get_btc_usd_price()

    if not btc_price:
        return None

    return f"{package_price / btc_price:.8f}"


# ==================================================
# SELECT PACKAGE
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("package:")
)
def select_package(call):
    package = call.data.split(":", 1)[1]

    if package not in PACKAGES:
        bot.answer_callback_query(
            call.id,
            "Invalid package."
        )
        return

    STATES[call.from_user.id] = {
        "step": "select_payment",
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
# GENERATE PAYMENT QR
# ==================================================

def create_payment_qr(address):
    qr = qrcode.QRCode(
        version=1,
        box_size=8,
        border=3
    )

    qr.add_data(address)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    output = io.BytesIO()
    output.name = "payment_qr.png"

    image.save(output, format="PNG")
    output.seek(0)

    return output


# ==================================================
# SELECT PAYMENT NETWORK
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("paymethod:")
)
def select_payment_method(call):
    uid = call.from_user.id
    method = call.data.split(":", 1)[1]

    if method not in PAYMENTS:
        bot.answer_callback_query(
            call.id,
            "Invalid payment network."
        )
        return

    state = STATES.get(uid, {})

    package = state.get("package")

    if not package or package not in PACKAGES:
        bot.answer_callback_query(
            call.id,
            "Please select a package first."
        )
        return

    network_name, address = PAYMENTS[method]

    if method == "BTC":
        amount = calculate_btc_amount(package)
        currency = "BTC"
    else:
        amount = get_crypto_amount(package, method)
        currency = "USDT" if method.startswith("USDT_") else (
            "USDC" if method.startswith("USDC_") else "TRX"
        )

    # Always show the wallet address.
    # Never hide the address because an amount is unavailable.

    if amount:
        amount_text = f"{amount} {currency}"
    else:
        amount_text = (
            "Amount temporarily unavailable. "
            "Contact Admin before sending payment."
        )

    STATES[uid] = {
        "step": "payment_proof",
        "package": package,
        "method": method,
        "amount": amount,
        "currency": currency
    }

    bot.answer_callback_query(call.id)

    payment_text = (
        "<b>Payment Details</b>\n\n"
        f"Package: {PACKAGES[package]['name']}\n"
        f"Network: {network_name}\n"
        f"Amount: <code>{amount_text}</code>\n\n"
        "<b>Wallet Address:</b>\n"
        f"<code>{address}</code>\n\n"
        "Send the payment to this address and submit "
        "your transaction proof here.\n\n"
        "Payment will be reviewed by Admin. "
        "It is not automatically verified."
    )

    bot.send_message(
        call.message.chat.id,
        payment_text
    )

    try:
        qr = create_payment_qr(address)

        bot.send_photo(
            call.message.chat.id,
            qr,
            caption=f"{network_name} Wallet QR"
        )

    except Exception as error:
        logging.warning("QR generation failed: %s", error)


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
    state = STATES.get(uid, {})

    package = state.get("package")
    method = state.get("method")
    amount = state.get("amount")

    if not package or not method:
        STATES.pop(uid, None)

        bot.reply_to(
            message,
            "Payment session expired. Please start again."
        )
        return

    if not amount:
        bot.reply_to(
            message,
            "The payment amount is unavailable. "
            "Please contact Admin before sending payment."
        )
        return

    if message.photo:
        proof = message.photo[-1].file_id
        proof_type = "photo"

    elif message.document:
        proof = message.document.file_id
        proof_type = "document"

    elif message.text:
        proof = message.text.strip()
        proof_type = "text"

    else:
        bot.reply_to(
            message,
            "Please send a transaction screenshot, document, "
            "or transaction reference."
        )
        return

    if not proof:
        bot.reply_to(message, "Invalid payment proof.")
        return

    con = connect()

    cur = con.execute("""
    INSERT INTO payments
    (user_id, package, method, amount, proof, status, created)
    VALUES (?, ?, ?, ?, ?, 'pending', ?)
    """, (
        uid,
        package,
        method,
        str(amount),
        proof,
        datetime.utcnow().isoformat()
    ))

    payment_id = cur.lastrowid

    con.commit()
    con.close()

    STATES.pop(uid, None)

    bot.reply_to(
        message,
        "<b>Payment Proof Submitted</b>\n\n"
        f"Payment ID: {payment_id}\n"
        "Your payment is pending Admin review."
    )

    admin_text = (
        "<b>New Payment Submission</b>\n\n"
        f"Payment ID: {payment_id}\n"
        f"User ID: <code>{uid}</code>\n"
        f"Package: {package.title()}\n"
        f"Network: {method}\n"
        f"Amount: {amount}\n"
        f"Proof Type: {proof_type}\n\n"
        f"Review with /admin"
    )

    try:
        bot.send_message(ADMIN_ID, admin_text)

        if proof_type == "photo":
            bot.send_photo(ADMIN_ID, proof)

        elif proof_type == "document":
            bot.send_document(ADMIN_ID, proof)

        elif proof_type == "text":
            bot.send_message(
                ADMIN_ID,
                f"Transaction Reference:\n{proof}"
            )

    except Exception as error:
        logging.error(
            "Admin payment notification failed: %s",
            error
        )


# ==================================================
# ADMIN SET PAYMENT AMOUNT
# ==================================================

@bot.message_handler(commands=["setamount"])
def set_payment_amount(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split()

    if len(parts) != 4:
        bot.reply_to(
            message,
            "Format:\n"
            "/setamount gold USDT_TRC20 30"
        )
        return

    _, package, method, amount = parts

    package = package.lower()
    method = method.upper()

    if package not in PACKAGES:
        bot.reply_to(message, "Invalid package.")
        return

    if method not in PAYMENTS:
        bot.reply_to(message, "Invalid payment network.")
        return

    try:
        amount_value = float(amount)

        if amount_value <= 0:
            raise ValueError

    except ValueError:
        bot.reply_to(
            message,
            "Enter a valid positive amount."
        )
        return

    save_crypto_amount(
        package,
        method,
        amount_value
    )

    bot.reply_to(
        message,
        f"Amount saved successfully.\n\n"
        f"Package: {package.title()}\n"
        f"Network: {method}\n"
        f"Amount: {amount_value}"
    )


# ==================================================
# ADMIN VIEW PAYMENT AMOUNTS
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
            "No payment amounts configured."
        )
        return

    output = "<b>Configured Payment Amounts</b>\n\n"

    for package, method, amount in rows:
        output += (
            f"{package.title()} | {method}\n"
            f"Amount: {amount}\n\n"
        )

    output += (
        "BTC amount is calculated from the live BTC/USD rate."
    )

    bot.send_message(message.chat.id, output)

# ==================================================
# LANGUAGE KEYBOARD
# ==================================================

def language_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=3)

    for code, name in LANGUAGES.items():
        kb.add(
            types.InlineKeyboardButton(
                name,
                callback_data=f"lang:{code}"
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
# LATEST UPDATES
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
        output += (
            f"{row[1]}\n"
            f"{row[0]}\n\n"
        )

    bot.send_message(message.chat.id, output)


@bot.message_handler(commands=["updates"])
def updates_command(message):
    show_updates_for_user(message)


# ==================================================
# CUSTOMER SUPPORT
# ==================================================

@bot.message_handler(commands=["support"])
def support_command(message):
    save_user(message.from_user)
    STATES[message.from_user.id] = {
        "step": "support"
    }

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

    if not support_message:
        bot.reply_to(message, "Please send a valid message.")
        return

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

    try:
        bot.send_message(
            ADMIN_ID,
            "<b>New Support Request</b>\n\n"
            f"User ID: <code>{uid}</code>\n"
            f"Message:\n{support_message}\n\n"
            f"Reply using:\n/reply {uid} Your message"
        )
    except Exception as error:
        logging.error("Support notification failed: %s", error)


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
        SELECT id, user_id, package, method, amount
        FROM payments
        WHERE status='pending'
        ORDER BY id DESC
        LIMIT 30
        """).fetchall()

        con.close()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "No pending payments."
            )
        else:
            kb = types.InlineKeyboardMarkup(row_width=1)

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
        LIMIT 50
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
            "Publish an update using:\n/update Your message"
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
# EDIT WELCOME MESSAGE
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
            "Maximum welcome message length is 3500 characters."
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
# QUICK MESSAGE MANAGER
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
# SAVE QUICK MESSAGE TITLE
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


# ==================================================
# SAVE QUICK MESSAGE CONTENT
# ==================================================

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
# PAYMENT REVIEW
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
            "Payment already reviewed."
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
        f"Status: {status}",
        reply_markup=kb
    )

    if proof:
        try:
            bot.send_message(
                call.message.chat.id,
                f"Proof Reference:\n<code>{proof}</code>"
            )
        except Exception:
            pass

    bot.answer_callback_query(call.id)


# ==================================================
# APPROVE / REJECT PAYMENT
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

    action, payment_text = call.data.split(":", 1)

    try:
        payment_id = int(payment_text)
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

        expiry = (
            now + timedelta(days=PACKAGES[package]["days"])
        ).isoformat()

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
            f"Your {package.title()} package is active.\n"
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
            "Please contact Customer Support."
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
# ADMIN PUBLISH UPDATE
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
        f"Update published to {sent} users."
    )


# ==================================================
# FIX MASS BIN COMMAND STATE
# ==================================================

def mass_bin_lookup(message):
    STATES[message.from_user.id] = {
        "step": "massbin"
    }

    bot.reply_to(
        message,
        "Upload a .txt file containing only public "
        "6-8 digit BIN/IIN prefixes."
    )
# ==============================
# PART 6/6 - FINAL
# ==============================

@bot.message_handler(commands=["help"])
def help_command(message):
    save_user(message.from_user)
    text = (
        "<b>🔥 Tweek CC - Help Center</b>\n\n"
        "Use the commands below:\n\n"
        "/start - Start the bot\n"
        "/menu - Open main menu\n"
        "/help - Get help\n"
        "/subscription - Check your subscription\n"
        "/updates - Latest updates\n"
        "/support - Contact support\n\n"
        "To use a feature, tap its button or enter its command."
    )
    bot.send_message(message.chat.id, text, reply_markup=main_keyboard())


@bot.message_handler(commands=["subscription"])
def subscription_command(message):
    save_user(message.from_user)
    sub = get_subscription(message.from_user.id)

    if not sub:
        bot.send_message(
            message.chat.id,
            "You don't have an active subscription.\n\n"
            "Open the main menu and browse packages."
        )
        return

    package = sub["package"]
    expires = sub["expires"]

    try:
        expiry_date = datetime.fromisoformat(expires)
        if expiry_date <= datetime.utcnow():
            bot.send_message(
                message.chat.id,
                "Your subscription has expired."
            )
            return
    except Exception:
        pass

    bot.send_message(
        message.chat.id,
        f"<b>💎 Your Subscription</b>\n\n"
        f"Package: <b>{package}</b>\n"
        f"Expires: <b>{expires}</b>\n"
        "Status: <b>Active</b>"
    )
    
        



def configure_bot_commands():
    try:
        # Clear old command scopes
        bot.delete_my_commands(
            scope=types.BotCommandScopeDefault()
        )
        bot.delete_my_commands(
            scope=types.BotCommandScopeAllPrivateChats()
        )
        bot.delete_my_commands(
            scope=types.BotCommandScopeAllGroupChats()
        )
        bot.delete_my_commands(
            scope=types.BotCommandScopeAllChatAdministrators()
        )

        # Public commands
        bot.set_my_commands(
            [
                types.BotCommand("start", "Start Tweek CC"),
                types.BotCommand("menu", "Open main menu"),
                types.BotCommand("bin", "BIN Lookup"),
                types.BotCommand("info", "User Information"),
                types.BotCommand("secure3ds", "3D Secure Feature"),
                types.BotCommand("nonvbv", "2D Non-VBV Feature"),
                types.BotCommand("massbin", "Mass BIN Lookup"),
                types.BotCommand("stripe", "Stripe Feature"),
                types.BotCommand("upgrade", "Upgrade to VIP"),
                types.BotCommand("feature9", "Feature 9"),
                types.BotCommand("feature10", "Feature 10"),
                types.BotCommand("feature11", "Feature 11"),
                types.BotCommand("feature12", "Feature 12"),
                types.BotCommand("feature13", "Feature 13"),
                types.BotCommand("killthecard", "Archive card reference (last 4 only)"),
            ],
            scope=types.BotCommandScopeDefault()
        )

        # Admin chat gets the public commands plus the private admin command.
        # Chat-specific command scopes override the default command list.
        bot.set_my_commands(
            [
                types.BotCommand("start", "Start Tweek CC"),
                types.BotCommand("menu", "Open main menu"),
                types.BotCommand("bin", "BIN Lookup"),
                types.BotCommand("info", "User Information"),
                types.BotCommand("secure3ds", "3D Secure Feature"),
                types.BotCommand("nonvbv", "2D Non-VBV Feature"),
                types.BotCommand("massbin", "Mass BIN Lookup"),
                types.BotCommand("stripe", "Stripe Feature"),
                types.BotCommand("upgrade", "Upgrade to VIP"),
                types.BotCommand("feature9", "Feature 9"),
                types.BotCommand("feature10", "Feature 10"),
                types.BotCommand("feature11", "Feature 11"),
                types.BotCommand("feature12", "Feature 12"),
                types.BotCommand("feature13", "Feature 13"),
                types.BotCommand("killthecard", "Archive card reference (last 4 only)"),
                types.BotCommand("admin", "Open Admin Panel")
            ],
            scope=types.BotCommandScopeChat(chat_id=ADMIN_ID)
        )

        logging.info("All bot commands configured successfully.")

    except Exception as e:
        logging.error(f"Command configuration error: {e}")


# ==================================================
# BOT STARTUP
# ==================================================

@app.route("/")
def health_check():
    return "Tweek CC Bot is running", 200


def start_bot():
    configure_bot_commands()

    # A rolling deployment can briefly overlap the old container.
    # Retry Telegram polling if the first getUpdates request gets a 409.
    while True:
        try:
            logging.info("Starting Telegram polling...")
            bot.infinity_polling(
                skip_pending=True,
                timeout=30,
                long_polling_timeout=25
            )
            logging.warning("Telegram polling stopped; retrying in 10 seconds.")
        except Exception as error:
            logging.exception("Telegram polling failed; retrying in 10 seconds: %s", error)

        time.sleep(10)


if __name__ == "__main__":
    from threading import Thread

    Thread(
        target=start_bot,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080)),
        use_reloader=False
    )
