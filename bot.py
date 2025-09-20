# متغير لتتبع من تم إرسال رسالة الاشتراك له بالفعل
notified_users = set()
import json
import telebot
from flask import Flask, request
import threading
from telebot import types
from aliexpress_api import AliexpressApi, models
import re
import os
from urllib.parse import urlparse, parse_qs
import urllib.parse
import requests
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Initialize the bot with the token
TELEGRAM_TOKEN_BOT = os.getenv('TELEGRAM_BOT_TOKEN')
ALIEXPRESS_API_PUBLIC = os.getenv('ALIEXPRESS_API_PUBLIC')
ALIEXPRESS_API_SECRET = os.getenv('ALIEXPRESS_API_SECRET')

# Check if required environment variables are set
if not TELEGRAM_TOKEN_BOT:
    print("❌ Error: TELEGRAM_BOT_TOKEN environment variable is not set!")
    exit(1)

if not ALIEXPRESS_API_PUBLIC or not ALIEXPRESS_API_SECRET:
    print("❌ Error: ALIEXPRESS_API_PUBLIC and ALIEXPRESS_API_SECRET environment variable is not set!")
    exit(1)

bot = telebot.TeleBot(TELEGRAM_TOKEN_BOT)

# Initialize Aliexpress API
try:
    aliexpress = AliexpressApi(ALIEXPRESS_API_PUBLIC, ALIEXPRESS_API_SECRET,
                               models.Language.AR, models.Currency.EUR, 'telegramBot')
    print("AliExpress API initialized successfully.")
except Exception as e:
    print(f"Error initializing AliExpress API: {e}")

# قاعدة بيانات للمنتجات الخاصة (صورة ورسالة ثابتة)
special_products = {
    "1005006871234567": {
        "image": "https://i.postimg.cc/custom-phone.jpg",
        "message": "🔥 الهاتف الأكثر مبيعاً! 🔥\n\n✔️ شاشة عالية الجودة\n✔️ بطارية تدوم طويلاً\n✔️ سعر لا يقاوم 🚀"
    },
    "1005001234567890": {
        "image": "https://i.postimg.cc/custom-headphones.jpg",
        "message": "🎧 سماعات بلوتوث احترافية 🎧\n\nجودة صوت استثنائية، تصميم مريح، وسعر مناسب للجميع!"
    }
}

# Keyboards
keyboardStart = types.InlineKeyboardMarkup(row_width=1)
btn3 = types.InlineKeyboardButton("❤️ اشترك في القناة للمزيد من العروض ❤️", url="https://t.me/aymen_coupons")
btn4 = types.InlineKeyboardButton("🎬 شاهد كيفية عمل البوت 🎬", url="https://t.me/aymen_coupons/9")
keyboardStart.add(btn3, btn4)

keyboard = types.InlineKeyboardMarkup(row_width=1)
btn3 = types.InlineKeyboardButton("❤️ اشترك في القناة للمزيد من العروض ❤️", url="https://t.me/aymen_coupons")
keyboard.add(btn3)

keyboard_games = types.InlineKeyboardMarkup(row_width=1)
btn2 = types.InlineKeyboardButton("⭐️ لعبة Merge boss ⭐️", url="https://s.click.aliexpress.com/e/_DlCyg5Z")
btn3 = types.InlineKeyboardButton("⭐️ لعبة Fantastic Farm ⭐️", url="https://s.click.aliexpress.com/e/_DBBkt9V")
btn4 = types.InlineKeyboardButton("⭐️ لعبة قلب الاوراق Flip ⭐️", url="https://s.click.aliexpress.com/e/_DdcXZ2r")
btn5 = types.InlineKeyboardButton("⭐️ لعبة GoGo Match ⭐️", url="https://s.click.aliexpress.com/e/_DDs7W5D")
keyboard_games.add(btn2, btn3, btn4, btn5)

# === Functions ===

def resolve_full_redirect_chain(link):
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    try:
        session_req = requests.Session()
        response = session_req.get(link, allow_redirects=True, timeout=10, headers=headers)
        final_url = response.url
        # if star redirect with redirectUrl param
        if "star.aliexpress.com" in final_url:
            parsed_url = urlparse(final_url)
            params = parse_qs(parsed_url.query)
            if 'redirectUrl' in params:
                return params['redirectUrl'][0]
        return final_url
    except requests.RequestException as e:
        print(f"Error resolving link: {e}")
        return link

def extract_product_id(link):
    resolved_link = resolve_full_redirect_chain(link)
    # standard /item/ID.html
    match = re.search(r'/item/(\d+)\.html', resolved_link)
    if match:
        return match.group(1)
    # coin/bundle pattern
    coin_match = re.search(r'productIds=(\d+)', resolved_link)
    if coin_match:
        return coin_match.group(1)
    # fallback long number
    match_alt = re.search(r'(\d{13,})', resolved_link)
    if match_alt:
        return match_alt.group(1)
    return None

def generate_coin_affiliate_link(product_id):
    try:
        coin_index_url = f"https://m.aliexpress.com/p/coin-index/index.html?_immersiveMode=true&from=syicon&productIds={product_id}"
        affiliate_link = aliexpress.get_affiliate_links(coin_index_url)
        return affiliate_link[0].promotion_link
    except Exception as e:
        print(f"Coin affiliate error: {e}")
        return None

def generate_bundle_affiliate_link(product_id, original_link):
    try:
        # Try new BundleDeals2 URL first
        bundle_url_new = f"https://www.aliexpress.com/ssr/300000512/BundleDeals2?disableNav=YES&_immersiveMode=true&productIds={product_id}"
        try:
            affiliate_new = aliexpress.get_affiliate_links(bundle_url_new)
            if affiliate_new and len(affiliate_new) > 0:
                return affiliate_new[0].promotion_link
        except Exception:
            # ignore and try old method
            pass

        # fallback to old share URL
        bundle_url_old = f'https://star.aliexpress.com/share/share.htm?platform=AE&businessType=ProductDetail&redirectUrl={original_link}?sourceType=560&aff_fcid='
        affiliate_old = aliexpress.get_affiliate_links(bundle_url_old)
        return affiliate_old[0].promotion_link
    except Exception as e:
        print(f"Error in bundle link generation: {e}")
        return None


def extract_image(resolved_link, product_id):
    img_link = None
    try:
        resp = requests.get(resolved_link, timeout=8, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        # og:image
        img_match = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', resp.text)
        if img_match:
            img_link = img_match.group(1)
        else:
            # try imagePath in JSON structures
            json_img = re.search(r'"imagePath"\s*:\s*"(https:[^"\\]+)"', resp.text)
            if json_img:
                img_link = json_img.group(1).replace('\\u002F', '/')
    except Exception as e:
        print(f"Error extracting image: {e}")

    if not img_link and product_id:
        # CDN fallback
        img_link = f"https://ae01.alicdn.com/kf/{product_id}_1.jpg"
    return img_link

# New helper to get store info (API first, then scraping), and normalize rating as percent
def get_store_info(product_id, resolved_link):
    store_name = None
    store_rating_percent = None
    orders = None

    # --- Try API ---
    try:
        details = aliexpress.get_products_details(
            [product_id],
            fields=["product_title", "product_main_image_url", "store_name", "store_rate", "orders"]
        )
        if details and len(details) > 0:
            store_name = getattr(details[0], 'store_name', None)
            store_rating_raw = getattr(details[0], 'store_rate', None)
            orders = getattr(details[0], 'orders', None)
            # normalize rating
            if store_rating_raw is not None:
                try:
                    s = str(store_rating_raw).strip()
                    if '%' in s:
                        store_rating_percent = s if s.endswith('%') else s + '%'
                    else:
                        val = float(s)
                        if val <= 5:
                            # scale 0-5 => percent
                            p = round((val / 5.0) * 100, 1)
                        else:
                            # assume already percent-like (0-100)
                            p = round(val, 1)
                        # nice formatting
                        store_rating_percent = f"{int(p) if p.is_integer() else p}%"
                except Exception:
                    store_rating_percent = None
    except Exception as e:
        print(f"API store info error: {e}")

    # --- Scraping fallback ---
    if not store_name or not store_rating_percent or not orders:
        try:
            resp = requests.get(resolved_link, timeout=8, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
            html = resp.text
            # store name patterns
            if not store_name:
                m = re.search(r'"storeName"\s*:\s*"([^"]+)"', html) or re.search(r'"sellerName"\s*:\s*"([^"]+)"', html)
                if m:
                    store_name = m.group(1)
            # store rating patterns (positiveRate or storeRate)
            if not store_rating_percent:
                m = re.search(r'"positiveRate"\s*:\s*"?([\d\.]+)%?"?', html)
                if m:
                    try:
                        val = float(m.group(1))
                        store_rating_percent = f"{int(val) if val.is_integer() else val}%"
                    except:
                        store_rating_percent = None
                else:
                    m2 = re.search(r'"storeRate"\s*:\s*"?([\d\.]+)"?', html)
                    if m2:
                        try:
                            val = float(m2.group(1))
                            if val <= 5:
                                p = round((val / 5.0) * 100, 1)
                            else:
                                p = round(val, 1)
                            store_rating_percent = f"{int(p) if p.is_integer() else p}%"
                        except:
                            store_rating_percent = None
            # orders / tradeCount
            if not orders:
                mo = re.search(r'"tradeCount"\s*:\s*([\d,]+)', html) or re.search(r'"orders"\s*:\s*([\d,]+)', html)
                if mo:
                    orders = mo.group(1)
                    orders = orders.replace(',', '')
        except Exception as e:
            print(f"Scraping store info error: {e}")

    # Final normalization: if still None, set to 'غير متوفر'
    store_name = store_name if store_name else 'غير متوفر'
    store_rating_percent = store_rating_percent if store_rating_percent else 'غير متوفر'
    orders = orders if orders else 'غير متوفر'

    return store_name, store_rating_percent, orders

# === Bot Handlers ===

@bot.message_handler(commands=['start'])
def welcome_user(message):
    username = message.from_user.first_name if message.from_user and message.from_user.first_name else "صديقي"
    bot.send_message(
        message.chat.id,
        f"مرحبا {username}\n"
        "انسخ رابط المنتج من تطبيق Aliexpress والصقه هنا في البوت، وسيعطيك روابط تخفيض تصل حتى 50%!\n\n"
        "تابع قناتنا للبقاء مطلعاً على أحدث العروض: https://t.me/aymen_coupons",
        reply_markup=keyboardStart)

@bot.message_handler(func=lambda message: True)
def echo_all(message):
    try:
        link = extract_link(message.text)

        # ✅ الرسالة الترويجية الفورية
        bot.send_message(
            message.chat.id,
            "⚡ إشترك بالقناة لتكون أول من يستفيد من التخفيضات الرائعة 🎁🔥\n@aymen_coupons"
        )

        sent_message = bot.send_message(message.chat.id, '⏳ المرجو الانتظار قليلا...')
        message_id = sent_message.message_id

        if link and "aliexpress.com" in link and not ("p/shoppingcart" in message.text.lower()):
            get_affiliate_links(message, message_id, link)
        else:
            bot.delete_message(message.chat.id, message_id)
            bot.send_message(message.chat.id, "❌ الرابط غير صحيح! أرسل رابط منتج فقط.")
    except Exception as e:
        print(f"Error in echo_all: {e}")


def extract_link(text):
    link_pattern = r'https?://\S+|www\.\S+'
    links = re.findall(link_pattern, text)
    return links[0] if links else None


def get_affiliate_links(message, message_id, link):
    try:
        resolved_link = resolve_full_redirect_chain(link)
        product_id = extract_product_id(resolved_link)

        coin_affiliate_link = generate_coin_affiliate_link(product_id)
        bundle_affiliate_link = generate_bundle_affiliate_link(product_id, resolved_link)
        super_links = aliexpress.get_affiliate_links(
            f'https://star.aliexpress.com/share/share.htm?platform=AE&businessType=ProductDetail&redirectUrl={resolved_link}?sourceType=562&aff_fcid='
        )[0].promotion_link
        limit_links = aliexpress.get_affiliate_links(
            f'https://star.aliexpress.com/share/share.htm?platform=AE&businessType=ProductDetail&redirectUrl={resolved_link}?sourceType=561&aff_fcid='
        )[0].promotion_link

        # ✅ جلب معلومات المتجر (API -> scraping) ونضمن قيم افتراضية
        store_name, store_rating_percent, orders = get_store_info(product_id, resolved_link)

        # Product details (no product rating shown at the top)
        title_link, img_link = None, None
        try:
            product_details = aliexpress.get_products_details(
                [product_id],
                fields=["product_title", "product_main_image_url"]
            )
            if product_details and len(product_details) > 0:
                title_link = product_details[0].product_title
                img_link = product_details[0].product_main_image_url
        except Exception as e:
            print(f"Product details error: {e}")

        if not img_link:
            img_link = extract_image(resolved_link, product_id)

        bot.delete_message(message.chat.id, message_id)

        message_text = ""
        if title_link:
            message_text += f"🛒 منتجك: {title_link}\n\n"

        message_text += "قارن بين الأسعار واشتري بأرخص سعر:🔥\n\n"
        if coin_affiliate_link:
            message_text += f"💰 عرض العملات:\n{coin_affiliate_link}\n\n"
        if bundle_affiliate_link:
            message_text += f"📦 عرض ال Bundle Deals:\n{bundle_affiliate_link}\n\n"
        message_text += f"💎 عرض السوبر:\n{super_links}\n\n"
        message_text += f"🔥 عرض محدود:\n{limit_links}\n\n"

        # ✅ معلومات المتجر والمبيعات في الأخير (دائماً تُعرض، حتى لو غير متوفر)
        message_text += f"🏪 اسم المتجر: {store_name}\n"
        message_text += f"⭐️ تقييم المتجر: {store_rating_percent}\n"
        message_text += f"📦 عدد مبيعات المنتج: {orders}\n\n"

        message_text += "#Aymencouponsbot ✅"

        if img_link:
            bot.send_photo(message.chat.id, img_link, caption=message_text, reply_markup=keyboard)
        else:
            bot.send_message(message.chat.id, message_text, reply_markup=keyboard)
    except Exception as e:
        print(f"Error in get_affiliate_links: {e}")
        bot.send_message(message.chat.id, "حدث خطأ 🤷🏻‍♂️")

# Flask webhook
app = Flask(__name__)

@app.route('/webhook', methods=['POST'])
def webhook():
    json_str = request.get_data().decode('UTF-8')
    update = telebot.types.Update.de_json(json_str)
    bot.process_new_updates([update])
    return 'OK', 200

if __name__ == "__main__":
    webhook_url = os.getenv('WEBHOOK_URL')
    if webhook_url:
        threading.Thread(target=lambda: app.run(host='0.0.0.0', port=5000)).start()
        bot.remove_webhook()
        bot.set_webhook(url=webhook_url)
    else:
        bot.remove_webhook()
        bot.infinity_polling(none_stop=True, timeout=10, long_polling_timeout=5)
