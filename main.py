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
        r"_+", "_",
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
    FROM subscriptions
    WHERE user_id=?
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
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)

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

    for key, package in PACKAGES.items():
        kb.add(types.InlineKeyboardButton(
            f"{package['name']} - {package['price']}",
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
            "Pending Payments",
            callback_data="admin:payments"
        ),
        types.InlineKeyboardButton(
            "Users Count",
            callback_data="admin:users"
        )
    )

    kb.add(
        types.InlineKeyboardButton(
            "Subscriptions",
            callback_data="admin:subs"
        ),
        types.InlineKeyboardButton(
            "Updates",
            callback_data="admin:updates"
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
# MASS CC CHECKER - TXT FILE
# ==================================================

def mass_cc_checker(message):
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
        bot.reply_to(
            message,
            "File is too large. Maximum 500 KB."
        )
        return

    file_info = bot.get_file(message.document.file_id)
    downloaded = bot.download_file(file_info.file_path)

    try:
        content = downloaded.decode("utf-8")
    except UnicodeDecodeError:
        bot.reply_to(
            message,
            "Please upload a UTF-8 TXT file."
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
            "No valid 6–8 digit BINs found."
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

    file = io.BytesIO(output.encode("utf-8"))
    file.name = "mass_card_checker_results.txt"

    bot.send_document(
        message.chat.id,
        file,
      caption="Mass Cc Checker Lookup Results")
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

        elif command == "3d_secure_card_lookup":
            bot.reply_to(
                message,
                "Public Card information only.\n"
                "Live 3D Secure verification is available."
            )

        elif command == "2d_non_vbv_card_lookup":
            bot.reply_to(
                message,
                "Public Card information .\n"
                "Payment capability testing is  available."
            )

        elif command == "mass_cc_checker":
            mass_cc_checker(message)

        elif command == "stripe_auth_card_":
            bot.reply_to(
                message,
                "Stripe Test selected.\n\n"
                "Only official Stripe test data and a configured "
                "Stripe account can be used here."
            )

        elif command == "braintree_charge_$1":
            bot.reply_to(
                message,
                "Braintree Charge $1 selected.\y\y"
                "Only official Braintree test data and a configured "
                "sandbox account can be used here."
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
# FEATURE MENU CALLBACK
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("feature:")
)
def feature_menu_callback(call):

    command = call.data.split(":", 1)[1]
    feature = COMMANDS.get(command)

    if not feature:
        bot.answer_callback_query(
            call.id,
            "Feature not found."
        )
        return

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        f"<b>{feature}</b>\n\n"
        f"Command: <code>/{command}</code>\n\n"
        "Use this command to open the feature.")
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
        bot.answer_callback_query(
            call.id,
            "Please select a package first."
        )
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
            "Admin has not configured the crypto amount "
            "for this network."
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

        bot.send_photo(
            call.message.chat.id,
            image,
            caption=text
        )

    except Exception:
        bot.send_message(
            call.message.chat.id,
            text
        )

    STATES[uid] = {
        "step": "proof",
        "package": package,
        "method": method,
        "amount": amount
    }


# ==================================================
# PAYMENT PROOF / TRANSACTION HASH
# ==================================================

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.from_user.id in STATES
        and STATES[m.from_user.id].get("step") == "proof"
    )
)
def receive_payment_proof(message):
    uid = message.from_user.id
    state = STATES.get(uid)

    if not state:
        return

    if message.photo:
        proof = message.photo[-1].file_id

    elif message.text:
        proof = message.text.strip()

        if len(proof) < 8:
            bot.reply_to(
                message,
                "Please send a valid transaction hash or payment proof."
            )
            return

    else:
        return

    con = connect()

    con.execute("""
    INSERT INTO payments
    (user_id, package, method, amount, proof, created)
    VALUES (?, ?, ?, ?, ?, ?)
    """, (
        uid,
        state["package"],
        state["method"],
        state["amount"],
        proof,
        datetime.utcnow().isoformat()
    ))

    con.commit()
    con.close()

    STATES.pop(uid, None)

    bot.reply_to(
        message,
        "Payment proof submitted successfully.\n"
        "Your request is pending Admin review."
    )

    bot.send_message(
        ADMIN_ID,
        "<b>New Payment Request</b>\n\n"
        f"User ID: <code>{uid}</code>\n"
        f"Package: {state['package']}\n"
        f"Method: {state['method']}\n"
        f"Amount: {state['amount']}\n"
        f"Proof: {proof}"
    )


# ==================================================
# SUBSCRIPTION MENU
# ==================================================

@bot.message_handler(
    func=lambda m: m.text == "Subscription"
)
def subscription_menu(message):
    package = get_subscription(message.from_user.id)

    if not package:
        bot.send_message(
            message.chat.id,
            "You currently have no active subscription.",
            reply_markup=packages_keyboard()
        )
        return

    con = connect()

    row = con.execute(
        "SELECT expires FROM subscriptions WHERE user_id=?",
        (message.from_user.id,)
    ).fetchone()

    con.close()

    expiry = row[0] if row else "Unknown"

    bot.send_message(
        message.chat.id,
        "<b>Your Subscription</b>\n\n"
        f"Package: {package.title()}\n"
        f"Expiry: {expiry}")
    # ==================================================
# LANGUAGE MENU
# ==================================================

def language_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=3)

    for code, name in LANGUAGES.items():
        kb.add(types.InlineKeyboardButton(
            name,
            callback_data="lang:" + code
        ))

    return kb


@bot.message_handler(func=lambda m: m.text == "Language")
def language_menu(message):
    bot.send_message(
        message.chat.id,
        "<b>Select Your Language</b>",
        reply_markup=language_keyboard()
    )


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
# PAYMENT BUTTON
# ==================================================

@bot.message_handler(func=lambda m: m.text == "Payment")
def payment_menu(message):
    bot.send_message(
        message.chat.id,
        "Please select a package first:",
        reply_markup=packages_keyboard()
    )


# ==================================================
# SUPPORT
# ==================================================

@bot.message_handler(commands=["support"])
def support_command(message):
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
        f"Message: {support_message}"
    )


@bot.message_handler(func=lambda m: m.text == "Support")
def support_menu(message):
    STATES[message.from_user.id] = {
        "step": "support"
    }

    bot.send_message(
        message.chat.id,
        "Please send your support message."
    )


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
            return

        kb = types.InlineKeyboardMarkup()

        for row in rows:
            kb.add(types.InlineKeyboardButton(
                f"Payment #{row[0]} - {row[2]}",
                callback_data=f"paymentview:{row[0]}"
            ))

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
            return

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

    bot.answer_callback_query(call.id)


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

    payment_id = int(call.data.split(":", 1)[1])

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
        f"Method: {method}\n"
        f"Amount: {amount}\n"
        f"Proof: {proof}\n"
        f"Status: {status}",
        reply_markup=kb
    )

    bot.answer_callback_query(call.id)

    if str(proof).startswith("Ag"):
        try:
            bot.send_photo(
                call.message.chat.id,
                proof,
                caption=f"Payment proof #{payment_id}"
            )
        except Exception:
            pass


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
    payment_id = int(payment_id_text)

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
        days = PACKAGES[package]["days"]

        existing = con.execute("""
        SELECT expires
        FROM subscriptions
        WHERE user_id=? AND active=1
        """, (uid,)).fetchone()

        now = datetime.utcnow()

        if existing:
            try:
                old_expiry = datetime.fromisoformat(existing[0])

                if old_expiry > now:
                    now = old_expiry
            except Exception:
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

        bot.answer_callback_query(call.id, "Payment approved.")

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

        bot.answer_callback_query(call.id, "Payment rejected.")


# ==================================================
# ADMIN SET CRYPTO AMOUNT
# ==================================================

@bot.message_handler(commands=["setamount"])
def set_crypto_amount(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split()

    if len(parts) != 4:
        bot.reply_to(
            message,
            "Format:\n"
            "/setamount gold BTC 30\n\n"
            "Packages: gold, platinum, diamond\n"
            "Networks: BTC, USDT_TRC20, USDT_BEP20, "
            "USDT_ERC20, USDC_BEP20, SOL, TRX"
        )
        return

    package = parts[1].lower()
    method = parts[2].upper()
    amount = parts[3]

    if package not in PACKAGES or method not in PAYMENTS:
        bot.reply_to(message, "Invalid package or network.")
        return

    if not re.fullmatch(r"\d+(\.\d{1,8})?", amount):
        bot.reply_to(message, "Invalid amount.")
        return

    CRYPTO_AMOUNTS[(package, method)] = amount

    bot.reply_to(
        message,
        f"Amount set: {package.title()} / {method} = {amount}"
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
        reply_text = parts[2]

        bot.send_message(
            uid,
            "<b>Support Reply</b>\n\n" + reply_text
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
# ADMIN UPDATES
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


@bot.message_handler(commands=["updates"])
def show_updates(message):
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


# ==================================================
# INFO BUTTON
# ==================================================

@bot.message_handler(func=lambda m: m.text == "Info")
def info_button(message):
    user_info(message)


@bot.message_handler(commands=["info"])
def info_command(message):
    user_info(message)


# ==================================================
# FLASK HEALTH CHECK
# ==================================================

@app.route("/")
def home():
    return "Tweek CC Bot is running."


@app.route("/health")
def health():
    return "OK", 200


# ==================================================
# BOT STARTUP
# ==================================================

from threading import Thread


def run_bot():
    logging.info("Tweek CC Bot starting...")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )


if __name__ == "__main__":
    Thread(
        target=run_bot,
        daemon=True
    ).start()

    port = int(os.getenv("PORT", "8080"))

    app.run(
        host="0.0.0.0",
        port=port)
