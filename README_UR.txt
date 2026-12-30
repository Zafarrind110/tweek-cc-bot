Tweek CC — Multilingual Telegram Bot

Tweek CC is a multilingual Telegram bot with feature management, subscription packages, cryptocurrency payment requests, customer support, and an admin control panel.

1. Main Features

- 13 customizable feature slots.
- Automatic slash-command generation from feature names.
- 36-language selection system.
- Automatic language detection using Telegram "language_code".
- User information and subscription details.
- Gold, Platinum, and Diamond packages.
- Cryptocurrency payment instructions and QR codes.
- Payment proof submission and manual admin approval.
- Customer support through the bot.
- Admin replies and announcements.
- User database and subscription management.
- SQLite database for persistent storage.
- Flask health-check endpoint.

2. Feature Slots

The bot supports 13 feature slots.

Configured Features

1. BIN Lookup — Public BIN/IIN information, including bank, country, card network, and card type where available.
2. Info — Telegram user ID, username, account details, language, package, and subscription status.
3. 3D Secure Card Lookup — Public BIN information only. test live 3D Secure status.
4. 2D Non-VBV Card Lookup — Public Card Information through BIN Does test payment authorization.
5. Mass cc Checker — Upload a TXT file containing  prefixes to retrieve card's information in bulk.
6. Stripe Auth Card — Reserved for official Stripe -environment functionality.
7. Braintree Charge $1 Test — Reserved for official Braintree test-environment functionality.
8. Plan Upgrade to VIP — View packages and submit an upgrade/payment request.

Reserved Feature Slots

9. Feature 9
10. Feature 10
11. Feature 11
12. Feature 12
13. Feature 13

Feature names can be customized in the configuration.

Important: Feature names and commands do not automatically mean every external integration is implemented. Stripe and Braintree sandbox integrations require their respective official test credentials and implementation.

3. Command System

Each configured feature has its own slash command.

Examples:

- "/bin_lookup"
- "/info"
- "/3d_secure_card_lookup"
- "/2d_non_vbv_card_lookup"
- "/mass_bin_lookup"
- "/stripe_sandbox_test"
- "/braintree_sandbox_test"
- "/plan_upgrade_to_vip"

Commands are generated from the configured feature names.

4. Subscription Packages

Package| Duration| Price
Gold| 30 Days| $30
Platinum| 180 Days| $120
Diamond| 365 Days| $200

Package Access

- Gold: First 8 features.
- Platinum: First 12 features.
- Diamond: All 13 features.

Access is controlled by subscription status and package permissions.

5. Cryptocurrency Payments

Supported payment methods:

Cryptocurrency| Network
BTC| Bitcoin
USDT| TRC20
USDT| BEP20
USDT| ERC20
USDC| BEP20
SOL| Solana
TRX| TRON

Payment Process

1. Select a subscription package.
2. Select a cryptocurrency and network.
3. View the configured payment amount.
4. View the wallet address and QR code.
5. Submit a transaction hash or payment screenshot.
6. Admin reviews the payment.
7. Admin approves or rejects the request.

Payment verification is manual unless a blockchain verification integration is separately configured. A screenshot alone does not automatically activate a subscription.

6. Admin Panel

The admin panel is intended to provide:

- Total registered users.
- Pending payment requests.
- Approved and rejected payments.
- Active subscriptions.
- User management.
- Subscription approval and extension.
- Subscription cancellation.
- Package management.
- Cryptocurrency amount management.
- Wallet address management.
- Payment request management.
- Customer support replies.
- Broadcast messages.
- Bot updates and announcements.

Crypto amounts and wallet settings should be stored persistently in SQLite.

7. Main Menu

The main Telegram keyboard contains six options:

1. Packages
2. Language
3. Payment
4. Subscription
5. Support
6. Info

8. Languages

The bot is designed to support 36 selectable languages.

Language selection can use Telegram's "language_code" or the "/language" command.

Examples:

- "/language en"
- "/language ur"
- "/language ar"
- "/language fr"
- "/language es"
- "/language de"
- "/language tr"
- "/language hi"
- "/language zh-CN"

Note: Full translation requires every bot message and menu to use the translation system. Selecting a language alone does not guarantee that every message is translated.

9. Customer Support

Users can send support requests directly through the bot.

- User submits a support message.
- Bot forwards the request to the administrator.
- Admin responds through the bot.
- User receives the response.

Admin reply command:

"/reply USER_ID Your message"

Customer support is handled through the bot rather than exposing the administrator's personal contact details.

10. Updates and Broadcasts

Admin can publish updates and send announcements to registered users.

Example commands:

- "/newupdate Your update message"
- "/updates"
- "/broadcast Your announcement"

Broadcasts should only be sent to users who have started the bot and are eligible to receive messages.

11. Environment Variables

Configure these variables in your hosting provider's Environment Variables section:

Variable| Description
"BOT_TOKEN"| Telegram bot token from BotFather
"ADMIN_ID"| Numeric Telegram user ID of the administrator

Never publish your bot token in GitHub or share it publicly.

12. Requirements

Install dependencies using:

pip install -r requirements.txt

Typical requirements:

pyTelegramBotAPI
Flask
requests
qrcode[pil]
deep-translator

Only include dependencies actually imported by the deployed code.

13. Deployment — EthioDeploy

1. Upload the project files to the GitHub repository.
2. Connect the repository to EthioDeploy.
3. Configure "BOT_TOKEN".
4. Configure "ADMIN_ID".
5. Set the start command:

python main.py

6. Install dependencies from "requirements.txt".
7. Deploy the application.
8. Open the Telegram bot and send "/start".
9. Test the main menu, language selection, packages, support, and admin functions.

14. Health Check

The Flask application should provide:

- "/"
- "/health"

These endpoints can be used by the hosting provider to check application availability.

15. Database

SQLite is used for persistent bot data, including:

- Registered users.
- Language preferences.
- Payment requests.
- Subscription records.
- Support requests.
- Updates.
- Configurable payment amounts.
- Wallet settings.

Database records should remain available after application restarts when persistent storage is configured.

16. Security and Usage Policy

- Only public BIN/IIN prefixes should be accepted for BIN lookup.
- Never request full payment card numbers or CVV codes.
- No live card checking or unauthorized payment testing.
- No live Stripe or Braintree charging.
- Sandbox features must use official test environments.
- Payment approval must be handled securely.
- Bot tokens and private credentials must remain secret.

17. Project Status

Tweek CC is designed as a modular Telegram subscription bot. Actual functionality depends on the implementation and configuration of each feature, payment integration, translation system, database, and hosting environment.

Project: Tweek CC
Platform: Telegram
Language: Python
Database: SQLite
Hosting: EthioDeploy
Start File: "main.py"
Start Command: "python main.py"
