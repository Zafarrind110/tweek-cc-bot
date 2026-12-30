Tweek CC - کثیراللسانی ابتدائی بوٹ

یہ ورژن:
- Telegram کی language_code سے زبان خودکار منتخب کرنے کی کوشش کرتا ہے۔
- /language fr جیسے کمانڈ سے دستی زبان تبدیل کرتا ہے۔
- Deep Translator کے ذریعے 100 سے زیادہ زبانوں میں مینو/پیغامات ترجمہ کرنے کی کوشش کرتا ہے۔
- ترجمہ انٹرنیٹ اور تیسرے فریق کے مفت ترجمہ سروس پر منحصر ہے؛ ہر زبان یا ہر وقت دستیابی کی ضمانت نہیں۔
- کسٹمر کی اصل درخواست ایڈمن کو بھیجتا ہے، مگر ADMIN_ID لازمی ہے۔
- ادائیگی خودکار verify نہیں کرتا۔ قیمتیں، پیکجز اور اصل payment flow ابھی شامل کرنا باقی ہے۔

سیٹ اپ:
1) پہلے BotFather میں /revoke کریں کیونکہ پچھلا Token چیٹ میں ظاہر ہوچکا ہے۔
2) GitHub repository میں تمام فائلیں اپلوڈ کریں۔
3) Render میں New > Blueprint سے repository جوڑیں۔
4) Environment Variables میں BOT_TOKEN (نیا token) اور ADMIN_ID (آپ کا Telegram numeric ID) سیٹ کریں۔
5) Deploy کریں۔

زبان تبدیل کرنے کی مثالیں:
 /language en
 /language ur
 /language ar
 /language fr
 /language es
 /language de
 /language tr
 /language hi
 /language zh-CN

نوٹ: Render Free سروس idle ہونے پر sleep ہو سکتی ہے؛ مستقل 24/7 uptime کی ضمانت نہیں۔
