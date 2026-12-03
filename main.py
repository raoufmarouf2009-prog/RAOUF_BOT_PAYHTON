# -*- coding: utf-8 -*-
"""
بوت موحّد: جيزي (الهدية اليومية) + أوريدو

- الاشتراك الإجباري: قنوات ملف «الهدية اليومية» (channels.json) وتُدار من لوحة الأدمن.
- هدية جيزي 2 Go Walk & Win: فحص سجل التفعيل وشرط مرور 7 أيام قبل التفعيل.
- أول خطوة دائماً: طلب رقم الهاتف والتحقق من ملكيته قبل عرض القوائم:
    07XXXXXXXX  →  عروض جيزي
    05XXXXXXXX  →  أوريدو (تسجيل دخول بالكود ثم تفعيل الإنترنت)
"""

import telebot
from telebot.types import InlineKeyboardMarkup
from telebot.types import InlineKeyboardButton as _TgInlineKeyboardButton

class InlineKeyboardButton(_TgInlineKeyboardButton):
    """زر تيليغرام مع دعم مظهر الزر عند توفره في إصدار Bot API المستخدم."""
    def __init__(self, text, *args, style=None, **kwargs):
        super().__init__(text, *args, **kwargs)
        if style in ("success", "danger", "primary"):
            # الإصدارات الحديثة من مكتبة TeleBot تُسلسل هذه الخاصية ضمن الزر.
            self.style = style

DEVELOPER_FACEBOOK_URL = "https://www.facebook.com/x.raouf.1k"
DEVELOPER_FOLLOW_TEXT = "تابع المطور على فايسبوك للاطلاع على كل جديد 😍🔥"

def add_developer_button(markup=None):
    """يضيف زر حساب المطور إلى لوحة الأزرار الحالية دون حذف أزرارها."""
    markup = markup or InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("💙 تابع المطور على فايسبوك", url=DEVELOPER_FACEBOOK_URL))
    return markup

def with_developer_follow(text):
    text = str(text or "")
    if DEVELOPER_FOLLOW_TEXT not in text:
        text += "\n\n" + DEVELOPER_FOLLOW_TEXT
    return text

import requests
import logging
import json
import os
import shutil
import threading
import html
import io
import re
import uuid
import base64
import hashlib
import hmac
import sqlite3
from dataclasses import dataclass, field
import time
import urllib.parse
import urllib3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- إعداد السجلات (Logging) ---
logging.basicConfig(
    format='%(asctime)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler('djezzy_bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# --- تحميل إعدادات .env تلقائياً لتسهيل التشغيل من Python 3 / Pydroid ---
def load_local_env():
    """يقرأ KEY=VALUE من ملف .env بجانب السكربت دون طباعة الأسرار."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception as exc:
        logging.warning("تعذر قراءة ملف .env: %s", type(exc).__name__)


load_local_env()

# --- إعدادات البوت (من ملف الهدية اليومية) ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "9282066957:AAENYIt7qC-2yrrrUfpMKSkgnhFC0EjGj9M")
ADMIN_IDS = [8513075128]
DEVELOPER_ID = 8513075128

# المشرفون الإضافيون: تُحفظ آيدياتهم في ملف مستقل حتى لا تضيع بعد إعادة تشغيل البوت.
EXTRA_ADMINS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extra_admins.json")

def load_extra_admins():
    try:
        with open(EXTRA_ADMINS_FILE, "r", encoding="utf-8") as f:
            values = json.load(f)
        if not isinstance(values, list):
            return []
        return sorted({int(value) for value in values if str(value).strip().isdigit()})
    except FileNotFoundError:
        return []
    except Exception as exc:
        logging.error("تعذر تحميل قائمة المشرفين الإضافيين: %s", type(exc).__name__)
        return []

def save_extra_admins(values):
    temp_path = EXTRA_ADMINS_FILE + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(sorted({int(value) for value in values}), f, ensure_ascii=False, indent=2)
    os.replace(temp_path, EXTRA_ADMINS_FILE)

for _extra_admin_id in load_extra_admins():
    if _extra_admin_id not in ADMIN_IDS:
        ADMIN_IDS.append(_extra_admin_id)
BOT_USERNAME = "osuim_ip_bot"
CHANNEL_URL = "https://t.me/osuim_ip_bot"
CHANNEL_USERNAME = "osuim_bot"
DEVELOPER_USERNAME = "top_raouf"
LOG_CHANNEL_ID = "@osuim_bot1"  # قناة النتائج الثابتة داخل الملف الأساسي

# العناوين بخط عريض: يُجعل السطر الأول عريضاً في الرسائل متعددة الأسطر وفي عناوين القوائم المفردة.
# رسائل الحالة ذات السطر الواحد (مثل «جاري الإرسال...») تبقى عادية. النص يُهرَّب بالكامل فلا تتعطل الرسالة.
SINGLE_LINE_TITLES = {"⚙️ لوحة التحكم", "📢 إدارة قنوات الاشتراك"}


def format_title(text):
    text = str(text)
    esc = html.escape(text, quote=False)
    first, sep, rest = esc.partition("\n")
    if (sep == "" and text.strip() not in SINGLE_LINE_TITLES) or not first.strip():
        return esc
    return f"<b>{first}</b>{sep}{rest}"


def clean_visible_message(text):
    """إزالة وسوم HTML والنصوص المهربة التي قد تظهر حرفياً للمستخدم."""
    if not isinstance(text, str):
        return text
    # تحويل \\n و\\t المكتوبة حرفياً إلى فواصل فعلية.
    text = text.replace(r"\n", "\n").replace(r"\t", "\t").replace(r"\r", "")
    # إزالة وسوم التنسيق مع الإبقاء على النص الموجود داخلها.
    text = re.sub(
        r"</?\s*(?:b|strong|i|em|u|s|strike|code|pre|blockquote|tg-spoiler|a)(?:\s+[^>]*)?\s*>",
        "",
        text,
        flags=re.IGNORECASE
    )
    return html.unescape(text)


class FormattedBot(telebot.TeleBot):
    """يرسل الرسائل كنص عادي دون إظهار وسوم HTML أو تسلسلات \\n حرفياً."""

    def send_message(self, chat_id, text, *args, plain=False, **kwargs):
        text = clean_visible_message(text)
        kwargs.pop("parse_mode", None)
        return super().send_message(chat_id, text, *args, **kwargs)

    def edit_message_text(self, text, *args, plain=False, **kwargs):
        text = clean_visible_message(text)
        kwargs.pop("parse_mode", None)
        return super().edit_message_text(text, *args, **kwargs)

    def answer_callback_query(self, callback_query_id, text=None, *args, **kwargs):
        text = clean_visible_message(text) if text is not None else None
        return super().answer_callback_query(callback_query_id, text, *args, **kwargs)

    def send_photo(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_photo(chat_id, *args, **kwargs)

    def send_video(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_video(chat_id, *args, **kwargs)

    def send_animation(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_animation(chat_id, *args, **kwargs)

    def send_document(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_document(chat_id, *args, **kwargs)

    def send_audio(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_audio(chat_id, *args, **kwargs)

    def send_voice(self, chat_id, *args, **kwargs):
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = clean_visible_message(kwargs["caption"])
        kwargs.pop("parse_mode", None)
        return super().send_voice(chat_id, *args, **kwargs)


bot = FormattedBot(BOT_TOKEN, num_threads=20)
executor = ThreadPoolExecutor(max_workers=128)

# --- إعدادات API جيزي ---
CLIENT_ID = os.getenv("DJEZZY_CLIENT_ID", "87pIExRhxBb3_wGsA5eSEfyATloa").strip()
CLIENT_SECRET = os.getenv("DJEZZY_CLIENT_SECRET","uf82p68Bgisp8Yg1Uz8Pf6_v1XYa").strip()
UA = "MobileApp/3.0.0"

HEADERS = {
    'User-Agent': UA,
    'Accept': "application/json",
    'Content-Type': "application/json",
    'accept-language': "ar",
    'Connection': "keep-alive"
}

# جميع ملفات البيانات بجانب ملف السكربت حتى لا تتغير حسب مجلد تشغيل الاستضافة.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def data_file(filename):
    """يعيد مساراً ثابتاً بجانب السكربت، مع ترحيل ملف قديم من مجلد التشغيل عند الحاجة."""
    target = os.path.join(SCRIPT_DIR, filename)
    legacy = os.path.abspath(filename)
    if not os.path.exists(target) and os.path.isfile(legacy) and legacy != target:
        try:
            shutil.copy2(legacy, target)
        except OSError as exc:
            logging.warning("تعذر ترحيل ملف البيانات %s: %s", filename, exc)
    return target

REGISTERED_NUMBERS_FILE = data_file("registered_numbers.json")
CHANNELS_FILE = os.path.join(SCRIPT_DIR, "channels.json")
CHANNELS_BACKUP_FILE = CHANNELS_FILE + ".bak"

# قنوات الاشتراك الإجباري الأساسية المضمنة داخل الملف؛ لا يمكن حذفها من لوحة الأدمن.
DEFAULT_REQUIRED_CHANNELS = [
    {"username": "osuim_bot", "title": "قناة الاشتراك الأساسية 1", "link": "https://t.me/osuim_bot", "is_invite_link": False, "is_default": True},
    {"username": "osuim_bot1", "title": "قناة الاشتراك الأساسية 2", "link": "https://t.me/osuim_bot1", "is_invite_link": False, "is_default": True},
    {"username": "osuim_bot2", "title": "قناة الاشتراك الأساسية 3", "link": "https://t.me/osuim_bot2", "is_invite_link": False, "is_default": True},
]
BROADCAST_FILE = data_file("broadcast_status.json")
SESSIONS_FILE = data_file("user_sessions.json")
VERIFIED_FILE = data_file("verified_sessions.json")   # جلسات التحقق من الملكية (خفية)
SETTINGS_FILE = data_file("settings.json")             # إعدادات يتحكم بها الأدمن (الحد الأقصى للتفعيل)
USERS_FILE = data_file("users.json")                  # سجل كل من تفاعل مع البوت (للإذاعة والنسخ الاحتياطي)
GROUP_ACTIVITY_FILE = data_file("group_activity_users.json")  # آخر وقت توثيق لكل مستخدم في @osuim_bot2

VOTES_FILE = data_file("votes.json")                  # التصويتات (الرابط، الكلمة، من صوّت)
FEATURES_DB = os.path.join(SCRIPT_DIR, "bot_features.sqlite3")

# أزرار لوحة التحكم: لا يُطلب من المشرف الاشتراك الإجباري لاستخدامها (حتى لا يُقفل عليه بعد إضافة قناة)
ADMIN_CALLBACK_PREFIXES = (
    "admin_", "broadcast_", "back_to_admin", "back_to_broadcast", "back_to_channels",
    "add_channel", "delete_channel", "del_channel_",
    "show_channels", "no_channels", "support_", "admin_users", "admin_clear_tokens",
    "admin_referrals", "user_block_", "user_unblock_",
)

# ==========================================
#          حالة المستخدمين (في الذاكرة)
# ==========================================

user_data = {}          # {chat_id: {'step': ..., ...}}  أو {'action': ...} للأدمن
user_locks = {}
user_sessions = {}      # {chat_id: phone}
user_numbers = {}       # {chat_id: {'operator': 'djezzy'|'ooredoo', 'local': '07..', 'intl': '2137..'}}
user_otp_codes = {}
verified_sessions = {}   # {str(chat_id): {intl_number: {verified_at, access_token, refresh_token}}}
verified_lock = threading.Lock()
users_db = {}           # {str(chat_id): {id, first_name, username, joined_at, last_seen, blocked}}
users_lock = threading.Lock()
users_dirty = False
broadcast_lock = threading.Lock()

temp_broadcast = {
    "content_type": None,
    "content": None,
    "caption": None,
    "buttons": []
}

# ==========================================
#             عروض جيزي
# ==========================================

NEW_OFFERS = {}   # لا توجد عروض جيزي أخرى: بقي عرض Scan فقط

FAILURE_MSG_SCAN = "⚠️ لقد استخدمت عرض Scan من قبل 🙅🏻‍♂️"
SCAN_PACKAGE_CODE = None   # ضع كود الباقة هنا إن كان الطلب يحتاجه (مثل {"packageCode": "..."})

# عنوان كل عرض جيزي (scan له مسار خاص: scan reward)
# عروض مسار walk reward: {المفتاح: (العنوان, كود الباقة, الحجم, الصلاحية بالأيام)}
WALK_OFFERS = {
    "walk2": ("2GO اسبوعية 😍🎁", "GIFTWALKWIN2GO", "2 Go", "7"),
    "walk6": ("6Go يومياً 😍🎁", "GIFTWALKWIN6GDAY", "6 Go", "1"),
}

OFFER_TITLES = {
    "scan": "Scan",
    **{k: v[0] for k, v in WALK_OFFERS.items()},
}

# أزرار بدء كل عرض → مفتاح العرض
START_CALLBACKS = {
    "start_walk6": "walk6",
}

SUB_REQUIRED_MSG = "⚠️ عذراً، يجب الاشتراك في القنوات التالية لاستخدام البوت:\n\n👇 اشترك ثم اضغط على تم الاشتراك والبدء"

# ==========================================
#             إعدادات أوريدو (من ملف vvv)
# ==========================================

OOREDOO_BFF = "https://apis.ooredoo.dz/api/ooredoo-bff"
OOREDOO_AUTH = "https://apis.ooredoo.dz/api/auth/realms/myooredoo/protocol/openid-connect/token"
OOREDOO_CLIENT_ID = "myooredoo-app"
OOREDOO_X_VERSION = "1.5.19"
OOREDOO_X_SIG = "ee41e0dcab1ac6840c6d83cba9dcbe1d4b24074fdab16718ae12f48950080114"
OOREDOO_PLATFORM = "android"
OOREDOO_PLATFORM_ORIGIN = "mobile-android"
OOREDOO_FREE_BUNDLE = "BTL_24H_DATA_Free_2Go"   # الهدية المجانية (2جيقا)

# --- تم حذف كتالوج عروض أوريدو المدفوعة بناءً على طلب المستخدم ---

OOREDOO_INTEGRITY_1 = "JWBTpxXcH7KY9EXYeIRp8NjQMx2dt3vF8ejjoARazyoFzOw6Cu8+wkeV+zSVHSTeI6a12SG/FU+Q/9uBrcN71RlYO4CulD2x375NKwJRAInar8DVUilHBKUfjEsoHd6EwfLCfdYzLNXJu9POfEf6tqKn3PUe0pY6qZxWLhyVAFHw8Qwb52ZqdI2soCH4S3mrz+OZL+YovdGSUKlXKIkxVroAMTAg3jljLF7gvXaEsB/O3uW+tbkBMwSX2uTOwf+rh3sgOF/zPhKCFgRvZmU1o87Fa96Y/+wOcK+UpfXTCBYVrvQ1wG6ryC7vHMSqgUhYJK4tbSoti0zv4av9pwxh9Iv2MgsMENjyKBK/TuFZxEG3xQCKj1LTMgn2xBEeKcbsKrEW3xDRwsccGI3D7GHnbUlhdI4ujDIRQVKHaZSwhTp+32Cr4EB/Qt8p/xRbdgCde9MUlM4AYIGlfyVoHSkOvTu5c0DIIy1EhowtAkbKIJl49wsYKWvpT/nXFWzeXP3R2qzaclCnIb9qihhrarmwz8l8XH2T+f7AK2uSNiuWLG5Fy2mM/YLmuJPZT9Ciag/mpy7JGImKNQAcFbSAInBdKQjUKT+COzZfrXj5rwil9/HDMtuzIovq8hrQGY+roTfVPheTLWmcjkVCOL8VXAHjPb22vOuqrkMioWT9CQ5O8RgW7RKHrObeKQMp8F7tSjOqkxYDFkPVN1G4nkEBrTlPKK9YtPl+j7IuH9fGcDTwhCTTqP8peuBryW0L11tApvAEi7VkJyBxpVxW"
OOREDOO_INTEGRITY_2 = "JWBTpxXcH7KR/kzaHeUUydDWODuU4i3H4fL9gCgKzyYfyN4qLJJE8keV+zSVHSTeI6aEyC2tbSza/NGmkflQ/UgaNZSN9SKxz7tcdQckHY25n6mOaDZ9PPMQmF4sKZqDwebce/c1SNGNn6qvTULW/L348aJvy7Vii6dyPTu3OSPV9AwKwGwQKNHN61HyK3jx/fa8Os5ux9u3Q654YLZrAJ99QGEm/C9nEBPmlHC98RjovLGBnuJOGx6k7fnyrt/Ogy5fNg+tBgi5HEsoXDAwutX7TOWfx4YKHpKW//TvPRQgp69e2Xqa+CvGJJ+a/WlPMPhRCSsfo0OG04mVvlkc8eXiLzV/GPuJCEmcRf9Z6V+xoDyMtU7OZ3XT5BMhI/D/N68LsRn/9dIBH6X7n0WAW3tzeKZK1zENWFKrd7aLlzEdwFzO/1JTQsEDom5TRie0Kd5yic4BGvS1C1BsA2wJhzyiZ2j7RUE9m8tOAkPEIs929FYIfmH8XcCQKHT0TqT0+N+wCiyfNawPlDhZWcObscFZeEmKgvqiUFCoCj6xI1hvyHK0nu7fnZ/sGc6oNT/SrFjubYWjOyoYFL7gMnlYAhyjZhjuAwN1m1/wjwrOx8DbFr2NW8qb3hv+CIzK1zL3LDryKjqNkTxcOp4aJnmSTa73guCEmWc7pnLkLw5O8RgW7RKHrObeeQ0l9lu4HWXwlhdWRxvVMQDimhtTrGASL6sIuaxyhOkrH4HFImP70SaCoK9+euMxnzkPjg9HqPIFj+I0KSMloVxW"

# قائمة البروكسيات (اختيارية): ضع البروكسيات الجديدة في DJEZZY_PROXIES مفصولة بفاصلة منقوطة داخل .env.
# تمت إزالة بيانات البروكسي القديمة لأنها كانت ظاهرة داخل الملف ويجب تدويرها.
PROXIES = [
    "gate.busyip.com:18080:bi_23ee2cd9-session-s1-type-residential-mode-sticky:9C0h1L16DX5gwKbv",
    "change4.owlproxy.com:7778:OdL2V2t4g890_custom_zone_DZ_st__city_sid_65553107_time_10:5154213",
    "change4.owlproxy.com:7778:2BSmcdLZwj30_custom_zone_DZ_st__city_sid_38111692_time_5:2675006",
    "change4.owlproxy.com:7778:9jouz4h0GX00_custom_zone_DZ_st__city_sid_15635514_time_5:2674953",
    "change4.owlproxy.com:7778:gjWa50NaK160_custom_zone_DZ_st__city_sid_29052433_time_10:2987777",
    "change4.owlproxy.com:7778:OjM2W9ZeQe10_custom_zone_DZ_st__city_sid_94837844_time_10:2930272",
    "change4.owlproxy.com:7778:USERNAME_5:PASSWORD_5",
]

REGISTER_COOLDOWN_SECONDS = 300  # مدة الانتظار بعد كل تسجيل ناجح (5 دقائق)

OOREDOO_USERS_FILE = data_file("ooredoo_users.json")
ACTIVATIONS_FILE = data_file("ooredoo_activations.json")
OOREDOO_ACCOUNTS_FILE = data_file("ooredoo_accounts.json")   # جلسات أوريدو المحفوظة: {chat_id: {رقم: بيانات}}

ooredoo_data = {}
ooredoo_accounts = {}
activations_data = {}


# جلسة أوريدو: curl_cffi تحاكي متصفح كروم أندرويد (كما في vvv)
try:
    from curl_cffi import requests as cffi_requests
    _oo_session = cffi_requests.Session(impersonate="chrome_android")
except ImportError:
    logging.warning("⚠️ curl_cffi غير مثبّتة: أوريدو قد يُحظر بدونها. شغّل: pip install curl_cffi")
    _oo_session = requests.Session()


file_lock = threading.Lock()


# ==========================================
#             دوال مساعدة
# ==========================================

DEFAULT_MAX_ACTIVATIONS = 2      # الحد الأقصى لتفعيلات الرقم الواحد خلال 24 ساعة (افتراضي)
MAX_ACTIVATIONS_LIMIT = 100      # أعلى قيمة يقبلها الأدمن
settings_lock = threading.Lock()
settings_data = {}


def load_settings():
    global settings_data
    data = {}
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception as e:
            logging.error(f"تعذر قراءة {SETTINGS_FILE}: {e}")
    with settings_lock:
        settings_data = data


def get_max_activations():
    with settings_lock:
        try:
            value = int(settings_data.get('max_activations', DEFAULT_MAX_ACTIVATIONS))
        except (TypeError, ValueError):
            value = DEFAULT_MAX_ACTIVATIONS
    return max(1, min(value, MAX_ACTIVATIONS_LIMIT))


def set_max_activations(value):
    with settings_lock:
        settings_data['max_activations'] = int(value)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(settings_data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_FILE)


# --- وقت الحصول التلقائي على الهدية اليومية (يحدده الأدمن، بتوقيت الجزائر) ---
DEFAULT_AUTO_GIFT_TIME = "00:05"
try:
    from zoneinfo import ZoneInfo
    BOT_TZ = ZoneInfo("Africa/Algiers")
except Exception:
    from datetime import timezone as _tz, timedelta as _td
    BOT_TZ = _tz(_td(hours=1))


def _write_settings_locked():
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(settings_data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def parse_gift_time(text):
    """يقبل وقتاً بصيغة 24 ساعة (يدعم الأرقام العربية). يرجع 'HH:MM' أو None."""
    text = (text or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    text = text.replace("：", ":").replace(".", ":").replace("٫", ":")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return f"{h:02d}:{mi:02d}"
    return None


def get_auto_gift_time():
    with settings_lock:
        value = settings_data.get('auto_gift_time')
    return value if parse_gift_time(value) else DEFAULT_AUTO_GIFT_TIME


def set_auto_gift_time(value):
    """يحفظ الوقت الجديد. يرجع True إن كان الوقت قد مرّ اليوم (فيبدأ التطبيق من الغد)."""
    h, mi = map(int, value.split(":"))
    now = datetime.now(BOT_TZ)
    passed = now >= now.replace(hour=h, minute=mi, second=0, microsecond=0)
    with settings_lock:
        settings_data['auto_gift_time'] = value
        settings_data['auto_gift_last_run'] = now.strftime("%Y-%m-%d") if passed else ''
        _write_settings_locked()
    return passed


def get_auto_gift_last_run():
    with settings_lock:
        return settings_data.get('auto_gift_last_run') or ''


def set_auto_gift_last_run(day):
    with settings_lock:
        settings_data['auto_gift_last_run'] = day
        _write_settings_locked()


# --- وضع الصيانة (يتحكم به الأدمن من لوحة التحكم) ---
MAINTENANCE_MSG = "📌 البوت تحت الصيانة الان ⛔🤖\n\nقم بمتابعة الاخبار في قناة البوت ✅"


def is_maintenance():
    with settings_lock:
        return bool(settings_data.get('maintenance', False))


def set_maintenance(value):
    with settings_lock:
        settings_data['maintenance'] = bool(value)
        _write_settings_locked()


# صيانة مستقلة لكل شبكة، مع بقاء خيار الصيانة العامة كما هو.
OPERATOR_MAINTENANCE_KEYS = {"djezzy": "maintenance_djezzy", "ooredoo": "maintenance_ooredoo"}


def is_operator_maintenance(operator):
    key = OPERATOR_MAINTENANCE_KEYS.get(operator)
    if not key:
        return False
    with settings_lock:
        return bool(settings_data.get(key, False))


def set_operator_maintenance(operator, value):
    key = OPERATOR_MAINTENANCE_KEYS.get(operator)
    if not key:
        return False
    with settings_lock:
        settings_data[key] = bool(value)
        _write_settings_locked()
    return True


def get_registered_operator_counts():
    """عدد المستخدمين الفريدين الذين أكملوا توثيق رقم جيزي أو أوريدو."""
    counts = {"djezzy": set(), "ooredoo": set()}
    try:
        saved = load_saved_numbers()
        for uid, rows in saved.items():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and row.get("operator") in counts:
                    counts[row["operator"]].add(str(uid))
    except Exception as exc:
        logging.warning("تعذر حساب الأرقام المحفوظة: %s", exc)

    # احتياط للحسابات القديمة التي لم تُرحّل إلى سجل الأرقام المحفوظة.
    try:
        for uid, accounts in ooredoo_accounts.items():
            if isinstance(accounts, dict) and accounts:
                counts["ooredoo"].add(str(uid))
    except Exception:
        pass
    try:
        for uid, phones in verified_sessions.items():
            if isinstance(phones, dict) and phones:
                counts["djezzy"].add(str(uid))
    except Exception:
        pass
    return {operator: len(users) for operator, users in counts.items()}


def get_user_operator(chat_id):
    info = user_numbers.get(chat_id)
    if info and info.get("operator") in ("djezzy", "ooredoo"):
        return info.get("operator")
    saved = load_saved_numbers().get(str(chat_id), [])
    if isinstance(saved, list) and saved:
        for row in saved:
            if isinstance(row, dict) and row.get("operator") in ("djezzy", "ooredoo"):
                return row.get("operator")
    if str(chat_id) in ooredoo_accounts and ooredoo_accounts.get(str(chat_id)):
        return "ooredoo"
    if str(chat_id) in verified_sessions and verified_sessions.get(str(chat_id)):
        return "djezzy"
    return None


def maintenance_text():
    """رسالة الصيانة بخط عريض كاملة."""
    return "<b>" + html.escape(MAINTENANCE_MSG, quote=False) + "</b>"


def maintenance_keyboard(operator=None):
    markup = InlineKeyboardMarkup()
    if operator in ("djezzy", "ooredoo"):
        markup.row(InlineKeyboardButton("📨 إرسال بلاغ للمطور", callback_data=f"maintenance_report_{operator}"))
    markup.row(InlineKeyboardButton("قناة الاخبار 💭", url=CHANNEL_URL, style="primary"))
    return markup


def send_maintenance(chat_id, message_id=None, operator=None):
    """رسالة صيانة مخصصة للشبكة مع زر بلاغ للمطور."""
    try:
        if operator in ("djezzy", "ooredoo"):
            label = {"djezzy": "جيزي", "ooredoo": "أوريدو"}[operator]
            message = f"🛠 قسم {label} تحت الصيانة.\nأعد المحاولة لاحقاً أو أرسل بلاغاً للمطور."
        else:
            message = MAINTENANCE_MSG
        edit_or_send(chat_id, message_id, "<b>" + html.escape(message, quote=False) + "</b>",
                     reply_markup=maintenance_keyboard(operator), parse_mode='HTML',
                     disable_web_page_preview=True)
    except Exception as e:
        if "blocked" not in str(e).lower():
            logging.error(f"خطأ في إرسال رسالة الصيانة: {e}")


def get_log_chat_id():
    """قناة النتائج الثابتة المحددة مباشرة في الملف الأساسي."""
    return LOG_CHANNEL_ID


def get_log_chat_title():
    with settings_lock:
        return settings_data.get('log_chat_title') or ''


def set_log_chat(chat_id, title):
    """يحفظ وجهة النتائج. مرّر None لإزالتها."""
    with settings_lock:
        if chat_id is None:
            settings_data.pop('log_chat_id', None)
            settings_data.pop('log_chat_title', None)
        else:
            settings_data['log_chat_id'] = chat_id
            settings_data['log_chat_title'] = title or ''
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(settings_data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_FILE)


def extract_forwarded_chat(message):
    """يرجع الدردشة (قناة/مجموعة) التي أُعيد توجيه الرسالة منها، إن وُجدت."""
    origin = getattr(message, 'forward_origin', None)
    chat = getattr(origin, 'chat', None) if origin else None
    if chat is None:
        chat = getattr(message, 'forward_from_chat', None)
    return chat


def parse_chat_ref(text):
    """يحوّل مدخل الأدمن (آيدي رقمي / @يوزر / رابط t.me) إلى معرّف صالح لتيليجرام، أو None."""
    text = (text or "").strip()
    if re.fullmatch(r'-?\d{5,20}', text):
        return int(text)
    m = (re.search(r't\.me/([a-zA-Z][a-zA-Z0-9_]{3,})', text)
         or re.search(r'^@?([a-zA-Z][a-zA-Z0-9_]{3,})$', text))
    if m and m.group(1).lower() not in ('joinchat', 'c'):
        return f"@{m.group(1)}"
    return None


def validate_log_chat(ref):
    """يتحقق أن البوت يستطيع النشر في الوجهة. يرجع (chat|None, رسالة_خطأ|None)."""
    try:
        chat = bot.get_chat(ref)
    except Exception as e:
        logging.warning(f"تعذر الوصول للدردشة {ref}: {e}")
        return None, "❌ لم أجد هذه القناة/المجموعة، أو البوت غير مضاف إليها.\n\nأضف البوت أولاً (مشرفاً في القناة) ثم أعد المحاولة."
    if chat.type == 'private':
        return None, "⚠️ هذه محادثة خاصة. أرسل قناة أو مجموعة."
    try:
        me = bot.get_me()
        member = bot.get_chat_member(chat.id, me.id)
        status = member.status
        if status in ('left', 'kicked'):
            return None, "❌ البوت غير موجود في هذه الدردشة. أضفه أولاً."
        if chat.type == 'channel' and status != 'creator' and not getattr(member, 'can_post_messages', False):
            return None, "❌ يجب أن يكون البوت مشرفاً في القناة مع صلاحية نشر الرسائل."
        if status == 'restricted' and getattr(member, 'can_send_messages', True) is False:
            return None, "❌ البوت مقيّد من إرسال الرسائل في هذه المجموعة."
    except Exception as e:
        logging.warning(f"تعذر فحص صلاحيات البوت في {chat.id}: {e}")
        return None, "❌ تعذر التحقق من صلاحيات البوت في هذه الدردشة."
    return chat, None


def apply_log_chat(chat_id, chat):
    set_log_chat(chat.id, getattr(chat, 'title', None) or str(chat.id))
    user_data.pop(chat_id, None)
    kind = "القناة" if chat.type == 'channel' else "المجموعة"
    bot.send_message(chat_id, f"✅ تم تحديد {kind}: {chat.title}\n\nسيُنشر البوت نتائج التفعيل هناك فقط، ولن يتحدث في المجموعات.",
                     reply_markup=admin_panel())


def parse_max_activations(text):
    """يقبل رقماً صحيحاً (يدعم الأرقام العربية). يرجع الرقم أو None."""
    text = (text or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if text.isdigit() and 1 <= int(text) <= MAX_ACTIVATIONS_LIMIT:
        return int(text)
    return None


def parse_phone(text):
    """
    يحلل رقم الهاتف ويحدد الشريحة.
    يقبل: 0770123456 / 770123456 / 213770123456 / +213770123456 / 00213770123456
    يرجع None إذا كان الرقم غير صالح، وإلا:
    {'operator': 'djezzy'|'ooredoo', 'local': '07XXXXXXXX', 'intl': '2137XXXXXXXX'}
    """
    digits = re.sub(r'\D', '', str(text or ''))
    if digits.startswith('00213'):
        digits = digits[2:]
    if digits.startswith('213') and len(digits) == 12:
        local = '0' + digits[3:]
    elif len(digits) == 9 and digits[0] in '57':
        local = '0' + digits
    else:
        local = digits
    if not re.fullmatch(r'0[57]\d{8}', local):
        return None
    operator = {'5': 'ooredoo', '7': 'djezzy'}[local[1]]
    return {'operator': operator, 'local': local, 'intl': '213' + local[1:]}


def edit_or_send(chat_id, message_id, text, reply_markup=None, **kwargs):
    """يحاول تعديل الرسالة، وإن فشل يرسل رسالة جديدة."""
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=reply_markup, **kwargs)
            return message_id
        except Exception as e:
            if "message is not modified" in str(e).lower():
                return message_id
    # لا نترك الشاشة القديمة ظاهرة إذا تعذّر تعديلها (مثلاً اختلاف نوع الرسالة).
    if message_id:
        try:
            bot.delete_message(chat_id, message_id)
        except Exception:
            pass
    sent = bot.send_message(chat_id, text, reply_markup=reply_markup, **kwargs)
    return getattr(sent, 'message_id', None)


def run_async(fn, *args):
    """تشغيل دالة في الخلفية مع تسجيل الأخطاء بدل ابتلاعها."""
    def _wrapper():
        try:
            fn(*args)
        except Exception as e:
            logging.error(f"خطأ في {getattr(fn, '__name__', fn)}: {e}", exc_info=True)
    executor.submit(_wrapper)


def clear_flow(chat_id):
    """إنهاء خطوة التسجيل الحالية (مع إبقاء الرقم والشريحة)."""
    user_data.pop(chat_id, None)
    user_otp_codes.pop(chat_id, None)


def item_link(item):
    """رابط قناة/بوت من القاموس دون الاعتماد على وجود username."""
    link = item.get('link')
    if not link and item.get('username'):
        link = f"https://t.me/{item['username']}"
    return fix_link(link) if link else None


# ---- روابط القنوات والبوتات ----
def fix_link(link):
    link = link.strip()
    if link.startswith('@'):
        link = link[1:]
    if not link.startswith('http'):
        if not link.startswith('t.me') and not link.startswith('telegram.me'):
            link = f"https://t.me/{link}"
    return link

def extract_channel_info(link):
    link = link.strip()
    joinchat_match = re.search(r'(?:https?://)?(?:www\.)?t\.me/joinchat/([a-zA-Z0-9_-]+)', link)
    if joinchat_match:
        return {'type': 'joinchat', 'code': joinchat_match.group(1), 'full_link': link}
    normal_match = re.search(r'(?:https?://)?(?:www\.)?t\.me/([a-zA-Z0-9_]+)', link)
    if normal_match:
        return {'type': 'normal', 'username': normal_match.group(1), 'full_link': link}
    at_match = re.search(r'@([a-zA-Z0-9_]+)', link)
    if at_match:
        return {'type': 'normal', 'username': at_match.group(1), 'full_link': f"https://t.me/{at_match.group(1)}"}
    username_match = re.search(r'^([a-zA-Z0-9_]+)$', link)
    if username_match:
        return {'type': 'normal', 'username': username_match.group(1), 'full_link': f"https://t.me/{username_match.group(1)}"}
    return None



def parse_private_chat_input(text):
    """يميّز مدخل الأدمن للقنوات/المجموعات الخاصة:
    ('invite', code, link) رابط دعوة | ('id', chat_id) آيدي أو رابط t.me/c/ | None."""
    t = (text or "").strip()
    m = re.search(r'(?:t|telegram)\.me/joinchat/([A-Za-z0-9_-]+)', t)
    if m:
        return ('invite', m.group(1), f"https://t.me/joinchat/{m.group(1)}")
    m = re.search(r'(?:t|telegram)\.me/\+([A-Za-z0-9_-]+)', t)
    if m:
        return ('invite', m.group(1), f"https://t.me/+{m.group(1)}")
    m = re.search(r'(?:t|telegram)\.me/c/(\d+)', t)
    if m:
        return ('id', int("-100" + m.group(1)))
    if re.fullmatch(r'-\d{5,20}', t):
        return ('id', int(t))
    return None


def _channel_kind_label(chat):
    return "القناة" if getattr(chat, 'type', None) == 'channel' else "المجموعة"


def add_unverified_invite(admin_id, link, code):
    """السلوك القديم: رابط دعوة للعرض فقط بلا تحقق من الاشتراك."""
    channels = load_channels()
    channels.append({'title': f"قناة {len(channels)+1}", 'link': link, 'is_invite_link': True, 'invite_code': code})
    save_channels(channels)
    user_data.pop(admin_id, None)
    bot.send_message(admin_id, f"✅ تمت إضافة رابط الدعوة (للعرض فقط، بدون تحقق من الاشتراك)\n\n🔗 {link}",
                     reply_markup=channels_menu(), disable_web_page_preview=True)


def finish_add_channel(admin_id, ref, invite_link=None):
    """يضيف قناة/مجموعة (عامة أو خاصة) بالآيدي مع تحقق حقيقي من اشتراك المستخدمين.
    يتطلب أن يكون البوت مشرفاً فيها. يرجع True عند النجاح، وعند الفشل يُبقي حالة الأدمن ليعيد المحاولة."""
    cancel = admin_cancel_keyboard()
    try:
        chat = bot.get_chat(ref)
    except Exception as e:
        bot.send_message(admin_id, "❌ تعذر الوصول إلى القناة/المجموعة\n\nأضف البوت إليها مشرفاً ثم أعد المحاولة.\n"
                         + str(e)[:120], reply_markup=cancel)
        return False
    if getattr(chat, 'type', None) not in ('channel', 'group', 'supergroup'):
        bot.send_message(admin_id, "❌ هذه ليست قناة ولا مجموعة", reply_markup=cancel)
        return False
    kind = _channel_kind_label(chat)
    try:
        me = bot.get_me()
        member = bot.get_chat_member(chat.id, me.id)
        status = member.status
    except Exception as e:
        bot.send_message(admin_id, f"❌ تعذر فحص عضوية البوت في {kind}\n{str(e)[:120]}", reply_markup=cancel)
        return False
    if status not in ('administrator', 'creator'):
        bot.send_message(admin_id, f"❌ يجب أن يكون البوت مشرفاً في {kind} حتى يتحقق من اشتراك المستخدمين\n\nارفعه مشرفاً ثم أعد المحاولة (وجّه منشوراً أو اكتب رسالة من جديد).",
                         reply_markup=cancel)
        return False
    channels = load_channels()
    for c in channels:
        if isinstance(c, dict) and c.get('chat_id') == chat.id:
            user_data.pop(admin_id, None)
            bot.send_message(admin_id, f"⚠️ {kind} مضافة مسبقاً: {chat.title}", reply_markup=channels_menu())
            return True
    username = getattr(chat, 'username', None)
    link = invite_link or (f"https://t.me/{username}" if username else None)
    if not link:
        try:
            link = bot.create_chat_invite_link(chat.id, name="اشتراك إجباري").invite_link
        except Exception as e:
            logging.warning(f"تعذر إنشاء رابط دعوة لـ {chat.id}: {e}")
            bot.send_message(admin_id, f"❌ لا يوجد رابط للانضمام إلى {kind}\n\nأعطِ البوت صلاحية «دعوة المستخدمين عبر الرابط» أو ابدأ بإرسال رابط الدعوة (t.me/+xxxx) ثم عرّف {kind}.",
                             reply_markup=cancel)
            return False
    entry = {'chat_id': chat.id, 'title': chat.title or str(chat.id), 'link': link,
             'is_invite_link': False, 'private': not username, 'chat_type': chat.type}
    if username:
        entry['username'] = username
    channels.append(entry)
    save_channels(channels)
    user_data.pop(admin_id, None)
    bot.send_message(admin_id,
                     f"✅ تمت إضافة {kind}{' الخاصة' if not username else ''} بنجاح (مع تحقق فعلي من الاشتراك)\n\n📝 الاسم: {entry['title']}\n🆔 {chat.id}\n🔗 {link}",
                     reply_markup=channels_menu(), disable_web_page_preview=True)
    return True


def capture_channel_group(message):
    """الأدمن يكتب أي رسالة داخل مجموعة خاصة أثناء انتظار التعريف، فيتعرّف عليها البوت بصمت."""
    user = getattr(message, 'from_user', None)
    if not user or user.id not in ADMIN_IDS:
        return False
    st = user_data.get(user.id) or {}
    if st.get('action') != 'waiting_channel_capture':
        return False
    finish_add_channel(user.id, message.chat.id, st.get('link'))
    return True



# ==========================================
#             دوال الملفات
# ==========================================

def load_registered_numbers():
    if os.path.exists(REGISTERED_NUMBERS_FILE):
        try:
            with open(REGISTERED_NUMBERS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return []
    return []

def save_registered_number(number_data):
    numbers = load_registered_numbers()
    numbers.append(number_data)
    with open(REGISTERED_NUMBERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(numbers, f, ensure_ascii=False, indent=2)

def _read_channels_json(path):
    """قراءة ملف قنوات والتحقق من أن محتواه قائمة."""
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("ملف القنوات لا يحتوي على قائمة")
    return data

def _merge_default_required_channels(channels):
    """تضمن وجود القنوات الأساسية أولاً، مع الاحتفاظ بكل القنوات الإضافية."""
    merged = []
    seen = set()
    for item in list(DEFAULT_REQUIRED_CHANNELS) + list(channels or []):
        if not isinstance(item, dict):
            continue
        username = (item.get('username') or '').lstrip('@').strip().lower()
        chat_id = item.get('chat_id')
        key = ('username', username) if username else (('chat_id', str(chat_id)) if chat_id else None)
        if key and key in seen:
            # تبقى النسخة الأساسية المضمنة هي المرجع للقنوات الثلاث.
            continue
        if key:
            seen.add(key)
        merged.append(dict(item))
    return merged


def load_channels():
    # القنوات الثلاث الأساسية مضمنة في الكود، وتُدمج مع القنوات الإضافية المحفوظة.
    for candidate in (CHANNELS_FILE, CHANNELS_BACKUP_FILE):
        if not os.path.exists(candidate):
            continue
        try:
            data = _read_channels_json(candidate)
            corrected_data = []
            for item in data:
                if isinstance(item, str):
                    username = item.replace('@', '').strip()
                    corrected_data.append({
                        'username': username,
                        'title': f"قناة {username}",
                        'link': f"https://t.me/{username}",
                        'is_invite_link': False
                    })
                    logging.warning(f"تم تصحيح قناة من نوع str: {item}")
                elif isinstance(item, dict):
                    corrected_data.append(item)
                else:
                    logging.warning(f"بيانات غير معروفة في القنوات: {type(item)}")
            if len(corrected_data) != len(data) or any(not isinstance(x, dict) for x in data):
                save_channels(corrected_data)
            # إذا استُعيدت القائمة من النسخة الاحتياطية، أعد إنشاء الملف الأساسي.
            elif candidate == CHANNELS_BACKUP_FILE:
                save_channels(corrected_data)
                logging.warning("تم استرجاع قائمة القنوات من النسخة الاحتياطية")
            return _merge_default_required_channels(corrected_data)
        except Exception as e:
            logging.error(f"تعذر تحميل {candidate}: {e}")

    logging.warning("لم يتم العثور على قائمة قنوات صالحة؛ سيتم استخدام القنوات الأساسية المضمنة")
    return _merge_default_required_channels([])

def save_channels(channels):
    """حفظ آمن: نسخة احتياطية ثم كتابة مؤقتة واستبدال ذري للملف."""
    temp_file = CHANNELS_FILE + ".tmp"
    try:
        # لا تستبدل النسخة الاحتياطية إلا إذا كان الملف الحالي صالحاً.
        if os.path.exists(CHANNELS_FILE):
            try:
                _read_channels_json(CHANNELS_FILE)
                with open(CHANNELS_FILE, 'rb') as src, open(CHANNELS_BACKUP_FILE, 'wb') as dst:
                    dst.write(src.read())
            except Exception as backup_error:
                logging.warning(f"لم تُحدّث النسخة الاحتياطية لأن الملف الحالي غير صالح: {backup_error}")

        with open(temp_file, 'w', encoding='utf-8') as f:
            json.dump(channels, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_file, CHANNELS_FILE)
    finally:
        if os.path.exists(temp_file):
            try:
                os.remove(temp_file)
            except OSError:
                pass



def load_broadcast_status():
    if os.path.exists(BROADCAST_FILE):
        try:
            with open(BROADCAST_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {"is_broadcasting": False, "step": None}
    return {"is_broadcasting": False, "step": None}

def save_broadcast_status(status):
    with open(BROADCAST_FILE, 'w', encoding='utf-8') as f:
        json.dump(status, f, ensure_ascii=False, indent=2)

def load_sessions():
    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_sessions():
    with open(SESSIONS_FILE, 'w', encoding='utf-8') as f:
        json.dump(user_sessions, f, ensure_ascii=False, indent=2)


# --- الجلسات الخفية: تثبيت ملكية الرقم لكل مستخدم (لا تظهر له أبداً) ---

def load_verified():
    global verified_sessions
    if os.path.exists(VERIFIED_FILE):
        try:
            with open(VERIFIED_FILE, 'r', encoding='utf-8') as f:
                verified_sessions = json.load(f)
        except Exception:
            verified_sessions = {}


def _save_verified_locked():
    tmp = VERIFIED_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(verified_sessions, f, ensure_ascii=False, indent=2)
    os.replace(tmp, VERIFIED_FILE)


def get_verified(chat_id, intl):
    """يرجع بيانات الجلسة المحفوظة لهذا المستخدم ولهذا الرقم، أو None."""
    with verified_lock:
        sess = verified_sessions.get(str(chat_id), {}).get(intl)
        return dict(sess) if sess else None


def set_verified(chat_id, intl, token_data=None):
    with verified_lock:
        user = verified_sessions.setdefault(str(chat_id), {})
        sess = user.get(intl) or {}
        sess['verified_at'] = int(time.time())
        if token_data:
            if token_data.get('access_token'):
                sess['access_token'] = token_data['access_token']
            if token_data.get('refresh_token'):
                sess['refresh_token'] = token_data['refresh_token']
        user[intl] = sess
        _save_verified_locked()


def drop_verified(chat_id, intl):
    with verified_lock:
        if verified_sessions.get(str(chat_id), {}).pop(intl, None) is not None:
            _save_verified_locked()

def get_stats():
    numbers = load_registered_numbers()
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    total_count = len(numbers)
    today_count = 0
    last_24h_count = 0
    for num in numbers:
        timestamp_str = num.get('timestamp', '')
        if timestamp_str:
            try:
                if timestamp_str.startswith(today_str):
                    today_count += 1
                num_date = datetime.strptime(timestamp_str, "%Y-%m-%d %H:%M:%S")
                time_diff = now - num_date
                if time_diff.total_seconds() < 86400:
                    last_24h_count += 1
            except ValueError:
                if today_str in timestamp_str:
                    today_count += 1
                continue
    return {'total': total_count, 'today': today_count, 'last_24h': last_24h_count}

# --- سجل المستخدمين: كل من فتح البوت (وليس فقط من فعّل عرضاً) ---

USERS_TS_FMT = "%Y-%m-%d %H:%M:%S"


def _save_users_locked():
    global users_dirty
    tmp = USERS_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(users_db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, USERS_FILE)
    users_dirty = False


def load_users():
    """يحمّل السجل ويدمج فيه كل من سبق وفعّل عرضاً (للمستخدمين القدامى)."""
    global users_db
    data = {}
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception as e:
            logging.error(f"تعذر قراءة {USERS_FILE}: {e}")
    for num in load_registered_numbers():
        uid = num.get('user_id')
        if uid and str(uid) not in data:
            ts = num.get('timestamp') or datetime.now().strftime(USERS_TS_FMT)
            data[str(uid)] = {'id': uid, 'first_name': '', 'username': '',
                              'joined_at': ts, 'last_seen': ts, 'blocked': False}

    # ترميم سجل الإذاعة من سجلات الأرقام والجلسات القديمة إن غاب مستخدم عن users.json.
    historical_ids = set()
    try:
        for uid in load_saved_numbers().keys():
            historical_ids.add(str(uid))
    except Exception:
        pass
    for source in (verified_sessions, ooredoo_accounts, ooredoo_data):
        if isinstance(source, dict):
            historical_ids.update(str(uid) for uid, value in source.items() if value)
    for uid in historical_ids:
        if uid.isdigit() and uid not in data:
            data[uid] = {'id': int(uid), 'first_name': '', 'username': '',
                         'joined_at': '', 'last_seen': '', 'blocked': False,
                         'restored_from_legacy': True}
    with users_lock:
        users_db = data
        _save_users_locked()


def track_user(from_user):
    """يسجّل المستخدم (أو يحدّث بياناته) عند أي تفاعل مع البوت."""
    global users_dirty
    if not from_user or getattr(from_user, 'is_bot', False):
        return
    try:
        uid = str(from_user.id)
        now = datetime.now().strftime(USERS_TS_FMT)
        name = from_user.first_name or ''
        uname = from_user.username or ''
        with users_lock:
            u = users_db.get(uid)
            changed = False
            if u is None:
                u = {'id': from_user.id, 'first_name': name, 'username': uname,
                     'joined_at': now, 'last_seen': now, 'blocked': False,
                     'verification_grace_started_at': time.time()}
                users_db[uid] = u
                changed = True
            elif u.get('first_name') != name or u.get('username') != uname:
                u.update(first_name=name, username=uname)
                changed = True
            u['last_seen'] = now
            if changed:
                _save_users_locked()
            else:
                users_dirty = True
    except Exception as e:
        logging.error(f"خطأ في track_user: {e}")



# ==========================================
#   حماية المجموعات وتوثيق النشاط
# ==========================================

GROUP_VERIFICATION_USERNAME = "osuim_bot2"
GROUP_VERIFICATION_URL = "https://t.me/osuim_bot2"
GROUP_VERIFICATION_INTERVAL_SECONDS = 12 * 60 * 60
_group_activity_lock = threading.Lock()
_group_activity_times = {}
_group_activity_loaded = False


def _save_group_activity_locked():
    tmp = GROUP_ACTIVITY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({str(uid): ts for uid, ts in _group_activity_times.items()}, f)
    os.replace(tmp, GROUP_ACTIVITY_FILE)


def _load_group_activity_ids():
    """تحميل آخر وقت توثيق لكل مستخدم؛ السجلات القديمة بلا وقت تعتبر منتهية."""
    global _group_activity_times, _group_activity_loaded
    with _group_activity_lock:
        if _group_activity_loaded:
            return
        try:
            with open(GROUP_ACTIVITY_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                now = time.time()
                _group_activity_times = {
                    int(uid): float(ts)
                    for uid, ts in raw.items()
                    if str(uid).isdigit()
                    and isinstance(ts, (int, float))
                    and 0 <= now - float(ts) < GROUP_VERIFICATION_INTERVAL_SECONDS
                }
            else:
                # الصيغة القديمة كانت قائمة آيديات بلا تواريخ؛ لا يمكن اعتبارها توثيقاً حديثاً.
                _group_activity_times = {}
        except FileNotFoundError:
            _group_activity_times = {}
        except Exception as exc:
            logging.error("تعذر تحميل سجل توثيق المجموعة: %s", exc)
            _group_activity_times = {}
        _group_activity_loaded = True


def has_group_activity(user_id):
    _load_group_activity_ids()
    uid = int(user_id)
    now = time.time()
    with _group_activity_lock:
        verified_at = _group_activity_times.get(uid)
        return verified_at is not None and 0 <= now - verified_at < GROUP_VERIFICATION_INTERVAL_SECONDS


def mark_group_activity(user_id):
    """تجديد توثيق المستخدم لمدة 12 ساعة من آخر رسالة مقبولة في المجموعة."""
    _load_group_activity_ids()
    uid = int(user_id)
    with _group_activity_lock:
        previous = _group_activity_times.get(uid)
        _group_activity_times[uid] = time.time()
        try:
            _save_group_activity_locked()
        except Exception as exc:
            if previous is None:
                _group_activity_times.pop(uid, None)
            else:
                _group_activity_times[uid] = previous
            logging.error("تعذر حفظ توثيق المجموعة: %s", exc)


def require_group_activity(chat_id, user_id):
    """يشترط رسالة مقبولة في مجموعة التوثيق خلال آخر 12 ساعة لكل المستخدمين."""
    if int(user_id) in ADMIN_IDS or has_group_activity(user_id):
        return True
    try:
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🚀 الدخول إلى مجموعة التوثيق", url=GROUP_VERIFICATION_URL))
        bot.send_message(
            chat_id,
            "⏰ انتهت صلاحية توثيقك بعد مرور 12 ساعة.\n"
            "🔄 يجب عليك تجديد التوثيق لمواصلة استخدام البوت.\n\n"
            "📌 لتجديد التوثيق لمدة 12 ساعة جديدة:\n"
            "1️⃣ ادخل إلى مجموعة التوثيق: @osuim_bot2\n"
            "2️⃣ أرسل رسالة واحدة في المجموعة.\n"
            "3️⃣ ارجع إلى البوت وأرسل /start من جديد. 💗",
            reply_markup=markup,
        )
    except Exception as exc:
        logging.error("تعذر إرسال رسالة توثيق المجموعة: %s", exc)
    return False

def users_flush_loop():
    """يحفظ آخر ظهور للمستخدمين دورياً دون كتابة الملف عند كل رسالة."""
    while True:
        time.sleep(60)
        try:
            with users_lock:
                if users_dirty:
                    _save_users_locked()
        except Exception as e:
            logging.error(f"خطأ في حفظ المستخدمين: {e}")


def mark_blocked(uid):
    with users_lock:
        u = users_db.get(str(uid))
        if u and not u.get('blocked'):
            u['blocked'] = True
            _save_users_locked()


ADD_USERS_PROMPT = (
    "➕ إضافة مستخدمين\n\n"
    "أرسل ملفاً نصياً (txt) فيه آيديات المستخدمين، كل سطر فيه آيدي واحد.\n\n"
    "مثال:\n123456789\n987654321\n555444333"
)


def parse_user_ids(raw):
    """يقرأ الملف: كل سطر آيدي. يرجع (قائمة الآيديات, عدد الأسطر غير الصالحة)."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('utf-8', errors='ignore')
    ids, invalid = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.fullmatch(r'\d{1,15}', line) and int(line) > 0:
            ids.append(int(line))
        else:
            invalid += 1
    return ids, invalid


def add_users_by_ids(ids):
    """يضيف الآيديات الجديدة للسجل. يرجع (جدد, موجودون مسبقاً)."""
    added = existing = 0
    with users_lock:
        for uid in dict.fromkeys(ids):
            if str(uid) in users_db:
                existing += 1
            else:
                # تواريخ فارغة: لا تُحسب ضمن «جدد اليوم» ولا «النشطين» في الإحصائيات
                users_db[str(uid)] = {'id': uid, 'first_name': '', 'username': '',
                                      'joined_at': '', 'last_seen': '', 'blocked': False, 'imported': True}
                added += 1
        if added:
            _save_users_locked()
    return added, existing


def import_users_from_file(chat_id, document):
    if (document.file_size or 0) > 20 * 1024 * 1024:
        bot.send_message(chat_id, "⚠️ الملف كبير جداً (الحد 20MB)", reply_markup=admin_cancel_keyboard())
        return
    try:
        info = bot.get_file(document.file_id)
        raw = bot.download_file(info.file_path)
    except Exception as e:
        logging.error(f"فشل تحميل ملف المستخدمين: {e}")
        bot.send_message(chat_id, "❌ تعذر تحميل الملف، حاول مرة أخرى", reply_markup=admin_cancel_keyboard())
        return

    ids, invalid = parse_user_ids(raw)
    if not ids:
        bot.send_message(
            chat_id,
            "⚠️ لم أجد أي آيدي صالح في الملف\n\nتأكد أن كل سطر فيه آيدي واحد فقط، ثم أرسل الملف مرة أخرى.",
            reply_markup=admin_cancel_keyboard()
        )
        return

    added, existing = add_users_by_ids(ids)
    dup = len(ids) - len(set(ids))
    user_data.pop(chat_id, None)
    with users_lock:
        total = len(users_db)
    msg = (
        "✅ تمت إضافة المستخدمين\n\n"
        f"➕ جدد: {added}\n"
        f"♻️ موجودون مسبقاً: {existing}\n"
    )
    if dup:
        msg += f"🔁 مكررون في الملف: {dup}\n"
    if invalid:
        msg += f"⚠️ أسطر غير صالحة: {invalid}\n"
    msg += f"👥 إجمالي المستخدمين الآن: {total}"
    bot.send_message(chat_id, msg, reply_markup=admin_panel())


def get_all_users():
    """كل من بدأ البوت أو ظهر في أي سجل قديم، مع إزالة التكرار."""
    ids = set()
    with users_lock:
        keys = list(users_db.keys())
    for key in keys:
        try:
            uid = int(key)
            if uid > 0:
                ids.add(uid)
        except (TypeError, ValueError):
            continue

    # سجلات التفعيل القديمة قد تحتوي مستخدمين قبل إنشاء users.json.
    for num in load_registered_numbers():
        if isinstance(num, dict) and num.get('user_id'):
            try:
                ids.add(int(num['user_id']))
            except (TypeError, ValueError):
                pass

    # ضم المستخدمين الموجودين في ملفات الأرقام والجلسات المحفوظة.
    legacy_sources = []
    try:
        legacy_sources.extend(load_saved_numbers().keys())
    except Exception:
        pass
    for source in (verified_sessions, ooredoo_accounts, ooredoo_data):
        if isinstance(source, dict):
            legacy_sources.extend(source.keys())
    for key in legacy_sources:
        try:
            uid = int(key)
            if uid > 0:
                ids.add(uid)
        except (TypeError, ValueError):
            pass
    return sorted(ids)


def get_broadcast_targets():
    """كل المستخدمين المسجلين في أي سجل، باستثناء من حظروا البوت."""
    with users_lock:
        blocked = {
            str(k) for k, value in users_db.items()
            if isinstance(value, dict) and value.get('blocked')
        }
    return [uid for uid in get_all_users() if str(uid) not in blocked]


def user_stats():
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    total = new_today = active_24h = blocked = 0
    with users_lock:
        for u in users_db.values():
            total += 1
            if u.get('blocked'):
                blocked += 1
            if str(u.get('joined_at', '')).startswith(today):
                new_today += 1
            try:
                seen = datetime.strptime(u.get('last_seen', ''), USERS_TS_FMT)
                if (now - seen).total_seconds() < 86400:
                    active_24h += 1
            except ValueError:
                pass
    return {'total': total, 'new_today': new_today, 'active_24h': active_24h, 'blocked': blocked}


def export_users(chat_id):
    """يرسل للمشرف نسخة كاملة من المستخدمين (JSON كامل + TXT بالآيديات)."""
    with users_lock:
        _save_users_locked()
        users = list(users_db.values())
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    caption = f"💾 نسخة المستخدمين\n👥 العدد: {len(users)}\n🕐 {datetime.now().strftime('%H:%M:%S %d-%m-%Y')}"

    payload = json.dumps(
        {"exported_at": datetime.now().strftime(USERS_TS_FMT), "total": len(users), "users": users},
        ensure_ascii=False, indent=2
    ).encode('utf-8')
    f1 = io.BytesIO(payload); f1.name = f"users_backup_{stamp}.json"
    bot.send_document(chat_id, f1, caption=caption + "\n📄 الملف الكامل (الأسماء، اليوزرات، التواريخ)")

    ids_txt = "\n".join(str(u.get('id')) for u in users).encode('utf-8')
    f2 = io.BytesIO(ids_txt); f2.name = f"users_ids_{stamp}.txt"
    bot.send_document(chat_id, f2, caption="🆔 قائمة الآيديات فقط", reply_markup=admin_panel())

# ==========================================
#          دوال التحقق من الاشتراك
# ==========================================

# ==========================================
#          التصويتات (شرط اشتراك إضافي)
# ==========================================

votes_lock = threading.Lock()
votes_data = []     # [{id, title, link, group_id, group_title, word, voters:[user_ids]}]


def load_votes():
    global votes_data
    data = []
    if os.path.exists(VOTES_FILE):
        try:
            with open(VOTES_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, list):
                data = [v for v in loaded if isinstance(v, dict) and v.get('id')]
        except Exception as e:
            logging.error(f"تعذر قراءة {VOTES_FILE}: {e}")
    with votes_lock:
        votes_data = data


def _save_votes_locked():
    tmp = VOTES_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(votes_data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, VOTES_FILE)


def get_votes():
    with votes_lock:
        return list(votes_data)


def normalize_word(text):
    """توحيد الكلمة للمقارنة: بدون تشكيل/تطويل/فروق الهمزات والياء وحالة الأحرف."""
    t = str(text or "")
    t = re.sub(r'[\u064B-\u0652\u0670\u0640]', '', t)
    t = re.sub(r'[أإآ]', 'ا', t).replace('ى', 'ي')
    return re.sub(r'\s+', ' ', t).strip().lower()


def parse_vote_link(text):
    """يرجع (مرجع المجموعة، الرابط) أو (None, None). يقبل رابط رسالة أو رابط مجموعة عامة."""
    t = (text or "").strip()
    m = re.search(r'(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(?:\+|joinchat/)([A-Za-z0-9_-]+)', t)
    if m:
        return ("invite", m.group(1)), (t if t.startswith('http') else "https://" + t)
    m = re.search(r'(?:https?://)?(?:www\.)?(?:t|telegram)\.me/c/(\d+)', t)
    if m:
        return int("-100" + m.group(1)), (t if t.startswith('http') else "https://" + t)
    m = re.search(r'(?:https?://)?(?:www\.)?(?:t|telegram)\.me/([A-Za-z][A-Za-z0-9_]{3,})', t)
    if m and m.group(1).lower() not in ('joinchat', 'addlist', 'c', 'share'):
        return "@" + m.group(1), (t if t.startswith('http') else "https://" + t)
    m = re.fullmatch(r'@([A-Za-z][A-Za-z0-9_]{3,})', t)
    if m:
        return "@" + m.group(1), f"https://t.me/{m.group(1)}"
    return None, None


def parse_post_link(text):
    """رابط منشور قناة التصويت (يجب أن يحتوي رقم المنشور). يرجع الرابط أو None."""
    t = (text or "").strip()
    m = re.search(r'(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(?:c/\d+|[A-Za-z][A-Za-z0-9_]{3,})/\d+', t)
    if not m:
        return None
    link = m.group(0)
    return link if link.startswith('http') else "https://" + link


def validate_vote_group(ref):
    """يتحقق أن المرجع مجموعة وأن البوت عضو فيها. يرجع (chat, تحذير, خطأ)."""
    try:
        chat = bot.get_chat(ref)
    except Exception as e:
        return None, None, f"❌ تعذر الوصول إلى المجموعة\n\nتأكد أن البوت عضو فيها (يفضّل مشرف) ثم أعد إرسال الرابط.\n{str(e)[:120]}"
    if getattr(chat, 'type', None) == 'channel':
        return chat, None, None     # منشور قناة: الكلمة تُرسل للبوت في الخاص، لا حاجة لعضوية البوت
    if getattr(chat, 'type', None) not in ('group', 'supergroup'):
        return None, None, "❌ الرابط ليس لمجموعة أو قناة\n\nأرسل رابط منشور قناة أو رابط مجموعة."
    warn = None
    try:
        me = bot.get_me()
        member = bot.get_chat_member(chat.id, me.id)
        if member.status in ('left', 'kicked'):
            return None, None, "❌ البوت ليس عضواً في هذه المجموعة\n\nأضفه إليها ثم أعد إرسال الرابط."
        if member.status != 'administrator' and not getattr(me, 'can_read_all_group_messages', False):
            warn = "⚠️ البوت ليس مشرفاً في المجموعة، وقد لا يرى رسائل الأعضاء. ارفعه مشرفاً أو عطّل Privacy Mode من BotFather."
    except Exception as e:
        logging.warning(f"تعذر فحص عضوية البوت في المجموعة: {e}")
    return chat, warn, None


def begin_vote_word_step(admin_id, link, chat, warn):
    """بعد تحديد المجموعة/القناة: ينتقل لخطوة طلب الكلمة."""
    kind = 'channel' if getattr(chat, 'type', None) == 'channel' else 'group'
    title = getattr(chat, 'title', '') or ''
    post_link = (user_data.get(admin_id) or {}).get('post_link')
    if post_link and kind == 'channel':
        bot.send_message(admin_id, "❌ هذه قناة وليست مجموعة\n\nمجموعة التحقق يجب أن تكون مجموعة يكتب فيها المستخدمون. أرسل رابط المجموعة:",
                         reply_markup=admin_cancel_keyboard())
        return
    user_data[admin_id] = {'action': 'waiting_vote_word', 'link': link, 'group_id': chat.id,
                           'group_title': title, 'warn': warn, 'kind': kind, 'post_link': post_link}
    if post_link:
        ask = f"✅ تم ربط مجموعة التحقق: {title}\n\n🔤 أرسل الآن الكلمة التي سيكتبها المستخدم في المجموعة بعد التصويت على المنشور:"
    elif kind == 'channel':
        ask = f"✅ تم ربط القناة: {title}\n\n🔤 أرسل الآن الكلمة التي يرسلها المستخدم للبوت (في الخاص) بعد التصويت على المنشور:"
    else:
        ask = f"✅ تم ربط المجموعة: {title}\n\n🔤 أرسل الآن الكلمة التي يجب على المستخدم كتابتها في المجموعة بعد التصويت:"
    bot.send_message(admin_id, ask, reply_markup=admin_cancel_keyboard())


def is_vote_chat(chat_id):
    with votes_lock:
        return any(v.get('group_id') == chat_id for v in votes_data)


def capture_vote_group(message):
    """رابط دعوة: الأدمن يكتب أي رسالة داخل المجموعة فيتعرّف عليها البوت بصمت (بلا أي رد في المجموعة)."""
    user = getattr(message, 'from_user', None)
    if not user or user.id not in ADMIN_IDS:
        return False
    st = user_data.get(user.id) or {}
    if st.get('action') != 'waiting_vote_capture':
        return False
    chat, warn, err = validate_vote_group(message.chat.id)
    if err:
        bot.send_message(user.id, err, reply_markup=admin_cancel_keyboard())
        return True
    begin_vote_word_step(user.id, st['link'], chat, warn)
    return True


def add_vote(link, group_id, group_title, word, kind='group', group_link=None, anchor=None):
    title = f"تصويت {group_title}".strip()[:40] if group_title else "تصويت"
    vote = {
        'id': uuid.uuid4().hex[:8],
        'title': title,
        'link': link,
        'kind': kind,
        'group_id': group_id,
        'group_title': group_title or "",
        'group_link': group_link or "",
        'word': word,
        'voters': [],
    }
    if anchor:
        vote.update(anchor)     # anchor_mode / anchor_id / post_chat / post_msg_id
    with votes_lock:
        votes_data.append(vote)
        _save_votes_locked()
    return vote


def delete_vote(vote_id):
    with votes_lock:
        for i, v in enumerate(votes_data):
            if v.get('id') == vote_id:
                removed = votes_data.pop(i)
                _save_votes_locked()
                return removed
    return None


def parse_group_message_link(text):
    """رابط رسالة داخل مجموعة التحقق. يرجع (نوع، قيمة، رقم الرسالة) أو None.
    الأنواع: 'c' (آيدي رقمي) | 'user' (يوزر) | 'comment' (رابط تعليق ?comment=)."""
    t = (text or "").strip()
    m = re.search(r'(?:t|telegram)\.me/(?:c/\d+|[A-Za-z][A-Za-z0-9_]{3,})/\d+[^\s]*[?&]comment=(\d+)', t)
    if m:
        return ('comment', None, int(m.group(1)))
    m = re.search(r'(?:t|telegram)\.me/c/(\d+)/(?:\d+/)*(\d+)', t)
    if m:
        return ('c', int("-100" + m.group(1)), int(m.group(2)))
    m = re.search(r'(?:t|telegram)\.me/([A-Za-z][A-Za-z0-9_]{3,})/(?:\d+/)*(\d+)', t)
    if m:
        return ('user', m.group(1).lower(), int(m.group(2)))
    return None


def parse_post_origin(post_link):
    """يستخرج (القناة، رقم المنشور) من رابط منشور القناة. القناة: آيدي رقمي أو يوزر صغير."""
    m = re.search(r'(?:t|telegram)\.me/c/(\d+)/(\d+)', post_link or "")
    if m:
        return int("-100" + m.group(1)), int(m.group(2))
    m = re.search(r'(?:t|telegram)\.me/([A-Za-z][A-Za-z0-9_]{3,})/(\d+)', post_link or "")
    if m:
        return m.group(1).lower(), int(m.group(2))
    return None, None


def build_anchor_from_link(group_id, raw):
    """يتحقق أن رابط الرسالة تابع لمجموعة التحقق. يرجع (anchor dict, خطأ)."""
    parsed = parse_group_message_link(raw)
    if not parsed:
        return None, "⚠️ رابط غير صالح\n\nأرسل رابط الرسالة داخل المجموعة، مثل:\nhttps://t.me/c/1234567890/45\nhttps://t.me/groupname/45"
    kind, val, msg_id = parsed
    if kind == 'c' and val != group_id:
        return None, "❌ هذه الرسالة ليست من مجموعة التحقق المحددة"
    if kind == 'user':
        try:
            if bot.get_chat('@' + val).id != group_id:
                return None, "❌ هذه الرسالة ليست من مجموعة التحقق المحددة"
        except Exception as e:
            return None, f"❌ تعذر التحقق من الرابط\n{str(e)[:120]}"
    return {'anchor_mode': 'message', 'anchor_id': msg_id}, None


def _post_copy_matches(msg, vote):
    """هل الرسالة msg هي النسخة المحوّلة تلقائياً من منشور القناة المحدد داخل المجموعة؟"""
    if msg is None:
        return False
    chat = getattr(msg, 'forward_from_chat', None)
    mid = getattr(msg, 'forward_from_message_id', None)
    origin = getattr(msg, 'forward_origin', None)
    if origin is not None:
        chat = chat or getattr(origin, 'chat', None)
        mid = mid or getattr(origin, 'message_id', None)
    if chat is None or mid is None:
        return False
    if int(mid) != vote.get('post_msg_id'):
        return False
    pc = vote.get('post_chat')
    if isinstance(pc, int):
        return getattr(chat, 'id', None) == pc
    return (getattr(chat, 'username', '') or '').lower() == str(pc or '').lower()


def vote_requires_reply(vote):
    return vote.get('anchor_mode') in ('message', 'post')


def _vote_reply_ok(message, vote):
    """للتصويتات المشروطة بالرد: الرسالة يجب أن تكون ردّاً على الرسالة/المنشور المحدد.
    (يغيّر vote['anchor_id'] عند التعرّف على نسخة المنشور؛ الحفظ يتم من المستدعي)."""
    mode = vote.get('anchor_mode')
    if mode not in ('message', 'post'):
        return True, False
    reply = getattr(message, 'reply_to_message', None)
    thread_id = getattr(message, 'message_thread_id', None)
    anchor_id = vote.get('anchor_id')
    if mode == 'message':
        if reply is not None and reply.message_id == anchor_id:
            return True, False
        if thread_id and thread_id == anchor_id:
            return True, False
        return False, False
    # mode == 'post': الرد على النسخة المحوّلة من المنشور (أو أي رد داخل نقاشه)
    if reply is not None and _post_copy_matches(reply, vote):
        learned = (vote.get('anchor_id') != reply.message_id)
        vote['anchor_id'] = reply.message_id
        return True, learned
    if anchor_id and ((reply is not None and reply.message_id == anchor_id) or (thread_id and thread_id == anchor_id)):
        return True, False
    return False, False


def process_vote_message(message):
    """يُستدعى لكل رسالة في المجموعات: إذا طابقت كلمة تصويت (وكانت ردّاً على الرسالة المحددة إن اشتُرط) يُسجَّل المستخدم كمصوّت."""
    user = getattr(message, 'from_user', None)
    text = getattr(message, 'text', None)
    if not user or getattr(user, 'is_bot', False):
        return
    changed = False
    with votes_lock:
        # تعلّم رقم نسخة المنشور في المجموعة (عند وصول التحويل التلقائي للبوت)
        for v in votes_data:
            if v.get('group_id') == message.chat.id and v.get('anchor_mode') == 'post' \
                    and v.get('anchor_id') != message.message_id and _post_copy_matches(message, v):
                v['anchor_id'] = message.message_id
                changed = True
        norm = normalize_word(text) if text else ""
        if norm:
            for v in votes_data:
                if v.get('group_id') == message.chat.id and normalize_word(v.get('word')) == norm:
                    ok, learned = _vote_reply_ok(message, v)
                    if learned:
                        changed = True
                    if not ok:
                        continue
                    voters = v.setdefault('voters', [])
                    if user.id not in voters:
                        voters.append(user.id)
                        changed = True
        if changed:
            _save_votes_locked()


def record_channel_vote(user_id, text):
    """كلمة التصويت لمنشور قناة تُرسل للبوت في الخاص. True إذا سُجّل تصويت جديد."""
    norm = normalize_word(text)
    if not norm:
        return False
    changed = False
    with votes_lock:
        for v in votes_data:
            if v.get('kind') == 'channel' and normalize_word(v.get('word')) == norm:
                voters = v.setdefault('voters', [])
                if user_id not in voters:
                    voters.append(user_id)
                    changed = True
        if changed:
            _save_votes_locked()
    return changed


VOTE_KEYS = ('id', 'title', 'link', 'kind', 'group_id', 'group_title', 'group_link', 'word', 'voters',
             'anchor_mode', 'anchor_id', 'post_chat', 'post_msg_id')


def export_votes(chat_id):
    """يرسل للمشرف نسخة كاملة من التصويتات (الإعدادات + قوائم من صوّتوا) بصيغة JSON."""
    votes = get_votes()
    total_voters = sum(len(v.get('voters') or []) for v in votes)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    payload = json.dumps(
        {"exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "total": len(votes), "votes": votes},
        ensure_ascii=False, indent=2
    ).encode('utf-8')
    f = io.BytesIO(payload); f.name = f"votes_backup_{stamp}.json"
    bot.send_document(
        chat_id, f,
        caption=(f"💾 نسخة التصويتات\n🗳 عدد التصويتات: {len(votes)}\n✅ إجمالي المصوّتين: {total_voters}\n"
                 f"🕐 {datetime.now().strftime('%H:%M:%S %d-%m-%Y')}\n\n"
                 "لاسترجاعها: التصويتات ← 📥 إضافة ملف تصويتات"),
        reply_markup=votes_menu()
    )


def _clean_vote(raw):
    """ينظّف عنصر تصويت من ملف مستورد. يرجع dict صالحاً أو None."""
    if not isinstance(raw, dict):
        return None
    word = str(raw.get('word') or '').strip()
    try:
        group_id = int(raw.get('group_id'))
    except (TypeError, ValueError):
        return None
    if not normalize_word(word):
        return None
    v = {k: raw[k] for k in VOTE_KEYS if k in raw}
    v['word'] = word[:50]
    v['group_id'] = group_id
    v['kind'] = 'channel' if raw.get('kind') == 'channel' else 'group'
    v['title'] = str(raw.get('title') or 'تصويت')[:40]
    v['link'] = str(raw.get('link') or '')
    v['group_title'] = str(raw.get('group_title') or '')
    v['group_link'] = str(raw.get('group_link') or '')
    voters = []
    for x in (raw.get('voters') or []):
        try:
            voters.append(int(x))
        except (TypeError, ValueError):
            pass
    v['voters'] = list(dict.fromkeys(voters))
    if v.get('anchor_mode') not in ('message', 'post'):
        for k in ('anchor_mode', 'anchor_id', 'post_chat', 'post_msg_id'):
            v.pop(k, None)
    return v


def import_votes_from_file(chat_id, document):
    """يضيف تصويتات من ملف نسخة (JSON). الدمج إضافي: لا يحذف ولا يستبدل شيئاً موجوداً."""
    if (document.file_size or 0) > 20 * 1024 * 1024:
        bot.send_message(chat_id, "⚠️ الملف كبير جداً (الحد 20MB)", reply_markup=admin_cancel_keyboard())
        return
    try:
        info = bot.get_file(document.file_id)
        raw = bot.download_file(info.file_path)
    except Exception as e:
        logging.error(f"فشل تحميل ملف التصويتات: {e}")
        bot.send_message(chat_id, "❌ تعذر تحميل الملف، حاول مرة أخرى", reply_markup=admin_cancel_keyboard())
        return
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except Exception:
        bot.send_message(chat_id, "⚠️ الملف ليس JSON صالحاً\n\nأرسل ملف النسخة (votes_backup_...json) الذي حمّلته من البوت.",
                         reply_markup=admin_cancel_keyboard())
        return
    items = data.get('votes') if isinstance(data, dict) else data
    if not isinstance(items, list):
        bot.send_message(chat_id, "⚠️ لم أجد قائمة تصويتات في الملف", reply_markup=admin_cancel_keyboard())
        return

    new_votes = merged = voters_added = invalid = 0
    with votes_lock:
        for item in items:
            v = _clean_vote(item)
            if v is None:
                invalid += 1
                continue
            existing = None
            for cur in votes_data:
                if (v.get('id') and cur.get('id') == v['id']) or \
                        (cur.get('group_id') == v['group_id'] and cur.get('link') == v['link']
                         and normalize_word(cur.get('word')) == normalize_word(v['word'])):
                    existing = cur
                    break
            if existing is not None:
                cur_voters = existing.setdefault('voters', [])
                known = set(cur_voters)
                fresh = [u for u in v['voters'] if u not in known]
                cur_voters.extend(fresh)
                if fresh:
                    voters_added += len(fresh)
                    merged += 1
                continue
            ids_used = {x.get('id') for x in votes_data}
            if not v.get('id') or v['id'] in ids_used:
                v['id'] = uuid.uuid4().hex[:8]
            votes_data.append(v)
            new_votes += 1
            voters_added += len(v['voters'])
        if new_votes or merged:
            _save_votes_locked()
        total = len(votes_data)
    user_data.pop(chat_id, None)
    msg = ("✅ تمت إضافة ملف التصويتات\n\n"
           f"➕ تصويتات جديدة: {new_votes}\n"
           f"🔀 تصويتات موجودة أُضيف لها مصوّتون: {merged}\n"
           f"👤 مصوّتون جدد: {voters_added}\n")
    if invalid:
        msg += f"⚠️ عناصر غير صالحة: {invalid}\n"
    msg += f"🗳 إجمالي التصويتات الآن: {total}"
    bot.send_message(chat_id, msg, reply_markup=votes_menu())


def finish_vote_creation(admin_id, st_vote, anchor):
    """ينشئ التصويت ويرسل ملخصاً للأدمن."""
    if st_vote.get('post_link'):
        vote = add_vote(st_vote['post_link'], st_vote['group_id'], st_vote['group_title'], st_vote['word'], 'group',
                        group_link=st_vote['link'], anchor=anchor)
        done = (f"✅ تمت إضافة زر التصويت\n\n🗳 {vote['title']}\n🔤 الكلمة: {vote['word']}\n"
                f"🔗 المنشور: {vote['link']}\n💬 مجموعة التحقق: {vote['group_link']}")
    else:
        vote = add_vote(st_vote['link'], st_vote['group_id'], st_vote['group_title'], st_vote['word'], st_vote.get('kind', 'group'), anchor=anchor)
        done = f"✅ تمت إضافة زر التصويت\n\n🗳 {vote['title']}\n🔤 الكلمة: {vote['word']}\n🔗 الرابط: {vote['link']}"
    if anchor and anchor.get('anchor_mode') == 'post':
        done += "\n↩️ شرط الرد: على نسخة منشور القناة داخل المجموعة"
    elif anchor:
        done += f"\n↩️ شرط الرد: على الرسالة #{anchor.get('anchor_id')}"
    else:
        done += "\n↩️ شرط الرد: بدون (أي رسالة بالكلمة تُحسب)"
    done += "\n\nسيظهر الآن مع قنوات الاشتراك الإجباري."
    if st_vote.get('warn'):
        done += "\n\n" + st_vote['warn']
    bot.send_message(admin_id, done, reply_markup=votes_menu(), disable_web_page_preview=True)


load_votes()


def sub_required_text(not_subscribed):
    """نص رسالة الاشتراك، مع شرح التصويت إن كان مطلوباً."""
    votes = [x['data'] for x in not_subscribed if x.get('type') == 'vote']
    if not votes:
        return SUB_REQUIRED_MSG
    lines = [SUB_REQUIRED_MSG, "", "🗳 شرط التصويت:"]
    for v in votes:
        if v.get('kind') == 'channel':
            lines.append(f"• صوّت على المنشور عبر الزر، ثم أرسل كلمة «{v.get('word')}» هنا في البوت")
        elif v.get('group_link'):
            lines.append(f"• صوّت على المنشور عبر الزر، ثم اكتب كلمة «{v.get('word')}» في التعليقات")
        else:
            lines.append(f"• صوّت عبر الزر، ثم اكتب كلمة «{v.get('word')}» في المجموعة")
    return "\n".join(lines)


def check_subscription(user_id):
    """
    يتحقق من الاشتراك في قنوات channels.json (ملف الهدية اليومية).
    قنوات روابط الدعوة (joinchat) لا يمكن التحقق منها عبر API، لذلك تُعرض فقط ولا تمنع أحداً.
    """
    channels = load_channels()
    not_subscribed = []

    for channel in channels:
        try:
            if isinstance(channel, str):
                logging.warning(f"تم العثور على قناة من نوع str بدلاً من dict: {channel}")
                continue

            if channel.get('is_invite_link'):
                continue

            username = channel.get('username')
            ref = channel.get('chat_id') or (f"@{username}" if username else None)
            if not ref:
                logging.warning(f"قناة بدون اسم مستخدم أو آيدي: {channel}")
                continue
            try:
                chat_member = bot.get_chat_member(ref, user_id)
                if chat_member.status in ['left', 'kicked']:
                    not_subscribed.append({'type': 'channel', 'data': channel})
            except Exception as e:
                logging.error(f"خطأ في التحقق من القناة {ref}: {e}")
                not_subscribed.append({'type': 'channel', 'data': channel})
        except Exception as e:
            logging.error(f"خطأ في التحقق من القناة: {e}")
            not_subscribed.append({'type': 'channel', 'data': channel})

    # شرط التصويتات: يظهر مع قنوات الاشتراك الإجباري
    for vote in get_votes():
        if user_id not in (vote.get('voters') or []):
            not_subscribed.append({'type': 'vote', 'data': vote})

    return len(not_subscribed) == 0, not_subscribed

# ==========================================
#          دوال أوريدو (من ملف أوريدو)
# ==========================================

def load_ooredoo_data():
    global ooredoo_data, activations_data, ooredoo_accounts
    with file_lock:
        if os.path.exists(OOREDOO_USERS_FILE):
            try:
                with open(OOREDOO_USERS_FILE, 'r', encoding='utf-8') as f:
                    d = json.load(f); ooredoo_data = {int(k): v for k, v in d.items()}
            except: ooredoo_data = {}

        accounts = {}
        if os.path.exists(OOREDOO_ACCOUNTS_FILE):
            try:
                with open(OOREDOO_ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    accounts = loaded
            except Exception:
                accounts = {}
        for cid, user in ooredoo_data.items():   # ترحيل الجلسات القديمة (حساب واحد لكل مستخدم)
            if user.get("msisdn"):
                accounts.setdefault(str(cid), {}).setdefault(user["msisdn"], user)
        ooredoo_accounts = accounts
        
        if os.path.exists(ACTIVATIONS_FILE):
            try:
                with open(ACTIVATIONS_FILE, 'r', encoding='utf-8') as f:
                    activations_data = json.load(f)
            except: activations_data = {}

def save_ooredoo_data():
    with file_lock:
        with open(OOREDOO_USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump({str(k): v for k, v in ooredoo_data.items()}, f, ensure_ascii=False, indent=2)

def save_activations():
    with file_lock:
        with open(ACTIVATIONS_FILE, 'w', encoding='utf-8') as f:
            json.dump(activations_data, f, ensure_ascii=False, indent=2)

def check_and_record_activation(msisdn):
    current_time = time.time()
    if msisdn not in activations_data:
        activations_data[msisdn] = []
    
    activations_data[msisdn] = [t for t in activations_data[msisdn] if current_time - t < 86400]
    
    if len(activations_data[msisdn]) >= get_max_activations():
        return False, activations_data[msisdn]
    
    activations_data[msisdn].append(current_time)
    save_activations()
    return True, activations_data[msisdn]

def ooredoo_get_user(chat_id): return ooredoo_data.get(chat_id)
def save_ooredoo_accounts():
    with file_lock:
        with open(OOREDOO_ACCOUNTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(ooredoo_accounts, f, ensure_ascii=False, indent=2)


def ooredoo_save_user(chat_id, data):
    ooredoo_data[chat_id] = data
    if data.get("msisdn"):
        ooredoo_accounts.setdefault(str(chat_id), {})[data["msisdn"]] = data
    save_ooredoo_data()
    save_ooredoo_accounts()


def ooredoo_use_account(chat_id, msisdn):
    """يفعّل الجلسة المحفوظة لهذا الرقم (إن وُجدت) بدل طلب التحقق من جديد. يرجع True إن وُجدت."""
    cur = ooredoo_data.get(chat_id)
    if cur and cur.get("msisdn") == msisdn:
        return True
    acc = ooredoo_accounts.get(str(chat_id), {}).get(msisdn)
    if acc:
        ooredoo_data[chat_id] = acc
        save_ooredoo_data()
        return True
    return False
def ooredoo_delete_user(chat_id):
    cur = ooredoo_data.pop(chat_id, None)
    if cur and cur.get("msisdn"):
        ooredoo_accounts.get(str(chat_id), {}).pop(cur["msisdn"], None)
    save_ooredoo_data()
    save_ooredoo_accounts()

class OoredooStore:
    def __init__(self):
        self._data = {}; self._expiry = {}; self._lock = threading.Lock()
    def hset(self, key, mapping=None, **kwargs):
        with self._lock:
            if key not in self._data: self._data[key] = {}
            if mapping: self._data[key].update({str(k): str(v) for k, v in mapping.items()})
            if kwargs: self._data[key].update({str(k): str(v) for k, v in kwargs.items()})
    def hgetall(self, key):
        with self._lock: return dict(self._data.get(key, {}))
    def expire(self, key, ttl):
        with self._lock: self._expiry[key] = time.time() + ttl
    def delete(self, key):
        with self._lock: self._data.pop(key, None); self._expiry.pop(key, None)
    def get(self, key):
        with self._lock: 
            if key in self._expiry and time.time() > self._expiry[key]:
                self._data.pop(key, None)
                self._expiry.pop(key, None)
            return self._data.get(key)
    def set(self, key, value, ex=None):
        with self._lock: 
            self._data[key] = value
            if ex: self._expiry[key] = time.time() + ex

ooredoo_store = OoredooStore()

# تم تصحيح الخطأ هنا (msisdn بدلاً من msidsn)
def mask_msisdn(msisdn):
    if not msisdn or len(msisdn) < 4:
        return "********"
    return msisdn[:2] + "*" * (len(msisdn) - 4) + msisdn[-2:]

def parse_proxy(raw):
    try:
        if not raw or not isinstance(raw, str):
            return None
        raw = raw.strip()
        for pre in ("https://", "http://"):
            if raw.startswith(pre): raw = raw[len(pre):]
        p = raw.split(":", 3)
        if len(p) >= 4:
            return {"host": f"{p[0]}:{p[1]}", "userpass": f"{p[2]}:{p[3]}"}
        elif len(p) == 2:
            return {"host": f"{p[0]}:{p[1]}", "userpass": ""}
    except Exception as e:
        print(f"Proxy parse error: {e}")
    return None

def get_valid_proxies():
    """القائمة الثابتة أولاً، ثم بروكسيات لوحة الأدمن غير المنتهية كاحتياط اتصال."""
    valid = []
    for p in PROXIES:
        parsed = parse_proxy(p)
        if parsed:
            valid.append(parsed)

    # لا تُستخدم بروكسيات لوحة الأدمن إلا عند تعذر إنشاء الاتصال عبر ما سبقها.
    # استجابة HTTP (بما فيها رفض التفعيل) لا تُعد فشل اتصال ولا تشغّل هذا الاحتياط.
    try:
        for item in load_admin_proxies():
            if not isinstance(item, dict):
                continue
            proxy_url = item.get("url")
            if not proxy_url:
                continue
            expires_at = item.get("expires_at")
            if expires_at:
                try:
                    expiry = datetime.fromisoformat(expires_at)
                    now = datetime.now(expiry.tzinfo) if expiry.tzinfo else datetime.now()
                    if expiry <= now:
                        continue
                except (TypeError, ValueError):
                    # تاريخ غير صالح: لا نستخدم هذا البروكسي احتياطياً.
                    continue
            valid.append({"url": proxy_url})
    except Exception as e:
        logging.warning(f"تعذر تحميل بروكسيات لوحة الأدمن للاحتياط: {e}")

    return valid

# ──────────────────────────────────────────
#   محرّك أوريدو (منقول من ملف vvv: جلسة كروم + OTP مضاد للحظر + الهدية المجانية)
# ──────────────────────────────────────────

def ooredoo_now_ms():
    return str(int(time.time() * 1000))

def ooredoo_new_instance_id():
    u = uuid.uuid4().hex
    return f"{u[:8]}-{u[8:12]}-11{u[12:16]}-{u[16:20]}-{u[20:32]}{ooredoo_now_ms()}"

def ooredoo_new_plat_sig(iid):
    p = json.dumps({"platform": "android", "is-physical-device": True, "device-id": iid}, separators=(',', ':'))
    return base64.b64encode(p.encode()).decode()

def ooredoo_new_corr_id():
    return uuid.uuid4().hex + ooredoo_now_ms()

def ooredoo_new_fingerprint(msisdn="", instance_id=""):
    """بصمة الجهاز وفق آلية HMAC-SHA256 الموجودة في ملف مرجع أوريدو."""
    ts = ooredoo_now_ms()
    iid = instance_id or ooredoo_new_instance_id()
    payload = (ts + iid + (msisdn or "")).encode()
    return hmac.new(ts.encode(), payload, hashlib.sha256).hexdigest()

def ooredoo_decode_jwt(token):
    if not token: return {}
    try:
        p = token.split(".")[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p))
    except:
        return {}

def ooredoo_extract_did(token):
    return ooredoo_decode_jwt(token).get("device-id")

def ooredoo_get_or_create_device(chat_id):
    """جهاز جديد في كل مرة لتجنب الحظر (كما في vvv)."""
    iid = ooredoo_new_instance_id()
    return {"instance_id": iid, "plat_sig": ooredoo_new_plat_sig(iid)}


def ooredoo_http(method, url, headers, body="", timeout=6, retry_network=True):
    """يرسل طلبات أوريدو عبر البروكسيات المضبوطة عند توفرها.

    يجرب بروكسياً آخر فقط إذا فشل إنشاء الاتصال على مستوى الشبكة.
    بمجرد استلام أي رد HTTP من الخادم، يعيده كما هو ولا يعيد تنفيذ الطلب؛
    وهذا يمنع تكرار عمليات الشراء/التفعيل أو تجاوز رفض صادر من الخادم.
    """
    method = str(method or "").upper()
    if method not in ("GET", "POST"):
        logging.warning("Ooredoo HTTP: unsupported method %s", method)
        return None

    try:
        configured = get_valid_proxies()
    except Exception as exc:
        logging.warning("تعذر تحميل قائمة بروكسيات أوريدو: %s", type(exc).__name__)
        configured = []

    # نفس قائمة البروكسيات المعتمدة في بقية المشروع، ثم اتصال مباشر كخيار أخير.
    # العمليات التي قد تغيّر باقة/حساباً يمكنها تعطيل إعادة المحاولة لتجنب تكرار POST بعد انقطاع ملتبس.
    attempts = (list(configured) + [None]) if retry_network else [configured[0] if configured else None]
    last_error = None

    for index, proxy in enumerate(attempts, 1):
        try:
            proxy_map = djezzy_build_proxies(proxy)
            request_kwargs = {
                "headers": headers,
                "timeout": timeout,
                "verify": True,
                "proxies": proxy_map,
            }
            if method == "POST":
                request_kwargs["data"] = body

            r = _oo_session.request(method, url, **request_kwargs)
            txt = r.text
            if "Request Rejected" in txt or "support id" in txt.lower():
                return {"ip_blocked": True, "code": r.status_code}
            try:
                j = r.json()
            except Exception:
                j = None
            return {
                "code": r.status_code,
                "body": txt,
                "headers": {k.lower(): v for k, v in r.headers.items()},
                "json": j,
            }
        except Exception as exc:
            last_error = exc
            # لا نطبع رابط البروكسي أو بيانات دخوله في السجلات.
            logging.warning(
                "Ooredoo network attempt %s/%s failed (%s)",
                index, len(attempts), type(exc).__name__
            )
            continue

    if last_error:
        logging.error("تعذر الاتصال بخدمة أوريدو عبر البروكسيات والاتصال الاحتياطي: %s",
                      type(last_error).__name__)
    return None

def ooredoo_base_headers(msisdn, fp, corr, ts, iid, psig):
    return {
        "User-Agent": "Dart/3.11 (dart:io)", "Accept-Encoding": "gzip",
        "x-msisdn": msisdn, "x-device-fingerprint": fp,
        "x-platform-origin": OOREDOO_PLATFORM_ORIGIN, "x-correlation-id": corr,
        "platform": OOREDOO_PLATFORM, "x-version": OOREDOO_X_VERSION,
        "x-signature": OOREDOO_X_SIG, "x-platform-info": psig,
        "x-platform-data-signature": psig,
        "x-timestamp": ts, "x-instance-id": iid
    }

def ooredoo_authed_headers_android(msisdn, token, tokh=None):
    """ترويسات موحدة مطابقة لمرجع تطبيق Ooredoo Android الأصلي."""
    tokh = tokh or {}
    ts = ooredoo_now_ms()
    iid = tokh.get("tok_instance_id") or ooredoo_new_instance_id()
    psig = tokh.get("tok_plat_sig") or ooredoo_new_plat_sig(iid)
    headers = ooredoo_base_headers(
        str(msisdn),
        ooredoo_new_fingerprint(str(msisdn), iid),
        ooredoo_new_corr_id(),
        ts,
        iid,
        psig,
    )
    headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
    })
    return headers


def ooredoo_send_otp(msisdn, device):
    last_error = "unknown"
    # نستعمل 2 محاولات فقط لتجنب الحظر السريع
    for attempt in range(2):
        try:
            # instance جديد لكل محاولة
            iid = ooredoo_new_instance_id()
            psig = ooredoo_new_plat_sig(iid)
            ts = ooredoo_now_ms()

            h3 = ooredoo_base_headers(msisdn, ooredoo_new_fingerprint("", iid), ooredoo_new_corr_id(), ts, iid, psig)
            h3["content-type"] = "application/json; charset=utf-8"
            h3["x-path"] = "/api/auth/realms/myooredoo/protocol/openid-connect/token"
            h3["x-method"] = "POST"

            r3 = ooredoo_http("POST", f"{OOREDOO_BFF}/checkpoint/token", h3, "{}", timeout=8)

            if not r3 or r3.get("ip_blocked"):
                last_error = "ip_blocked"
                time.sleep(3)
                continue

            nonce = r3["headers"].get("x-nonce-id")
            chronos = r3["headers"].get("x-chronos-id")
            if not nonce or not chronos:
                last_error = "checkpoint_failed"
                time.sleep(2)
                continue

            h4 = {
                "User-Agent": "Dart/3.11 (dart:io)", "Accept-Encoding": "gzip",
                "x-msisdn": msisdn, "x-device-fingerprint": ooredoo_new_fingerprint("", iid),
                "x-nonce-id": nonce, "x-platform-origin": OOREDOO_PLATFORM_ORIGIN,
                "platform": OOREDOO_PLATFORM, "x-version": OOREDOO_X_VERSION,
                "x-signature": OOREDOO_X_SIG, "x-chronos-id": chronos,
                "x-timestamp": ts, "x-platform-info": psig, "x-force-update": "true",
                "x-instance-id": iid, "Content-Type": "application/x-www-form-urlencoded"
            }
            b4 = urllib.parse.urlencode({"client_id": OOREDOO_CLIENT_ID, "grant_type": "password", "username": msisdn})
            r4 = ooredoo_http("POST", OOREDOO_AUTH, h4, b4, timeout=10)

            if not r4:
                last_error = "network"
                time.sleep(3)
                continue

            code4 = r4.get("code")
            if code4 in (401, 403, 200): return {"ok": True}
            if code4 == 429:
                last_error = "rate_limit"
                time.sleep(5)
                continue

            last_error = f"http_{code4}"
            time.sleep(2)

        except Exception as e:
            last_error = str(e)
            time.sleep(2)

    return {"error": last_error}

def ooredoo_verify_otp(msisdn, otp, device):
    iid = device["instance_id"]
    psig = device["plat_sig"]
    ts = ooredoo_now_ms()
    h6 = ooredoo_base_headers(msisdn, ooredoo_new_fingerprint(msisdn, iid), ooredoo_new_corr_id(), ts, iid, psig)
    h6["content-type"] = "application/json; charset=utf-8"
    h6["x-path"] = "/api/auth/realms/myooredoo/protocol/openid-connect/token"
    h6["x-method"] = "POST"
    r6 = ooredoo_http("POST", f"{OOREDOO_BFF}/checkpoint/token", h6, "{}", timeout=6)
    if not r6 or r6.get("ip_blocked"):
        return False
    n2 = r6["headers"].get("x-nonce-id")
    c2 = r6["headers"].get("x-chronos-id")
    if not n2 or not c2: return False
    fp7 = ooredoo_new_fingerprint(msisdn, iid)
    h7 = {
        "User-Agent": "Dart/3.11 (dart:io)", "Accept-Encoding": "gzip",
        "x-msisdn": msisdn, "x-device-fingerprint": fp7, "x-nonce-id": n2,
        "x-platform-origin": OOREDOO_PLATFORM_ORIGIN, "platform": OOREDOO_PLATFORM,
        "x-version": OOREDOO_X_VERSION, "x-signature": OOREDOO_X_SIG,
        "x-chronos-id": c2, "x-timestamp": ts, "x-platform-info": psig,
        "x-force-update": "true", "x-instance-id": iid,
        "Content-Type": "application/x-www-form-urlencoded"
    }
    b7 = urllib.parse.urlencode({"client_id": OOREDOO_CLIENT_ID, "grant_type": "password", "username": msisdn, "otp": otp})
    r7 = ooredoo_http("POST", OOREDOO_AUTH, h7, b7, timeout=8)
    c7 = r7.get("code") if r7 else None
    if c7 in (401, 403): return "wrong_otp"
    if c7 == 200 and r7.get("json") and "access_token" in r7["json"]:
        j = r7["json"]
        return {
            "access_token": j["access_token"], "refresh_token": j.get("refresh_token", ""),
            "tok_fingerprint": fp7, "tok_timestamp": ts,
            "tok_instance_id": ooredoo_extract_did(j["access_token"]) or iid,
            "tok_plat_sig": psig, "tok_correlation": ooredoo_new_corr_id()
        }
    return False

def ooredoo_refresh_token(user, device):
    """
    تجديد OAuth باستخدام refresh_token المحفوظ وبيانات Android الخاصة بتطبيق أوريدو.
    لا يتم تغيير صلاحية الخادم أو تمديدها محلياً؛ الخادم وحده يصدر access/refresh tokens جديدة.
    """
    rt = str((user or {}).get("refresh_token") or "").strip()
    if not rt:
        return "expired"

    iid = (user or {}).get("tok_instance_id") or device["instance_id"]
    psig = (user or {}).get("tok_plat_sig") or device["plat_sig"]
    ts = ooredoo_now_ms()
    msisdn = str((user or {}).get("msisdn") or "")
    fp = ooredoo_new_fingerprint(msisdn, iid)
    headers = ooredoo_base_headers(
        msisdn, fp, ooredoo_new_corr_id(), ts, iid, psig
    )
    headers.update({
        "User-Agent": "Dart/3.11 (dart:io)",
        "Accept": "*/*",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "x-version": "1.5.22",
        "x-signature": "ae29c54f481e15ee477c9b877c4081ee86d25b58a9c6be5dfe3fcc77a1f87df9",
        "Origin": "https://my.ooredoo.dz",
        "Referer": "https://my.ooredoo.dz/",
    })
    payload = {
        "grant_type": "refresh_token",
        "client_id": OOREDOO_CLIENT_ID,
        "refresh_token": rt,
    }

    try:
        response = _oo_session.post(
            OOREDOO_AUTH, data=payload, headers=headers,
            timeout=12, verify=True
        )
        try:
            body = response.json()
        except (ValueError, json.JSONDecodeError):
            body = {}

        if response.status_code == 200 and body.get("access_token"):
            access_token = body["access_token"]
            return {
                "access_token": access_token,
                # بعض الخوادم تقوم بتدوير refresh_token؛ احتفظ بالجديد إن أرسله الخادم.
                "refresh_token": body.get("refresh_token") or rt,
                "tok_fingerprint": fp,
                "tok_timestamp": ts,
                "tok_instance_id": ooredoo_extract_did(access_token) or iid,
                "tok_plat_sig": psig,
                "tok_correlation": ooredoo_new_corr_id(),
            }

        # لا تسجل أو تعرض رموز الجلسات أو نصوصاً قد تحتوي بيانات حساسة.
        logging.warning(
            "Ooredoo refresh rejected: HTTP %s; error=%s",
            response.status_code, body.get("error", "unspecified")
        )
        if response.status_code in (400, 401, 403):
            return "expired"
        return False
    except requests.RequestException as exc:
        logging.warning("Ooredoo refresh network error: %s", type(exc).__name__)
        return False
    except Exception as exc:
        logging.exception("Unexpected Ooredoo refresh error: %s", type(exc).__name__)
        return False


def ooredoo_access_token_near_expiry(user, leeway_seconds=90):
    """يفحص exp في JWT محلياً لتجديد الجلسة قبل انتهاء access_token."""
    token = str((user or {}).get("access_token") or "")
    claims = ooredoo_decode_jwt(token)
    exp = claims.get("exp")
    try:
        return bool(exp and float(exp) <= time.time() + leeway_seconds)
    except (TypeError, ValueError):
        return False


def ooredoo_call_refresh(chat_id, func, msisdn, user, *a):
    # جدد مسبقاً إذا كان access_token قريب الانتهاء، وإلا جرّب الطلب أولاً.
    should_refresh = ooredoo_access_token_near_expiry(user)
    if should_refresh:
        dev = {
            "instance_id": user.get("tok_instance_id") or ooredoo_new_instance_id(),
            "plat_sig": user.get("tok_plat_sig") or "",
        }
        if not dev["plat_sig"]:
            dev["plat_sig"] = ooredoo_new_plat_sig(dev["instance_id"])
        nt = ooredoo_refresh_token(user, dev)
        if nt == "expired":
            return {"error": "expired"}
        if not nt:
            return {"error": "refresh_failed"}
        user.update(nt)
        ooredoo_save_user(chat_id, user)

    res = func(msisdn, user, *a)
    if isinstance(res, dict) and (res.get("_need_refresh") or res.get("auth_error")):
        dev = {
            "instance_id": user.get("tok_instance_id") or ooredoo_new_instance_id(),
            "plat_sig": user.get("tok_plat_sig") or "",
        }
        if not dev["plat_sig"]:
            dev["plat_sig"] = ooredoo_new_plat_sig(dev["instance_id"])
        nt = ooredoo_refresh_token(user, dev)
        if nt == "expired":
            return {"error": "expired"}
        if not nt:
            return {"error": "refresh_failed"}
        user.update(nt)
        # حفظ access_token وrefresh_token الجديدين في ملف الحسابين.
        ooredoo_save_user(chat_id, user)
        res = func(msisdn, user, *a)
    return res

def ooredoo_get_active_packages_request(msisdn, user):
    """يجلب الرصيد والباقات النشطة من رد getActivePackages بعد توثيق ملكية الرقم."""
    token = str((user or {}).get("access_token") or "").strip()
    if not token:
        return {"error": "expired"}
    headers = ooredoo_authed_headers_android(
        msisdn, token,
        {"tok_instance_id": user.get("tok_instance_id"),
         "tok_plat_sig": user.get("tok_plat_sig")}
    )
    response = ooredoo_http(
        "GET", f"{OOREDOO_BFF}/bundle/getActivePackages?msisdn={urllib.parse.quote(str(msisdn))}",
        headers, timeout=15
    )
    if not response:
        return {"error": "network"}
    if response.get("ip_blocked"):
        return {"error": "blocked"}
    if response.get("code") == 401:
        return {"auth_error": True}
    body = response.get("json")
    if response.get("code") == 200 and isinstance(body, dict):
        return {"success": True, "data": body}
    return {"error": "http", "http_code": response.get("code")}


def ooredoo_get_active_packages(chat_id, msisdn, user):
    return ooredoo_call_refresh(chat_id, ooredoo_get_active_packages_request, msisdn, user)


def ooredoo_format_active_packages(data):
    """تنسيق الحقول التي أعادها الخادم فقط؛ لا يستنتج أرصدة غير موجودة."""
    lines = ["💳 <b>رصيد أوريدو ومعلومات الباقات</b>"]
    balance = data.get("accountBalance")
    lines.append(f"💰 الرصيد المالي: <b>{html.escape(str(balance))} دج</b>" if balance is not None else "💰 الرصيد المالي: غير متوفر حالياً")
    plan = data.get("planName")
    if plan:
        lines.append(f"📱 نوع العرض: {html.escape(str(plan))}")
    bundles = []
    for section in ("dynamicBundlesPackage", "byobBundlesPackage", "bonusBundlesPackage"):
        section_data = data.get(section) or {}
        entries = section_data.get("dynamicBundle") or []
        if isinstance(entries, list):
            bundles.extend(entries)
    if bundles:
        lines.append("\n📦 <b>الباقات النشطة:</b>")
        for item in bundles[:12]:
            expiry = item.get("expiryDate")
            offer_id = item.get("bundleOfferID") or item.get("bundleID")
            limited = ((item.get("limitedAccountListInformations") or {}).get("limitedAccountListInformations") or [])
            details = []
            for allocation in limited:
                name = allocation.get("limitedAccountName") or "رصيد"
                value = allocation.get("limitedAccountValue")
                unit = allocation.get("limitedAccountUnit") or ""
                if value is not None:
                    details.append(f"{name}: {value} {unit}".strip())
            title = f"• باقة {html.escape(str(offer_id))}" if offer_id else "• باقة نشطة"
            if details:
                title += " — " + html.escape("، ".join(details))
            if expiry:
                title += f"\n  تنتهي: {html.escape(str(expiry))}"
            lines.append(title)
    else:
        lines.append("\n📦 لا توجد باقات نشطة حالياً.")
    # إظهار رصيد Gamification منفصلاً لأنه ليس الرصيد المالي ولا يُجمع معه.
    game = data.get("gamificationAllocations") or []
    game_lines = []
    for item in game:
        account = item.get("account") or {}
        if account.get("balance") is not None:
            game_lines.append(f"{account['balance']} {account.get('unit') or ''}".strip())
    if game_lines:
        lines.append("🎁 رصيد المكافآت: " + html.escape("، ".join(game_lines)))
    return "\n".join(lines)


def ooredoo_send_balance_after_login(chat_id, msisdn, user):
    """يعيد ملخص الرصيد لإضافته إلى رسالة التحقق نفسها، دون إرسال رسالة منفصلة."""
    result = ooredoo_get_active_packages(chat_id, msisdn, user)
    if result.get("success"):
        return ooredoo_format_active_packages(result["data"])
    if result.get("error") == "expired":
        return "⚠️ تعذر تحديث معلومات الرصيد لانتهاء الجلسة. أعد تسجيل الدخول."
    return "⚠️ تم التحقق من ملكية الرقم، لكن تعذر تحديث الرصيد والباقات حالياً."


def ooredoo_status_contains(status, expected):
    """يتعامل مع رمز الحالة سواء وصل رقماً أو نصاً مثل '200 OK'."""
    return str(status or "").strip().find(str(expected)) >= 0


def ooredoo_classify_purchase_status(status, body=None):
    """تصنيف موحّد لنتائج شراء عروض أوريدو حسب الرمز الفعلي."""
    body = body if isinstance(body, dict) else {}
    body_code = str(body.get("code") or "").strip()
    body_error = str(body.get("error") or "").upper()
    if ooredoo_status_contains(status, "200") or ooredoo_status_contains(body_code, "200"):
        return "success"
    if str(status).strip() == "409" or body_error == "CONFLICT" or body_code == "409" or body.get("code") == "DYNAMIC_CREDIT_LIMIT_NOT_ENOUGH":
        return "insufficient_balance"
    if str(status).strip() == "400" or body_code == "400":
        return "not_eligible"
    return "failed"


def ooredoo_is_confirmed_purchase_success(http_code, body):
    """قبول صيغ نجاح واضحة من الخادم مع توحيد حالة الأحرف وعلامات الترقيم.

    لا يعتبر HTTP 2xx وحده نجاحاً، ولا يقبل نصاً يحتوي مؤشرات فشل.
    """
    if http_code not in (200, 201, 202):
        return False
    if not isinstance(body, dict):
        return False

    failure_words = ("fail", "failed", "failure", "error", "reject", "denied",
                     "رفض", "فشل", "خطأ", "غير ناجح")
    success_phrases = (
        "purchase success", "purchase successful", "purchase was successful",
        "successfully purchased", "purchased successfully", "bundle purchased",
        "activation successful", "activated successfully", "تم الشراء بنجاح",
        "تم تفعيل العرض بنجاح", "تم التفعيل بنجاح", "عملية الشراء ناجحة",
    )

    candidates = []
    for key in ("message", "description", "status", "result", "detail"):
        value = body.get(key)
        if isinstance(value, str):
            candidates.append(value)
    # بعض ردود API تضع رسالة الخادم داخل data أو result.
    for key in ("data", "result", "response"):
        value = body.get(key)
        if isinstance(value, dict):
            for subkey in ("message", "description", "status", "result"):
                subvalue = value.get(subkey)
                if isinstance(subvalue, str):
                    candidates.append(subvalue)

    for raw in candidates:
        normalized = " ".join(re.sub(r"[^\w\s]", " ", raw.lower()).split())
        if any(word in normalized for word in failure_words):
            continue
        if any(phrase in normalized for phrase in success_phrases):
            return True
    return body.get("success") is True and not any(
        any(word in " ".join(re.sub(r"[^\w\s]", " ", value.lower()).split()) for word in failure_words)
        for value in candidates
    )


def ooredoo_activation_failure_text(error, http_code=None):
    """رسائل واضحة للمستخدم دون عرض تفاصيل تقنية."""
    if error in ("insufficient_balance", "💰 رصيد غير كافي"):
        return "❌ <b>الرصيد غير كافٍ لتفعيل العرض.</b>\n\n💰 يرجى تعبئة رصيدك ثم المحاولة مجدداً."
    if error in ("not_eligible", "⚠️ العرض غير متاح لشريحتك"):
        return "❌ هذا الرقم غير مؤهل للاستفادة من العرض."
    if error == "expired":
        return "❌ انتهت صلاحية الجلسة. أعد التحقق من رقمك ثم حاول مجدداً."
    if error == "refresh_failed":
        return "❌ تعذر تحديث الجلسة. أعد تسجيل الدخول ثم حاول مجدداً."
    if error in ("network", "network_unknown", "blocked"):
        return "⚠️ تعذر إكمال العملية حالياً. لم يتم تأكيد النتيجة؛ تحقق من حالة العرض قبل إعادة المحاولة."
    if error in ("server_rejected", "purchase_failed"):
        return "❌ لم نتمكن من إكمال تفعيل العرض. حاول لاحقاً."
    return "❌ تعذر إكمال طلب العرض. حاول لاحقاً."


def ooredoo_purchase_daily30_request(msisdn, user):
    """شراء عرض Daily 30 عبر نقطة الشراء التي أكدها المستخدم من تطبيق أوريدو."""
    token = str((user or {}).get("access_token") or "").strip()
    if not token:
        return {"error": "expired"}

    tokh = {
        "tok_timestamp": user.get("tok_timestamp"),
        "tok_instance_id": user.get("tok_instance_id"),
        "tok_plat_sig": user.get("tok_plat_sig"),
    }
    ts = ooredoo_now_ms()
    iid = tokh["tok_instance_id"] or ooredoo_new_instance_id()
    psig = tokh["tok_plat_sig"] or ooredoo_new_plat_sig(iid)
    fp = ooredoo_new_fingerprint(msisdn, iid)
    headers = ooredoo_base_headers(msisdn, fp, ooredoo_new_corr_id(), ts, iid, psig)
    # نسخة التطبيق الظاهرة في الطلب الأصلي لهذا العرض.
    headers.update({
        "authorization": f"Bearer {token}",
        "content-type": "application/json; charset=utf-8",
        "accept": "*/*",
        "x-version": "1.5.22",
        "x-signature": "ae29c54f481e15ee477c9b877c4081ee86d25b58a9c6be5dfe3fcc77a1f87df9",
    })
    payload = {"bundleId": "daily_30", "offerCode": "682", "supperBundles": []}
    response = ooredoo_http(
        "POST", f"{OOREDOO_BFF}/bundle/yooz/purchase", headers,
        json.dumps(payload, separators=(",", ":")), timeout=15
    )
    if not response:
        return {"error": "network"}
    if response.get("ip_blocked"):
        return {"error": "network"}
    body = response.get("json")
    if response.get("code") == 401:
        return {"auth_error": True}
    classification = ooredoo_classify_purchase_status(response.get("code"), body)
    if classification == "success":
        return {"success": True, "response": body}
    if classification == "insufficient_balance":
        return {"error": "insufficient_balance"}
    if classification == "not_eligible":
        return {"error": "not_eligible"}
    return {"error": "purchase_failed"}



def ooredoo_purchase_daily30(chat_id, msisdn, user):
    return ooredoo_call_refresh(chat_id, ooredoo_purchase_daily30_request, msisdn, user)


def ooredoo_buy_cvm(msisdn, user, bundle_code):
    h = ooredoo_authed_headers_android(
        msisdn, user.get("access_token"),
        {"tok_instance_id": user.get("tok_instance_id"), "tok_plat_sig": user.get("tok_plat_sig")}
    )
    payload = {"bundleCode": bundle_code}
    r = ooredoo_http("POST", f"{OOREDOO_BFF}/cvm/dynamic-bundle-purchase", h, json.dumps(payload), timeout=10)
    if not r: return {"error": "net"}
    
    code = r.get("code")
    body = r.get("json") if isinstance(r.get("json"), dict) else {}
    body_lower = (r.get("body") or "").lower()
    if str(code).strip() == "401":
        return {"auth_error": True}
    if any(k in body_lower for k in ["already", "deja", "مسبق", "استفدت", "used", "24h"]):
        return {"error": "already_used"}
    classification = ooredoo_classify_purchase_status(code, body)
    if classification == "success":
        return {"success": True}
    if classification == "insufficient_balance":
        return {"error": "insufficient_balance"}
    if classification == "not_eligible":
        return {"error": "not_eligible"}
    return {"error": "purchase_failed"}


def ooredoo_gam_play(msisdn, user):
    """الهدية اليومية وفق تدفق ملف API المرجعي:
    فحص gamification/status أولاً، ثم جلب nonce وتنفيذ gamification/play.
    """
    token = user.get("access_token")
    tokh = {
        "tok_timestamp": user.get("tok_timestamp"),
        "tok_instance_id": user.get("tok_instance_id"),
        "tok_plat_sig": user.get("tok_plat_sig"),
    }

    # استخدام هوية الجهاز المحفوظة مع جلسة تسجيل الدخول.
    ts = ooredoo_now_ms()
    iid = tokh["tok_instance_id"] or ooredoo_new_instance_id()
    psig = tokh["tok_plat_sig"] or ooredoo_new_plat_sig(iid)

    # نفس ترويسات تطبيق My Ooredoo Android المستعملة في الملف المرجعي.
    status_headers = ooredoo_base_headers(
        msisdn,
        ooredoo_new_fingerprint(msisdn, iid),
        ooredoo_new_corr_id(),
        ts,
        iid,
        psig,
    )
    status_headers["authorization"] = f"Bearer {token}"
    status_headers["accept"] = "application/json"

    # 1) التحقق من حالة الهدية قبل محاولة اللعب.
    status_url = f"{OOREDOO_BFF}/gamification/status"
    status = ooredoo_http("GET", status_url, status_headers, "", timeout=10)
    if not status:
        return {"error": "net"}
    if status.get("ip_blocked"):
        return {"error": "net"}
    if status.get("code") == 401:
        return {"auth_error": True}
    if status.get("code") == 200 and isinstance(status.get("json"), dict):
        st = status["json"]
        if st.get("played") is True:
            return {
                "already_played": True,
                "lastPlayedTime": st.get("lastPlayedTime", "?"),
            }

    # 2) طلب nonce الخاص بمسار gamification/play.
    nonce_headers = ooredoo_base_headers(
        msisdn,
        ooredoo_new_fingerprint(msisdn, iid),
        ooredoo_new_corr_id(),
        ooredoo_now_ms(),
        iid,
        psig,
    )
    nonce_headers["content-type"] = "application/json; charset=utf-8"
    nonce_headers["x-path"] = "/api/ooredoo-bff/gamification/play"
    nonce_headers["x-method"] = "GET"
    nonce_headers["x-force-update"] = "true"

    checkpoint = ooredoo_http(
        "POST",
        f"{OOREDOO_BFF}/checkpoint/token",
        nonce_headers,
        "{}",
        timeout=10,
    )
    if not checkpoint or checkpoint.get("ip_blocked"):
        return {"error": "net"}

    nonce = checkpoint.get("headers", {}).get("x-nonce-id")
    chronos = checkpoint.get("headers", {}).get("x-chronos-id")
    if not nonce or not chronos:
        return {"error": "net"}

    # 3) تنفيذ طلب الهدية اليومية مع nonce و chronos.
    play_headers = ooredoo_base_headers(
        msisdn,
        ooredoo_new_fingerprint(msisdn, iid),
        ooredoo_new_corr_id(),
        ooredoo_now_ms(),
        iid,
        psig,
    )
    play_headers["authorization"] = f"Bearer {token}"
    play_headers["accept"] = "application/json"
    play_headers["x-nonce-id"] = nonce
    play_headers["x-chronos-id"] = chronos

    result = ooredoo_http(
        "GET",
        f"{OOREDOO_BFF}/gamification/play",
        play_headers,
        "",
        timeout=10,
    )
    if not result:
        return {"error": "net"}
    if result.get("ip_blocked"):
        return {"error": "net"}
    if result.get("code") == 200 and isinstance(result.get("json"), dict):
        return result["json"]
    if result.get("code") == 500:
        return {"already_played": True}
    if result.get("code") == 401:
        return {"auth_error": True}
    return {"error": f"HTTP {result.get('code', '?')}"}


# --- صناديق Power Snake ---
def ooredoo_power_snake_headers(msisdn, user, is_post=False):
    """رؤوس Power Snake وفق نمط تطبيق Android الظاهر في طلب المستخدم.
    لا يطبع الرمز ولا يخزنه؛ يعتمد على جلسة الحساب المحفوظة في البوت.
    """
    token = str(user.get("access_token") or "")
    if not token:
        return None
    claims = ooredoo_decode_jwt(token)
    device_id = str(claims.get("device-id") or user.get("tok_instance_id") or "")
    if not device_id:
        return None
    plat_sig = user.get("tok_plat_sig") or ooredoo_new_plat_sig(device_id)
    request_ts = ooredoo_now_ms()
    fingerprint_payload = (request_ts + device_id + str(msisdn)).encode()
    fingerprint = hmac.new(request_ts.encode(), fingerprint_payload, hashlib.sha256).hexdigest()
    headers = {
        "User-Agent": "Dart/3.11 (dart:io)",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "x-msisdn": str(msisdn),
        "x-device-fingerprint": fingerprint,
        "x-platform-origin": "mobile-android",
        "Authorization": f"Bearer {token}",
        "x-correlation-id": ooredoo_new_corr_id(),
        "platform": "android",
        "x-version": "1.5.21",
        "x-platform-data-signature": plat_sig,
        "x-timestamp": request_ts,
        "x-instance-id": device_id,
    }
    if is_post:
        headers["Content-Type"] = "application/json"
    return headers


def ooredoo_power_snake_list(msisdn, user):
    h = ooredoo_power_snake_headers(msisdn, user)
    if not h:
        return {"error": "جلسة أوريدو ناقصة أو غير صالحة"}
    r = ooredoo_http("GET", f"{OOREDOO_BFF}/gamification/power-snake?status=AVAILABLE", h, "", timeout=15)
    if not r:
        return {"error": "تعذر الاتصال بخادم أوريدو"}
    if r.get("ip_blocked"):
        return {"error": "رفض الخادم الطلب؛ أعد المحاولة لاحقاً"}
    if r.get("code") == 401:
        return {"_need_refresh": True}
    if r.get("code") == 200 and isinstance(r.get("json"), dict):
        data = r["json"]
        items = data.get("items")
        if isinstance(items, list):
            return {"total": data.get("total", len(items)), "items": items}
        return {"error": "استجابة الخادم لا تحتوي على قائمة فرص صالحة"}
    return {"error": f"HTTP {r.get('code', '?')}"}


def ooredoo_power_snake_redeem(msisdn, user, box_uuid):
    # لا يُرسل إلا UUID صالح بصيغة UUID القياسية.
    try:
        parsed_uuid = uuid.UUID(str(box_uuid))
        if str(parsed_uuid) != str(box_uuid).lower():
            raise ValueError("non-canonical UUID")
    except (ValueError, TypeError, AttributeError):
        return {"error": "معرّف الصندوق غير صالح"}
    h = ooredoo_power_snake_headers(msisdn, user, is_post=True)
    if not h:
        return {"error": "جلسة أوريدو ناقصة أو غير صالحة"}
    r = ooredoo_http("POST", f"{OOREDOO_BFF}/gamification/power-snake/{parsed_uuid}/redeem", h, "", timeout=18)
    if not r:
        return {"error": "تعذر الاتصال بخادم أوريدو"}
    if r.get("ip_blocked"):
        return {"error": "رفض الخادم الطلب؛ أعد المحاولة لاحقاً"}
    if r.get("code") == 401:
        return {"_need_refresh": True}
    if r.get("code") in (200, 201) and isinstance(r.get("json"), dict):
        return r["json"]
    body = r.get("json") if isinstance(r.get("json"), dict) else {}
    return {"error": body.get("message") or f"HTTP {r.get('code', '?')}"}

def handle_oo_snake_boxes(call):
    cid = call.message.chat.id
    info = user_numbers.get(cid)
    if not info or info.get("operator") != "ooredoo":
        bot.answer_callback_query(call.id, "جلسة أوريدو غير موجودة", show_alert=True); return
    if not ooredoo_is_verified(cid):
        bot.answer_callback_query(call.id); user_data[cid] = {"step":"await_verify", "offer":"ooredoo"}
        edit_or_send(cid, call.message.message_id, VERIFY_MSG, reply_markup=create_verify_keyboard()); return
    bot.answer_callback_query(call.id, "جارٍ جلب الصناديق...")
    user = ooredoo_get_user(cid)
    res = ooredoo_call_refresh(cid, ooredoo_power_snake_list, user.get("msisdn"), user)
    if not isinstance(res, dict) or res.get("error") or res.get("expired"):
        edit_or_send(cid, call.message.message_id, "❌ تعذر جلب صناديق Power Snake. تحقق من اتصالك وجلسة الدخول.", reply_markup=create_ooredoo_keyboard(cid)); return
    boxes = res.get("items") or []
    if not boxes:
        no_gifts_text = (
            "🐍 لا توجد هدايا متاحة في Power Snake حالياً.\n"
            "ـــــــــــــــــــــــــــــــــــــــــــــــــــ\n\n"
            "🎁 إذا أردت كسب هدايا Power Snake، يجب عليك تفعيل عرض 30 دج اليومي.\n\n"
            "💎 معلومات العرض اليومي 30 دج:\n"
            "📶 200MB إنترنت\n"
            "📘 فايسبوك غير محدود\n"
            "🐍 هدية Power Snake\n\n"
            "إذا أردت تفعيل العرض، اضغط على زر «تفعيل عرض 30 دج»."
        )
        no_gifts_kb = InlineKeyboardMarkup(row_width=1)
        no_gifts_kb.row(InlineKeyboardButton(
            "💎 تفعيل عرض 30 دج",
            callback_data="oo_daily30_view",
            style="success"
        ))
        no_gifts_kb.row(InlineKeyboardButton(
            "🏠 عودة إلى الصفحة الرئيسية",
            callback_data="back_to_main"
        ))
        edit_or_send(
            cid,
            call.message.message_id,
            no_gifts_text,
            reply_markup=no_gifts_kb
        )
        return
    kb = InlineKeyboardMarkup(row_width=1)
    lines = [f"🐍 لديك {len(boxes)} صندوق/صناديق متاحة:"]
    for i, box in enumerate(boxes[:10]):
        uid = box.get("uuid")
        if isinstance(uid, str) and len(uid) == 36:
            # لا نخزن معرّفات من الرد في callback طويل؛ UUID قصير ضمن الحد.
            kb.row(InlineKeyboardButton(f"🎁 فتح الصندوق {i+1}", callback_data=f"oo_snake_redeem:{uid}"))
            lines.append(f"• الصندوق {i+1} — ينتهي: {box.get('expiryDate','غير محدد')}")
    kb.row(InlineKeyboardButton("🔄 تحديث", callback_data="oo_snake_boxes"))
    kb.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    edit_or_send(cid, call.message.message_id, "\n".join(lines), reply_markup=kb)

def _power_snake_reward_details(reward):
    """يعيد تفاصيل الهدية كما وردت من API دون افتراض حجم ثابت."""
    data = reward.get("reward") if isinstance(reward, dict) else None
    data = data if isinstance(data, dict) else {}

    amount = data.get("usage-value")
    unit = data.get("usage-unit")
    validity = data.get("validity")
    validity_unit = data.get("validity-unit")

    def valid_value(value):
        if value is None:
            return False
        value_text = str(value).strip()
        return bool(value_text) and value_text.lower() not in {"?", "none", "null", "unknown", "n/a"}

    # لا نعرض حجمًا إلا إذا وصل المقدار والوحدة معًا من استجابة أوريدو.
    has_size = valid_value(amount) and valid_value(unit)
    size_text = f"{str(amount).strip()} {str(unit).strip()}" if has_size else None

    has_validity = valid_value(validity) and valid_value(validity_unit)
    validity_label = {"D": "يوم", "H": "ساعة", "M": "دقيقة"}.get(
        str(validity_unit).strip().upper(), str(validity_unit).strip()
    ) if has_validity else None
    validity_text = f"{str(validity).strip()} {validity_label}" if has_validity else None

    return size_text, validity_text


def handle_oo_snake_redeem(call, box_uuid):
    cid = call.message.chat.id
    info = user_numbers.get(cid)
    if not info or info.get("operator") != "ooredoo" or not ooredoo_is_verified(cid):
        bot.answer_callback_query(call.id, "تحقق من تسجيل الدخول أولاً", show_alert=True); return
    # تأكيد صريح قبل تنفيذ POST الذي يستهلك الصندوق ويستلم المكافأة.
    kb = InlineKeyboardMarkup(row_width=2)
    kb.row(InlineKeyboardButton("✅ نعم، افتح الصندوق", callback_data=f"oo_snake_confirm:{box_uuid}"),
           InlineKeyboardButton("❌ إلغاء", callback_data="oo_snake_boxes"))
    bot.answer_callback_query(call.id)
    edit_or_send(cid, call.message.message_id, "هل تريد فتح هذا الصندوق الآن؟ لا يمكن التراجع عن استلام المكافأة.", reply_markup=kb)

def handle_oo_snake_confirm(call, box_uuid):
    cid = call.message.chat.id
    info = user_numbers.get(cid)
    user = ooredoo_get_user(cid)
    if not info or info.get("operator") != "ooredoo" or not ooredoo_is_verified(cid) or not user:
        bot.answer_callback_query(call.id, "انتهت الجلسة؛ سجّل الدخول مجدداً", show_alert=True); return
    # تحقق من أن UUID ما زال ضمن الفرص المتاحة لهذا الحساب قبل تنفيذ الاستبدال.
    try:
        parsed_uuid = str(uuid.UUID(str(box_uuid)))
    except (ValueError, TypeError, AttributeError):
        bot.answer_callback_query(call.id, "معرّف الصندوق غير صالح", show_alert=True); return
    bot.answer_callback_query(call.id, "جارٍ التحقق من الصندوق...")
    current = ooredoo_call_refresh(cid, ooredoo_power_snake_list, user.get("msisdn"), user)
    available = current.get("items", []) if isinstance(current, dict) else []
    if not any(isinstance(item, dict) and item.get("uuid") == parsed_uuid and item.get("status", "AVAILABLE") == "AVAILABLE" for item in available):
        edit_or_send(cid, call.message.message_id,
            "⚠️ هذا الصندوق لم يعد متاحاً أو سبق استبداله. حدّث قائمة الصناديق.",
            reply_markup=InlineKeyboardMarkup().add(InlineKeyboardButton("🐍 تحديث الصناديق", callback_data="oo_snake_boxes")))
        return
    bot.send_chat_action(cid, "typing")
    res = ooredoo_call_refresh(cid, ooredoo_power_snake_redeem, user.get("msisdn"), user, parsed_uuid)
    reward = (res or {}).get("assignedReward") if isinstance(res,dict) else None
    if isinstance(res,dict) and res.get("message") == "Power snake redeemed successfully" and isinstance(reward,dict):
        size_text, validity_text = _power_snake_reward_details(reward)
        # لا نخمن الحجم أو الصلاحية إذا لم يرسلهما API بوضوح.
        shown_size = size_text or "لم يحدده رد أوريدو"
        shown_validity = validity_text or "لم تحددها استجابة أوريدو"
        msg = f"🎉 تم فتح الصندوق بنجاح!\n\n🎁 المكافأة: {shown_size}\n⏳ الصلاحية: {shown_validity}"
        try:
            try:
                log_user = build_user_info(bot.get_chat(cid))
            except Exception:
                log_user = {"id": cid, "first_name": "مستخدم", "username": ""}
            power_package = f"Power Snake — {size_text}" if size_text else "Power Snake"
            power_extra = f"حجم الإنترنت: {shown_size} | الصلاحية: {shown_validity}"
            publish_unified_activation_result("أوريدو — Power Snake", power_package, user.get("msisdn"), log_user, power_extra)
            bot.send_message(
                cid,
                f"🎉 مبروك! حصلت على صندوق Power Snake بنجاح! 🎁\n\n"
                f"🌐 المكافأة: {shown_size}\n⏳ الصلاحية: {shown_validity}"
            )
        except Exception as notify_error:
            logging.warning("تعذر إرسال إشعار الحصول على صندوق Power Snake للمستخدم %s: %s", cid, notify_error)
    else:
        detail = res.get("error") if isinstance(res, dict) else None
        if detail == "expired":
            msg = "❌ انتهت جلسة أوريدو. أعد تسجيل الدخول ثم حاول مجدداً."
        elif detail:
            msg = f"❌ تعذر استبدال الصندوق: {detail}"
        else:
            msg = "❌ لم يؤكد الخادم استلام المكافأة. قد يكون الصندوق استُهلك أو انتهت صلاحيته."
    kb = InlineKeyboardMarkup(row_width=1)
    kb.row(InlineKeyboardButton("🐍 تحديث الصناديق", callback_data="oo_snake_boxes"))
    kb.row(InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_to_main"))
    edit_or_send(cid, call.message.message_id, msg, reply_markup=kb)


def ooredoo_activate_daily_gift(chat_id, msisdn, user):
    """يرجع (ok, نتيجة): عند النجاح قاموس {gift, hours}، وعند الفشل نص الخطأ."""
    generic = "الخدمة غير متاحة مؤقتاً 🕞\nأعد المحاولة بعد قليل 🔄\nإذا استمر الخطأ تواصل مع الدعم 👤"
    try:
        res = ooredoo_call_refresh(chat_id, ooredoo_gam_play, msisdn, user)
        res = res if isinstance(res, dict) else {}
        err = res.get("error")
        if err == "expired":
            ooredoo_delete_user(chat_id)
            return False, "⚠️ انتهت صلاحية الجلسة، اضغط «تفعيل إنترنت» وأعد التحقق من ملكية الرقم."
        if res.get("already_played"):
            return False, "⚠️ لقد استلمت الهدية اليومية مسبقاً\n\nيرجى إعادة المحاولة بعد 24 ساعة ⏳"
        if err:
            return False, generic
        if res.get("giftName") or res.get("validityHour"):
            return True, {"gift": res.get("giftName") or "الهدية اليومية", "hours": res.get("validityHour", "")}
        return False, generic
    except Exception as e:
        logging.error(f"خطأ في ooredoo_activate_daily_gift: {e}", exc_info=True)
        return False, generic


def ooredoo_activate_target_bundle(chat_id, msisdn, user):
    """تفعيل أوريدو بمنطق vvv: الهدية المجانية (2جيقا) فقط.
    يرجع (ok, نتيجة): عند النجاح قاموس {size, validity}، وعند الفشل نص الخطأ."""
    generic = "❌ حدث خطأ، يرجى إعادة المحاولة لاحقا."
    try:
        res = ooredoo_call_refresh(chat_id, ooredoo_buy_cvm, msisdn, user, OOREDOO_FREE_BUNDLE)
        res = res if isinstance(res, dict) else {}
        err = res.get("error")
        if res.get("success"):
            return True, {"size": "2 Go", "validity": "1"}
        if err == "expired":
            ooredoo_delete_user(chat_id)
            return False, "⚠️ انتهت صلاحية الجلسة، اضغط «تفعيل إنترنت» وأعد التحقق من ملكية الرقم."
        if err == "already_used":
            return False, "⚠️ لقد استفدت من عرض مسبقاً\n\nيرجى إعادة المحاولة بعد انتهاء مهلة 24 ساعة ⏳"
        if err in ("insufficient_balance", "not_eligible", "purchase_failed"):
            return False, ooredoo_activation_failure_text(err)
        if err and err not in ("net", "refresh_failed") and not str(err).startswith("HTTP"):
            return False, "❌ تعذر إكمال تفعيل العرض. حاول لاحقاً."
        return False, generic
    except Exception as e:
        logging.error(f"خطأ في ooredoo_activate_target_bundle: {e}", exc_info=True)
        return False, generic


def _validity_text(validity):
    v = html.escape(str(validity).strip())
    return "يوم واحد" if v == "1" else f"{v} أيام"


def ooredoo_success_text(size, validity, recipient_html=None, sim_name="أوريدو 🔴"):
    """نص رسالة نجاح أوريدو (HTML): العناوين عريضة. المستلم يظهر فقط في رسالة النشر."""
    lines = [
        "<b>📌 تم تفعيل إنترنت 🟢</b>",
        "",
        f"• صالح لمدة {_validity_text(validity)} 🕗",
        "",
        f"<b>حجم الإنترنت :</b> {html.escape(str(size))} 🥳",
    ]
    if recipient_html:
        lines += ["", f"<b>نوع الشريحة :</b> {sim_name}", "", f"<b>المستلم :</b> {recipient_html}"]
    lines += ["", html.escape(DEVELOPER_FOLLOW_TEXT)]
    return "\n".join(lines)


def recipient_link(from_user):
    """هوية المستفيد في سجل القناة: اسم المستخدم إن وجد، وإلا معرف تيليجرام."""
    username = getattr(from_user, "username", None)
    user_id = getattr(from_user, "id", None)
    if username:
        u = html.escape(str(username).lstrip("@"))
        return f'<a href="https://t.me/{u}">@{u}</a>'
    return f'<code>{html.escape(str(user_id if user_id is not None else "غير متوفر"))}</code>'


def recipient_link_from_info(user_info):
    """يعرض @username، أو Telegram ID عند عدم وجود اسم مستخدم."""
    info = user_info or {}
    uname = str(info.get('username') or '').strip().lstrip('@')
    if uname and uname != "لا يوجد":
        u = html.escape(uname)
        return f'<a href="https://t.me/{u}">@{u}</a>'
    user_id = info.get("id", info.get("user_id"))
    return f'<code>{html.escape(str(user_id if user_id is not None else "غير متوفر"))}</code>'


def ooredoo_log_keyboard():
    """أزرار رسالة النشر: (تفعيل إنترنت | تغيير الرقم) في سطر، والقناة تحتهما. تفتح البوت لأن البوت لا يتحدث في المجموعات."""
    bot_url = f"https://t.me/{BOT_USERNAME}"
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("⚡ تفعيل إنترنت", url=bot_url),
        InlineKeyboardButton("📱 تغيير الرقم", url=bot_url)
    )
    markup.row(InlineKeyboardButton("📢 قناة البوت", url=CHANNEL_URL))
    return markup


def _ooredoo_gift_size(gift_name):
    """استخراج حجم الإنترنت إن كان مذكوراً صراحةً في اسم الهدية."""
    match = re.search(r"(\d+(?:[.,]\d+)?\s*(?:Go|GB|Mo|MB))", str(gift_name or ""), re.IGNORECASE)
    return match.group(1).replace(" ", "") if match else "غير محدد في رد أوريدو"


def unified_activation_result_text(service, package, phone, user, extra=None):
    """قالب موحد لقناة نتائج التفعيل، يقبل كائن Telegram أو قاموس بيانات."""
    if isinstance(user, dict):
        uid = user.get("id", user.get("user_id"))
        username = str(user.get("username") or "").strip().lstrip("@")
        first_name = str(user.get("first_name") or "").strip()
    else:
        uid = getattr(user, "id", None)
        username = str(getattr(user, "username", None) or "").strip().lstrip("@")
        first_name = str(getattr(user, "first_name", None) or "").strip()
    beneficiary = f"@{html.escape(username)}" if username else html.escape(first_name or "غير متوفر")
    phone_text = html.escape(mask_msisdn(str(phone))) if phone else "غير متوفر"
    package_text = html.escape(str(package or "غير محددة"))
    if extra:
        package_text += " | " + html.escape(str(extra))
    uid_text = html.escape(str(uid if uid is not None else "غير متوفر"))
    stamp = datetime.now(BOT_TZ).strftime("%H:%M:%S | %d-%m-%Y")
    return "\n".join([
        "<b>✅ تـوثـيـق عـمـلـيـة تـفـعـيـل نـاجـحـة — ROF BOT 😍</b>",
        "╔══════════════════════╗",
        f"📌 الخدمة: {html.escape(str
         (service or 'غير محددة'))}",
        f"🎁 الباقة: {package_text}",
        "╠══════════════════════╣",
        f"📲 الرقم: <code>{phone_text}</code>",
        f"👤 المستفيد: {beneficiary}",
        f"المعرف؛ <code>{uid_text}</code> 🆔",
        f"🕒 التوقيت: {stamp}",
        "╚══════════════════════╝",
        "💠 تم إتمام الطلب بنجاح واستقرار عبر ROF BOT 🔥😩",
    ])


def publish_unified_activation_result(service, package, phone, user, extra=None):
    log_chat = get_log_chat_id()
    if not log_chat:
        logging.error("قناة نتائج التفعيل غير محددة؛ تعذر نشر نتيجة %s", service)
        return False
    try:
        bot.send_message(log_chat, unified_activation_result_text(service, package, phone, user, extra),
                         parse_mode="HTML", reply_markup=ooredoo_log_keyboard(),
                         disable_web_page_preview=True)
        return True
    except Exception as exc:
        logging.error("فشل نشر نتيجة التفعيل الموحدة: %s", exc, exc_info=True)
        return False


def ooredoo_result_text(from_user, offer_name, size, validity, phone):
    package = str(offer_name or "عرض أوريدو")
    extra = f"حجم الإنترنت: {size or 'غير محدد'} | الصلاحية: {validity or 'غير محددة'}"
    return unified_activation_result_text("أوريدو", package, phone, from_user, extra)


def send_ooredoo_log(from_user, result, phone=None, offer_name="عرض أوريدو"):
    result = result if isinstance(result, dict) else {}
    extra = f"حجم الإنترنت: {result.get('size') or 'غير محدد'} | الصلاحية: {_validity_text(result.get('validity'))}"
    return publish_unified_activation_result("أوريدو", offer_name, phone, from_user, extra)

def send_ooredoo_daily_gift_log(from_user, result, phone):
    result = result if isinstance(result, dict) else {}
    gift_name = result.get("gift") or "الهدية اليومية"
    size = _ooredoo_gift_size(gift_name)
    hours = result.get("hours")
    validity = f"{hours} ساعة" if hours not in (None, "") else "غير محددة"
    extra = f"حجم الإنترنت: {size} | الصلاحية: {validity}"
    return publish_unified_activation_result("أوريدو", gift_name, phone, from_user, extra)



# ==========================================
#             دوال API جيزي
# ==========================================

def djezzy_build_proxies(proxy):
    """يحوّل بيانات البروكسي إلى صيغة requests.proxies، أو None للاتصال المباشر."""
    if not proxy:
        return None
    # بروكسيات لوحة الأدمن تُحفظ كرابط كامل بعد التحقق من صيغته.
    if proxy.get("url"):
        return {"http": proxy["url"], "https": proxy["url"]}
    if not proxy.get("host"):
        return None
    scheme = proxy.get("scheme", "http")
    if proxy.get("userpass"):
        address = f"{scheme}://{proxy['userpass']}@{proxy['host']}"
    else:
        address = f"{scheme}://{proxy['host']}"
    return {"http": address, "https": address}


def djezzy_request(method, url, **kwargs):
    """يجرب البروكسيات الثابتة ثم بروكسيات لوحة الأدمن عند فشل الاتصال فقط.
    أي استجابة HTTP من الخدمة تُعاد كما هي ولا تؤدي إلى تبديل البروكسي أو إعادة الطلب."""
    timeout = kwargs.pop('timeout', 15)
    last_exc = None
    for proxy in get_valid_proxies() + [None]:
        try:
            proxies = djezzy_build_proxies(proxy)
            # بمجرد وصول استجابة HTTP، حتى لو كانت رفضاً أو خطأً، لا نعيد الطلب عبر بروكسي آخر.
            return requests.request(method, url, proxies=proxies, timeout=timeout, **kwargs)
        except requests.RequestException as e:
            last_exc = e
            continue
        except Exception as e:
            last_exc = e
            continue
    if last_exc:
        logging.error(f"فشل طلب جيزي عبر كل البروكسيات ({url}): {last_exc}")
    return None


def request_otp_djezzy(phone, full_headers=False):
    """يرسل رمز SMS وفق برمجة وحدة التحقق المستقلة لجيزي."""
    phone = str(phone or "").strip()
    if not re.fullmatch(r"2137\d{8}", phone):
        logging.warning("رفض إرسال رمز جيزي بسبب صيغة رقم غير صالحة")
        return False
    if not CLIENT_ID:
        logging.error("تعذر إرسال رمز جيزي: CLIENT_ID غير مضبوط")
        return False

    url = "https://apim.djezzy.dz/mobile-api/oauth2/registration"
    params = {"msisdn": phone, "client_id": CLIENT_ID, "scope": "smsotp"}
    payload = {
        "consent-agreement": [{"marketing-notifications": False}],
        "is-consent": True,
    }
    headers = {
        "User-Agent": UA,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "accept-language": "ar",
        "Connection": "keep-alive",
    }
    try:
        res = djezzy_request(
            "POST", url, params=params, json=payload,
            headers=headers, timeout=15
        )
        if res is not None and res.status_code in (200, 201):
            return True
        status = res.status_code if res is not None else "connection-error"
        logging.warning("رفض طلب إرسال رمز جيزي: %s", status)
        return False
    except Exception as e:
        logging.warning("تعذر إرسال رمز جيزي: %s", type(e).__name__)
        return False


def normalize_djezzy_otp(value):
    """يوحّد الأرقام العربية والفارسية إلى أرقام ASCII مع الحفاظ على الأصفار الأولى."""
    value = str(value or "").strip()
    translation = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    return value.translate(translation).replace(" ", "")


def login_djezzy_full(phone, otp):
    """يتحقق من رمز SMS وفق وحدة جيزي ويعيد بيانات الجلسة عند النجاح."""
    phone = str(phone or "").strip()
    otp = normalize_djezzy_otp(otp)

    if not re.fullmatch(r"2137\d{8}", phone):
        logging.warning("رفض تحقق جيزي بسبب صيغة رقم غير صالحة")
        return None
    if not re.fullmatch(r"\d{4,6}", otp):
        logging.warning("رفض تحقق جيزي بسبب صيغة رمز غير صالحة")
        return None
    if not CLIENT_ID or not isinstance(CLIENT_SECRET, str) or not CLIENT_SECRET.strip():
        logging.error("بيانات API جيزي غير مكتملة: يلزم CLIENT_ID وDJEZZY_CLIENT_SECRET")
        return None

    url = "https://apim.djezzy.dz/mobile-api/oauth2/token"
    data = {
        "otp": otp,
        "mobileNumber": phone,
        "grant_type": "mobile",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET.strip(),
        "scope": "djezzyAppV2",
    }
    headers = {
        "User-Agent": UA,
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    try:
        res = djezzy_request("POST", url, data=data, headers=headers, timeout=15)
        if res is None:
            logging.warning("تعذر الاتصال بخدمة جيزي أثناء التحقق")
            return None
        if res.status_code != 200:
            logging.warning("فشل التحقق من رمز جيزي: HTTP %s", res.status_code)
            return None
        try:
            token_data = res.json()
        except ValueError:
            logging.warning("رد خدمة جيزي أثناء التحقق ليس JSON صالحاً")
            return None
        if not isinstance(token_data, dict) or not token_data.get("access_token"):
            logging.warning("لم تُرجع خدمة جيزي access_token بعد التحقق")
            return None
        return token_data
    except requests.RequestException as e:
        logging.warning("تعذر الاتصال أثناء التحقق من جيزي: %s", type(e).__name__)
        return None
    except Exception as e:
        logging.exception("خطأ غير متوقع أثناء التحقق من جيزي: %s", type(e).__name__)
        return None


def djezzy_selected_offer_title(state):
    """يعيد الاسم الحقيقي للعرض المرتبط بطلب رمز التحقق الحالي."""
    state = state or {}
    paid_idx = state.get("paid_offer_idx")
    if paid_idx is not None:
        try:
            offer = _djz_offer_by_idx(int(paid_idx))
            if offer:
                return str(offer.get("name") or "العرض المختار")
        except (TypeError, ValueError):
            pass
    offer_key = state.get("offer")
    if offer_key in OFFER_TITLES:
        return str(OFFER_TITLES[offer_key])
    return "العرض المختار"


def login_djezzy(phone, otp):
    data = login_djezzy_full(phone, otp)
    return data.get('access_token') if data else None


def activate_offer(phone, token, offer_code, offer_name):
    """يرجع (نجاح, رسالة, فشل_التوثيق)."""
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/subscribers/activate-product/{phone}"
    payload = {"packageCode": offer_code}
    headers = {'User-Agent': UA, 'Authorization': f"Bearer {token}", 'Content-Type': "application/json"}
    try:
        res = djezzy_request("POST", url, json=payload, headers=headers)
        if not res:
            return False, "❌ خطأ في الاتصال (فشلت كل البروكسيات)", False
        if res.status_code in [200, 201, 202]:
            return True, f"✅ تم تفعيل {offer_name} بنجاح!", False
        if res.status_code == 401:
            return False, "❌ انتهت صلاحية الجلسة", True
        try:
            err = res.json().get('message', {}).get('ar', 'رصيد غير كافٍ أو العرض غير متاح')
            return False, f"❌ فشل التفعيل: {err}", False
        except Exception:
            return False, f"❌ فشل التفعيل: خطأ {res.status_code}", False
    except Exception as e:
        logging.error(f"خطأ في تفعيل العرض: {e}")
        return False, f"❌ خطأ في الاتصال: {str(e)}", False




# --- تفعيل Walk reward للعرض اليومي 6 Go فقط ---

def activate_walk_reward(token, phone, code="GIFTWALKWIN6GDAY"):
    """تفعيل عرض Walk Reward بالطريقة الجديدة؛ يرجع (نجاح، رسالة، فشل التوثيق)."""
    url = (
        "https://apim.djezzy.dz/mobile-api/api/v1/"
        f"services/walk/activate-reward/{phone}"
    )
    headers = {
        "User-Agent": "MobileApp/3.0.0",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Accept-Encoding": "gzip",
        "accept-language": "fr",
        "authorization": f"Bearer {token}",
    }
    generic = "⛔ هذه العملية غير متوفرة.\\n\\nقد يكون العرض غير متاح لرقمك حالياً."
    try:
        response = djezzy_request(
            "POST", url, json={"packageCode": code},
            headers=headers, timeout=25
        )
        if response is None:
            return False, "❌ خطأ في الاتصال، حاول لاحقاً", False

        try:
            data = response.json()
        except Exception:
            data = None

        inner_status, msg_en, msg_ar = 0, "", ""
        if isinstance(data, dict):
            try:
                inner_status = int(data.get("status") or 0)
            except (TypeError, ValueError):
                inner_status = 0
            message = data.get("message") or ""
            if isinstance(message, dict):
                msg_en = str(message.get("en") or "")
                msg_ar = str(message.get("ar") or "")
            else:
                msg_en = str(message)

        status = response.status_code
        if status == 401:
            return False, "❌ انتهت صلاحية الجلسة", True
        if status in (200, 201):
            if inner_status == 402:
                return False, "❌ رصيدك غير كافٍ للاستفادة من هذا العرض", False
            if inner_status == 403:
                return False, generic, False
            ok = (
                "successfully" in msg_en.lower()
                or "تم" in msg_ar
                or status == 201
                or inner_status in (200, 201)
                or (not msg_en.strip() and inner_status == 0)
            )
            return (True, None, False) if ok else (False, generic, False)
        if status in (202, 409):
            return True, None, False
        if status == 402:
            return False, "❌ رصيدك غير كافٍ للاستفادة من هذا العرض", False
        if status == 403:
            all_messages = (msg_ar + " " + msg_en).lower()
            if "already" in all_messages or "بالفعل" in msg_ar or "سبق" in msg_ar:
                return (
                    False,
                    "⚠️ العرض مفعّل حالياً على رقمك.\\n\\n"
                    "⏳ يمكنك تفعيله مرة أخرى بعد انتهاء العرض الحالي.",
                    False,
                )
            return False, generic, False
        if status == 404:
            return (
                False,
                "⛔ العرض غير متوفر حالياً.\\n\\n"
                "قد يكون الرقم غير مؤهل لهذا العرض.",
                False,
            )
        return False, "❌ حدث خطأ، يرجى إعادة المحاولة لاحقاً.", False
    except Exception as exc:
        logging.error("خطأ في تفعيل 6Go: %s", exc, exc_info=True)
        return False, "❌ حدث خطأ، يرجى إعادة المحاولة لاحقاً.", False


def activate_scan_reward(token, msisdn):
    """يرجع (نجاح, فشل_التوثيق)."""
    try:
        act_url = [f"{BASE_URL}/api/v1/services/walk/activate-reward/{phone}",
            f"{BASE_URL}/api/v2/services/walk/activate-reward/{phone}"]
        kwargs = {"json": {"packageCode": SCAN_PACKAGE_CODE}} if SCAN_PACKAGE_CODE else {}
        r_act = djezzy_request("POST", act_url, headers={**HEADERS, 'authorization': token}, timeout=10, **kwargs)
        if not r_act:
            return False, False
        return r_act.status_code in [200, 201], r_act.status_code == 401
    except Exception as e:
        logging.error(f"خطأ في تفعيل Scan: {e}")
        return False, False


# ==========================================
#          دوال الأزرار - المستخدم
# ==========================================

def create_ask_number_keyboard(chat_id):
    """أزرار شاشة طلب الرقم."""
    if chat_id not in ADMIN_IDS:
        return None   # لا أزرار لغير المشرف في شاشة طلب الرقم
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("⚙️ لوحة التحكم", callback_data="admin_panel_button"))
    return markup



# ==========================================
#       مزايا إضافية من ملف DJIZE
# ==========================================

SAVED_NUMBERS_FILE = os.path.join(SCRIPT_DIR, "saved_numbers.json")
DJZ_FREE_PACKAGES = {
    "walk1": {
        "title": "1GB",
        "package_code": "GIFTWALKWIN1GO",
        "cooldown": 24 * 60 * 60,
        "endpoint": "walk",
        "size": "1GB",
    },
    "shake6": {
        "title": "6GB Shake",
        "package_code": "GIFTWALKWIN6GDAY",
        "cooldown": 24 * 60 * 60,
        "endpoint": "shake",
        "size": "6GB",
    },
}


def load_saved_numbers():
    try:
        with open(SAVED_NUMBERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_saved_number(chat_id, phone, operator):
    """يحفظ آخر ثلاثة أرقام موثقة لكل مستخدم دون حذف جلسات التحقق."""
    info = parse_phone(phone)
    if not info:
        return False
    local = info.get("local") or str(phone)
    entry = {
        "local": local,
        "intl": info.get("intl"),
        "operator": operator or info.get("operator"),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }
    with file_lock:
        data = load_saved_numbers()
        key = str(chat_id)
        rows = data.get(key, [])
        if not isinstance(rows, list):
            rows = []
        rows = [x for x in rows if isinstance(x, dict) and x.get("intl") != entry["intl"]]
        rows.insert(0, entry)
        data[key] = rows[:3]
        tmp = SAVED_NUMBERS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SAVED_NUMBERS_FILE)
    return True



def session_management_menu(chat_id, message_id=None):
    """يعرض حالة جلسة الرقم الحالي مع خيارات الحذف وإعادة التحقق."""
    info = user_numbers.get(chat_id)
    if not info:
        return edit_or_send(chat_id, message_id, "⚠️ أدخل رقم هاتفك أولاً.")
    phone = info.get("intl", "")
    operator = info.get("operator")
    if operator == "djezzy":
        sess = get_verified(chat_id, phone)
        status = "🟢 توجد جلسة محفوظة" if sess and sess.get("access_token") else "🔴 لا توجد جلسة موثقة"
    elif operator == "ooredoo":
        acc = ooredoo_accounts.get(str(chat_id), {}).get(phone)
        status = "🟢 يوجد حساب محفوظ" if acc and acc.get("access_token") else "🔴 لا توجد جلسة موثقة"
    else:
        status = "⚪ غير مدعوم"
    markup = InlineKeyboardMarkup(row_width=1)
    markup.row(InlineKeyboardButton("🔄 تجديد / إعادة التحقق من الجلسة", callback_data="session_renew"))
    markup.row(InlineKeyboardButton("🗑 حذف الجلسة الحالية", callback_data="session_delete"))
    markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    text = ("🔐 <b>إدارة الجلسة</b>\n\n"
            f"📱 الرقم: <code>{html.escape(mask_msisdn(phone))}</code>\n"
            f"📡 الشبكة: {'جيزي' if operator == 'djezzy' else 'أوريدو'}\n"
            f"الحالة: {status}\n\n"
            "يمكنك إعادة التحقق عند انتهاء صلاحية الجلسة، أو حذف بيانات الجلسة المحفوظة لهذا الرقم.\n"
            "ملاحظة: حالة الصلاحية الفعلية تُؤكَّد عند استخدام الجلسة مع الخدمة.")
    return edit_or_send(chat_id, message_id, text, reply_markup=markup, parse_mode="HTML")


def delete_current_session(chat_id, message_id=None):
    info = user_numbers.get(chat_id)
    if not info:
        return session_management_menu(chat_id, message_id)
    phone = info.get("intl", "")
    if info.get("operator") == "djezzy":
        drop_verified(chat_id, phone)
        user_sessions.pop(chat_id, None)
        save_sessions()
    elif info.get("operator") == "ooredoo":
        ooredoo_delete_user(chat_id)
        ooredoo_store.delete(f"session:{chat_id}:{phone}")
    clear_flow(chat_id)
    session_management_menu(chat_id, message_id)
    bot.send_message(chat_id, "🗑 تم حذف بيانات الجلسة المحفوظة للرقم الحالي. يمكنك تجديدها من زر إدارة الجلسة.")


def renew_current_session(chat_id, message_id=None):
    info = user_numbers.get(chat_id)
    if not info:
        return session_management_menu(chat_id, message_id)
    if info.get("operator") == "djezzy":
        # نستخدم مسار OTP الأصلي دون تفعيل أي عرض.
        user_data[chat_id] = {"step": "await_verify", "offer": "walk2"}
        return edit_or_send(chat_id, message_id,
                            "🔐 لتجديد جلسة جيزي، اضغط التحقق من الملكية ثم أدخل الرمز الذي يصلك عبر SMS.\nلن يتم تفعيل أي عرض.",
                            reply_markup=create_verify_keyboard())
    if info.get("operator") == "ooredoo":
        return run_async(begin_ooredoo_login, chat_id, info, True, message_id)
    return session_management_menu(chat_id, message_id)

def saved_numbers_menu(chat_id, message_id=None):
    rows = load_saved_numbers().get(str(chat_id), [])
    markup = InlineKeyboardMarkup(row_width=1)
    lines = ["📱 <b>الأرقام المحفوظة</b>", "يمكنك التبديل بين آخر ثلاثة أرقام تم التحقق منها:"]
    for idx, item in enumerate(rows[:3]):
        operator = "جيزي" if item.get("operator") == "djezzy" else "أوريدو"
        lines.append(f"\n{idx + 1}. {operator} — <code>{html.escape(mask_msisdn(item.get('intl', '')))}</code>")
        markup.row(InlineKeyboardButton(
            f"📲 اختيار الرقم {idx + 1} ({operator})",
            callback_data=f"saved_phone_{idx}"
        ))
    if not rows:
        lines.append("\nلا توجد أرقام محفوظة بعد. احفظ الرقم بعد إتمام التحقق من ملكيته.")
    markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    edit_or_send(chat_id, message_id, "\n".join(lines), reply_markup=markup, parse_mode="HTML")


def select_saved_number(chat_id, index, message_id=None):
    rows = load_saved_numbers().get(str(chat_id), [])
    if not isinstance(index, int) or index < 0 or index >= min(3, len(rows)):
        return saved_numbers_menu(chat_id, message_id)
    item = rows[index]
    info = parse_phone(item.get("local") or item.get("intl") or "")
    if not info:
        return edit_or_send(chat_id, message_id, "⚠️ الرقم المحفوظ غير صالح.")
    user_numbers[chat_id] = info
    if info.get("operator") == "djezzy":
        user_sessions[chat_id] = info["intl"]
        save_sessions()
        return send_djezzy_menu(chat_id, message_id, note="✅ تم اختيار الرقم المحفوظ.")
    ooredoo_use_account(chat_id, info["intl"])
    return send_ooredoo_menu(chat_id, message_id, note="✅ تم اختيار الرقم المحفوظ.")


def djz_check_free_offer_history(msisdn, access_token, offer_key):
    offer = DJZ_FREE_PACKAGES[offer_key]
    url = DJZ_2GO_HISTORY_URL.format(msisdn=msisdn)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": UA,
        "Accept-Language": "fr",
    }
    try:
        response = djezzy_request("GET", url, headers=headers, timeout=20)
        if response is None or response.status_code != 200:
            return False, -1, False
        body = response.json()
        records = body.get("data", []) if isinstance(body, dict) else []
        latest_ts = None
        for item in records:
            if not isinstance(item, dict) or item.get("packageCode") != offer["package_code"]:
                continue
            date_value = item.get("subscriptionDateTime")
            if not date_value:
                continue
            try:
                ts = datetime.fromisoformat(str(date_value).replace("Z", "+00:00")).timestamp()
                latest_ts = ts if latest_ts is None else max(latest_ts, ts)
            except (TypeError, ValueError, OverflowError):
                continue
        if latest_ts is None:
            return True, 0, True
        remaining = offer["cooldown"] - (time.time() - latest_ts)
        return (remaining <= 0, max(0, remaining), True)
    except Exception as exc:
        logging.warning("تعذر فحص أهلية %s: %s", offer_key, exc)
        return False, -1, False


def djz_activate_free_offer(msisdn, access_token, offer_key):
    offer = DJZ_FREE_PACKAGES[offer_key]
    if offer["endpoint"] == "shake":
        result = djz_activate_shake(msisdn, access_token, offer["package_code"])
        if result.get("success"):
            return True, None
        if result.get("token_expired"):
            return False, "انتهت صلاحية الجلسة"
        return False, result.get("error") or "تعذر تفعيل العرض"
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/services/walk/activate-reward/{msisdn}"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": UA,
        "Accept-Language": "fr",
    }
    for attempt in range(3):
        try:
            response = djezzy_request(
                "POST", url, headers=headers,
                json={"packageCode": offer["package_code"]}, timeout=20
            )
            if response is not None:
                if response.status_code in (200, 201, 204):
                    return True, None
                if response.status_code == 401:
                    return False, "انتهت صلاحية الجلسة"
                if response.status_code not in (429,) and response.status_code < 500:
                    try:
                        body = response.json()
                        message = body.get("message", {})
                        if isinstance(message, dict):
                            message = message.get("ar") or message.get("en") or ""
                        if message:
                            return False, str(message)
                    except Exception:
                        pass
        except Exception as exc:
            logging.warning("تعذر تفعيل %s: %s", offer_key, exc)
        if attempt < 2:
            time.sleep(1)
    return False, "فشل التفعيل، حاول لاحقاً"


def djz_free_offer_show(chat_id, message_id, offer_key):
    offer = DJZ_FREE_PACKAGES.get(offer_key)
    info = user_numbers.get(chat_id) or {}
    if not offer or info.get("operator") != "djezzy":
        return ask_for_number(chat_id, message_id=message_id)
    msisdn = info["intl"]
    if not get_verified(chat_id, msisdn):
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
    token = _djz_2go_get_token(chat_id, msisdn)
    if not token:
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
    ready, remaining, known = djz_check_free_offer_history(msisdn, token, offer_key)
    if not known:
        return edit_or_send(chat_id, message_id, "⚠️ تعذر فحص سجل العرض حالياً. لم يتم إرسال طلب تفعيل.",
                            reply_markup=create_main_keyboard(chat_id))
    if not ready:
        return edit_or_send(
            chat_id, message_id,
            f"⏳ <b>{offer['title']}</b> غير متاح بعد.\nالوقت المتبقي: <code>{_djz_2go_remaining_text(remaining)}</code>",
            reply_markup=create_main_keyboard(chat_id), parse_mode="HTML"
        )
    markup = InlineKeyboardMarkup(row_width=1)
    markup.row(InlineKeyboardButton(f"✅ تأكيد تفعيل {offer['title']}", callback_data=f"djz_confirm_free_{offer_key}"))
    markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return edit_or_send(
        chat_id, message_id,
        f"🎁 <b>{offer['title']} جاهز للتفعيل</b>\n\n"
        f"📦 الحجم: <b>{offer['size']}</b>\n"
        f"📱 الرقم: <code>{html.escape(mask_msisdn(msisdn))}</code>\n"
        f"⏳ الصلاحية/الانتظار: <b>{'24 ساعة'}</b>\n\nهل تريد المتابعة؟",
        reply_markup=markup, parse_mode="HTML"
    )



def djz_free_offer_status(chat_id, message_id=None):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return ask_for_number(chat_id, message_id=message_id)
    phone = info["intl"]
    if not get_verified(chat_id, phone):
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
    token = _djz_2go_get_token(chat_id, phone)
    if not token:
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())

    lines = [
        f"📱 <b>حالة العروض للرقم</b> <code>{html.escape(mask_msisdn(phone))}</code>",
        "━━━━━━━━━━━━━━━━━━━━"
    ]
    for key, title in (("walk1", "1GB"), ("shake6", "6GB Shake")):
        ready, remaining, known = djz_check_free_offer_history(phone, token, key)
        if not known:
            state = "تعذر التحقق"
        elif ready:
            state = "✅ جاهز للتفعيل"
        else:
            state = f"⏳ متبقي: {_djz_2go_remaining_text(remaining)}"
        lines.append(f"🎁 <b>{title}</b>: {state}")

    ready2, remaining2, status2, known2 = djz_2go_check_cooldown(phone, token)
    if not known2:
        state2 = "تعذر التحقق"
    elif ready2:
        state2 = "✅ جاهز للتفعيل"
    else:
        state2 = f"⏳ متبقي: {status2}"
    lines.append(f"🎉 <b>2GB الأسبوعية</b>: {state2}")

    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(
        InlineKeyboardButton("🎁 1GB", callback_data="djz_offer_1go"),
        InlineKeyboardButton("⚡ 6GB Shake", callback_data="djz_offer_6gb_shake")
    )
    markup.row(InlineKeyboardButton("🎉 2GB", callback_data="djz_offer_2go"))
    markup.row(InlineKeyboardButton("🔄 تحديث", callback_data="djz_offer_status"),
               InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return edit_or_send(chat_id, message_id, "\n".join(lines), reply_markup=markup, parse_mode="HTML")

def djz_free_offer_confirm(chat_id, offer_key, user_info=None):
    offer = DJZ_FREE_PACKAGES.get(offer_key)
    info = user_numbers.get(chat_id) or {}
    if not offer or info.get("operator") != "djezzy":
        return ask_for_number(chat_id)
    lock = _djz_2go_lock(chat_id)
    if not lock.acquire(blocking=False):
        return bot.send_message(chat_id, "⏳ هناك عملية أخرى قيد التنفيذ، حاول بعد قليل.")
    try:
        msisdn = info["intl"]
        if not get_verified(chat_id, msisdn):
            return bot.send_message(chat_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        token = _djz_2go_get_token(chat_id, msisdn)
        if not token:
            return bot.send_message(chat_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        ready, remaining, known = djz_check_free_offer_history(msisdn, token, offer_key)
        if not known:
            return bot.send_message(chat_id, "⚠️ تعذر التحقق من أهلية العرض. لم يتم إرسال طلب التفعيل.")
        if not ready:
            return bot.send_message(chat_id, f"⏳ العرض غير متاح بعد. المتبقي: {_djz_2go_remaining_text(remaining)}")
        bot.send_message(chat_id, f"⏳ جارٍ تفعيل {offer['title']}...")
        ok, error = djz_activate_free_offer(msisdn, token, offer_key)
        if ok:
            record_djezzy_success(chat_id, msisdn, offer_key, user_info or {})
            bot.send_message(
                chat_id,
                ooredoo_universal_success_text(
                    offer.get('title'), data=offer.get('size')
                ),
                parse_mode="HTML", reply_markup=daily30_result_keyboard()
            )
        else:
            bot.send_message(chat_id, f"❌ تعذر تفعيل {offer['title']}\nالسبب: {html.escape(str(error or 'غير معروف'))}",
                             parse_mode="HTML", reply_markup=create_main_keyboard(chat_id))
    finally:
        lock.release()


def api_fetch_mgm_invitations(chat_id, phone):
    token = _djz_2go_get_token(chat_id, phone)
    if not token:
        return None
    try:
        response = djezzy_request(
            "GET", f"https://apim.djezzy.dz/mobile-api/api/v1/services/mgm/invitations/{phone}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": UA},
            timeout=15
        )
        if response is not None and response.status_code == 200:
            data = response.json()
            return data.get("data", data) if isinstance(data, dict) else data
    except Exception as exc:
        logging.warning("تعذر جلب دعوات MGM: %s", exc)
    return None


def api_send_mgm_invitation(chat_id, sender, receiver):
    token = _djz_2go_get_token(chat_id, sender)
    if not token:
        return False, "انتهت الجلسة، أعد التحقق من ملكية الرقم"
    try:
        response = djezzy_request(
            "POST", f"https://apim.djezzy.dz/mobile-api/api/v1/services/mgm/send-invitation/{sender}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                     "Content-Type": "application/json", "User-Agent": UA},
            json={"msisdnReciever": receiver}, timeout=15
        )
        if response is not None and response.status_code in (200, 201):
            return True, "تم إرسال الدعوة بنجاح"
        try:
            body = response.json() if response is not None else {}
            message = body.get("message", {})
            if isinstance(message, dict):
                message = message.get("ar") or message.get("en") or ""
            if message:
                return False, str(message)
        except Exception:
            pass
        return False, f"تعذر إرسال الدعوة (HTTP {getattr(response, 'status_code', '—')})"
    except Exception as exc:
        logging.warning("تعذر إرسال دعوة MGM: %s", exc)
        return False, "خطأ في الاتصال"


def api_delete_pending_invitations(chat_id, phone, pending_ids):
    token = _djz_2go_get_token(chat_id, phone)
    if not token or not pending_ids:
        return 0
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/services/mgm/delete-invitation/{phone}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "Content-Type": "application/json", "User-Agent": UA}
    removed = 0
    for invitation_id in pending_ids:
        if invitation_id is None:
            continue
        try:
            response = djezzy_request("POST", url, headers=headers,
                                      json={"invitationId": invitation_id}, timeout=12)
            if response is not None and response.status_code in (200, 201, 204, 404):
                removed += 1
        except Exception:
            continue
    return removed


def api_activate_mgm_reward(chat_id, phone, package_code):
    token = _djz_2go_get_token(chat_id, phone)
    if not token:
        return "ERROR"
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/services/mgm/activate-reward/{phone}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "Content-Type": "application/json", "User-Agent": UA}
    try:
        response = djezzy_request("POST", url, headers=headers,
                                  json={"packageCode": package_code}, timeout=15)
        if response is not None and response.status_code in (200, 201):
            return "SUCCESS"
        if response is not None and response.status_code == 404:
            try:
                body = response.json()
                message = body.get("message", "")
                if isinstance(message, dict):
                    message = message.get("ar") or message.get("en") or ""
                if "Eligibility not found" in str(message) or "لا وجود للمكافأة" in str(message):
                    return "REWARD_NOT_EXIST"
            except Exception:
                pass
            return "ALREADY_CLAIMED"
    except Exception as exc:
        logging.warning("تعذر تفعيل مكافأة الدعوات: %s", exc)
    return "ERROR"


def api_try_mgm_bonus(chat_id, phone):
    first = api_activate_mgm_reward(chat_id, phone, "MGMBONUS1Go")
    if first == "SUCCESS":
        return "SUCCESS_1GO"
    if first == "ALREADY_CLAIMED":
        return "ALREADY_CLAIMED"
    if first == "REWARD_NOT_EXIST":
        second = api_activate_mgm_reward(chat_id, phone, "MGMBONUS500Mo")
        if second == "SUCCESS":
            return "SUCCESS_500MO"
        if second == "ALREADY_CLAIMED":
            return "ALREADY_CLAIMED"
        return "REWARD_NOT_EXIST"
    return "ERROR"


def djz_mgm_invite_start(chat_id, message_id=None):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return ask_for_number(chat_id, message_id=message_id)
    phone = info["intl"]
    if not get_verified(chat_id, phone):
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
    bonus = api_try_mgm_bonus(chat_id, phone)
    if bonus == "SUCCESS_1GO":
        return edit_or_send(chat_id, message_id, "🎉 تم استلام مكافأة الدعوات: 1GB!",
                             reply_markup=create_main_keyboard(chat_id))
    if bonus == "SUCCESS_500MO":
        return edit_or_send(chat_id, message_id, "🎉 تم استلام مكافأة الدعوات: 500MB!",
                             reply_markup=create_main_keyboard(chat_id))
    if bonus == "ALREADY_CLAIMED":
        return edit_or_send(chat_id, message_id, "ℹ️ تمت المطالبة بمكافأة الدعوات سابقاً.",
                             reply_markup=create_main_keyboard(chat_id))
    data = api_fetch_mgm_invitations(chat_id, phone)
    if not isinstance(data, dict):
        return edit_or_send(chat_id, message_id, "⚠️ تعذر جلب حالة الدعوات من جيزي. حاول لاحقاً.",
                            reply_markup=create_main_keyboard(chat_id))
    campaign = data.get("campaign") or {}
    invitations = data.get("invitations") or []
    max_inv = int(campaign.get("maxInvitation") or 5)
    completed = sum(1 for item in invitations if isinstance(item, dict) and item.get("status") == "DONE")
    pending = [item.get("id") for item in invitations
               if isinstance(item, dict) and item.get("status") == "PENDING" and item.get("id") is not None]
    if pending:
        api_delete_pending_invitations(chat_id, phone, pending)
    if completed >= max_inv:
        return edit_or_send(chat_id, message_id, f"🎁 وصلت إلى الحد الأقصى للدعوات ({max_inv}).",
                            reply_markup=create_main_keyboard(chat_id))
    user_data[chat_id] = {"step": "mgm_invite_phone", "phone": phone, "remaining": max_inv - completed}
    return edit_or_send(
        chat_id, message_id,
        f"🎁 <b>دعوة صديق عبر جيزي</b>\n\n"
        f"الدعوات المكتملة: {completed}/{max_inv}\n"
        f"المتبقي: {max_inv - completed}\n\n"
        "أرسل رقم جيزي لصديقك بصيغة 07XXXXXXXX:",
        reply_markup=create_cancel_keyboard(), parse_mode="HTML"
    )


def djz_mgm_invite_send(chat_id, text):
    state = user_data.get(chat_id) or {}
    if state.get("step") != "mgm_invite_phone":
        return
    receiver_info = parse_phone(text)
    if not receiver_info or receiver_info.get("operator") != "djezzy":
        return bot.send_message(chat_id, "⚠️ أرسل رقم جيزي صحيحاً بصيغة 07XXXXXXXX.")
    sender = state.get("phone")
    receiver = receiver_info.get("intl")
    if sender == receiver:
        return bot.send_message(chat_id, "⚠️ لا يمكنك دعوة رقمك نفسه.")
    user_data.pop(chat_id, None)
    ok, message = api_send_mgm_invitation(chat_id, sender, receiver)
    if ok:
        bot.send_message(chat_id, f"✅ {html.escape(message)}\nالرقم المدعو: <code>{html.escape(mask_msisdn(receiver))}</code>",
                         parse_mode="HTML", reply_markup=create_main_keyboard(chat_id))
    else:
        bot.send_message(chat_id, f"❌ {html.escape(message)}",
                         parse_mode="HTML", reply_markup=create_main_keyboard(chat_id))


def show_djz_account_card(chat_id, message_id=None):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return edit_or_send(chat_id, message_id, "⚠️ بطاقة الحساب متاحة لأرقام جيزي فقط.")
    phone = info.get("intl")
    token = _djz_2go_get_token(chat_id, phone)
    if not token:
        return edit_or_send(chat_id, message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
    balance = djz_get_balance(phone, token)
    subs = djz_get_subscriptions(phone, token)
    try:
        chat = bot.get_chat(chat_id)
        name = getattr(chat, "first_name", None) or "مستخدم"
        username = getattr(chat, "username", None)
    except Exception:
        name, username = "مستخدم", None
    lines = [
        "🪪 <b>بطاقة الحساب</b>",
        f"👤 الاسم: {html.escape(str(name))}",
        f"🔗 الحساب: {('@' + html.escape(username)) if username else 'غير محدد'}",
        f"📱 الرقم: <code>{html.escape(mask_msisdn(phone))}</code>",
        f"📶 نوع الشريحة: {html.escape(str(balance.get('sim_type', 'غير معروف')))}",
        f"💰 الرصيد: <b>{balance.get('main_balance', 'غير معروف')} دج</b>" if balance.get("success") else "💰 الرصيد: غير متاح حالياً",
        "",
        "📦 <b>المنتجات والخدمات المرتبطة</b>",
    ]
    if subs.get("success") and subs.get("subscriptions"):
        for product in subs["subscriptions"][:8]:
            lines.append("• " + html.escape(str(product.get("name", "باقة"))))
    elif balance.get("success") and balance.get("internet_packs"):
        for product in balance["internet_packs"][:8]:
            lines.append("• " + html.escape(str(product.get("name", "باقة"))))
    else:
        lines.append("لا توجد تفاصيل متاحة حالياً.")
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("🔄 تحديث البطاقة", callback_data="djz_account_card"))
    markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return edit_or_send(chat_id, message_id, "\n".join(lines), reply_markup=markup, parse_mode="HTML")


def create_main_keyboard(chat_id):
    """القائمة الرئيسية: تعرض 6Go و2Go طوال أيام الأسبوع."""
    markup = InlineKeyboardMarkup(row_width=2)

    # كل زر في سطر مستقل: 2Go أولاً ثم 6Go.
    markup.row(InlineKeyboardButton("🎁 تفعيل 2Go", callback_data="djz_offer_2go", style="success"))
    markup.row(InlineKeyboardButton("🎁 تفعيل 6Go", callback_data="start_walk6", style="danger"))

    # زر الدعوات وزر تفعيل 70DA في السطر نفسه.
    # بقية أزرار القائمة، مع الحفاظ على callbacks والروابط الأصلية.
    buttons = [
        InlineKeyboardButton("🎁 دعوات جيزي", callback_data="djz_mgm_invite", style="success"),
        InlineKeyboardButton("🎉 70DA = 4Go", callback_data="djz_buy:1", style="success"),
        InlineKeyboardButton("🌐 العروض المدفوعة", callback_data="djz_offers_menu"),
        InlineKeyboardButton("💎 فئات الباقات", callback_data="djz_paid_categories"),
        InlineKeyboardButton("احالة الأصدقاء 🥷🏻🌷", callback_data="invite_info"),
        InlineKeyboardButton("💬 الدعم الفني", callback_data="support_open"),
        InlineKeyboardButton("📢 قناة البوت", url=CHANNEL_URL),
    ]

    # زر عدد المستخدمين للعرض فقط؛ الضغط عليه لا يغيّر الشاشة.
    with users_lock:
        total_users = len(users_db)
    if chat_id in ADMIN_IDS:
        buttons.append(InlineKeyboardButton("⚙️ لوحة التحكم", callback_data="admin_panel_button"))

    buttons.append(InlineKeyboardButton(
        f"👥 عدد مستخدمي البوت: {total_users}", callback_data="user_count_static"
    ))

    for index in range(0, len(buttons), 2):
        markup.row(*buttons[index:index + 2])

    return markup













def create_ooredoo_keyboard(chat_id):
    """قائمة أوريدو والهدية اليومية وصناديق Power Snake وعرض Daily 30."""
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("🎁 الهدية اليومية", callback_data="menu_daily_gift"),
               InlineKeyboardButton("🐍 Power Snake", callback_data="oo_snake_boxes"))
    markup.row(InlineKeyboardButton("💎 عرض 30 دج | 200MB + Facebook", callback_data="oo_daily30_view", style="primary"))
    markup.row(InlineKeyboardButton("📱 تغيير الرقم", callback_data="change_number"))
    markup.row(InlineKeyboardButton("إحالة الأصدقاء 🥷🏻🌷", callback_data="invite_info"),
               InlineKeyboardButton("💬 الدعم الفني", callback_data="support_open"))
    markup.row(InlineKeyboardButton("📢 قناة البوت", url=CHANNEL_URL))
    if chat_id in ADMIN_IDS:
        markup.row(InlineKeyboardButton("⚙️ لوحة التحكم", callback_data="admin_panel_button"))
    return markup


def is_auto_gift(chat_id):
    user = ooredoo_get_user(chat_id)
    return bool(user and user.get("auto_gift"))


def daily_gift_text(chat_id):
    on = is_auto_gift(chat_id)
    status = "🟢 مفعّل" if on else "🔴 غير مفعّل"
    return (
        "🎁 الهدية اليومية\n\n"
        "تحصل كل يوم على هدية مجانية من أوريدو بضغطة واحدة.\n\n"
        "📌 طلب الهدية اليومية:\n"
        "اضغط الزر لاستلام هديتك الآن (مرة واحدة كل 24 ساعة).\n\n"
        "🤖 الحصول التلقائي:\n"
        "عند تفعيله يطلب البوت الهدية نيابةً عنك كل يوم تلقائياً، "
        "فلا تحتاج للدخول يومياً، وسيرسل لك نتيجة كل عملية.\n\n"
        f"⏰ وقت الحصول التلقائي: كل يوم الساعة {get_auto_gift_time()} (بتوقيت الجزائر)\n\n"
        f"الحصول التلقائي الآن: {status}"
    )


def create_daily_gift_keyboard(chat_id):
    """زر الطلب + زر الحصول التلقائي (أخضر 'مفعّل' / أحمر 'غير مفعّل')."""
    markup = InlineKeyboardMarkup(row_width=1)
    markup.row(InlineKeyboardButton("🎁 طلب الهدية اليومية", callback_data="daily_gift_claim", style="primary"))
    if is_auto_gift(chat_id):
        markup.row(InlineKeyboardButton("🟢 الحصول التلقائي: مفعّل", callback_data="daily_gift_toggle", style="success"))
    else:
        markup.row(InlineKeyboardButton("🔴 الحصول التلقائي: غير مفعّل", callback_data="daily_gift_toggle", style="danger"))
    markup.row(InlineKeyboardButton("🔙 رجوع للرئيسية", callback_data="back_to_main", style="primary"))
    return markup


VERIFY_MSG = (
    "الرقم لا يتطابق مع الحساب 👤❌\n"
    "يرجى التحقق من ملكية الرقم لإكمال العملية ✅"
)


def create_cancel_keyboard():
    """زر إلغاء العملية (يظهر مع طلب رمز التحقق)."""
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("❌ إلغاء العملية", callback_data="cancel_registration"))
    return markup


def create_verify_keyboard():
    """أزرار شاشة التحقق من الملكية."""
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(
        InlineKeyboardButton("✅ التحقق من الملكية", callback_data="verify_ownership"),
        InlineKeyboardButton("❌ إلغاء", callback_data="cancel_registration")
    )
    return markup


def create_session_renew_keyboard():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("🔐 تجديد الجلسة وإرسال رمز SMS", callback_data="djz_2go_renew_session"))
    markup.add(InlineKeyboardButton("🏠 رجوع للقائمة", callback_data="back_to_main"))
    return markup


def djz_2go_request_session_renewal(chat_id, message_id=None):
    """إرسال OTP لتجديد جلسة جيزي فقط، دون تفعيل أي عرض."""
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy" or not info.get("intl"):
        return edit_or_send(chat_id, message_id, "⚠️ أرسل رقم جيزي أولاً ثم اطلب تجديد الجلسة.")
    phone = info["intl"]
    user_data[chat_id] = {"step": "djezzy_session_renew_sending", "phone": phone}
    msg = edit_or_send(chat_id, message_id, f"📤 جاري إرسال رمز تجديد الجلسة إلى {info.get('local', phone)}...")
    mid = getattr(msg, "message_id", None) or message_id
    if request_otp_djezzy(phone):
        user_data[chat_id] = {"step": "djezzy_otp", "offer": "walk2", "phone": phone,
                              "registration_only": True, "session_renewal": True}
        return edit_or_send(chat_id, mid,
            "📩 تم إرسال رمز التحقق عبر SMS. أرسل الرمز هنا لتجديد جلستك.\n\nلن يتم تفعيل أي هدية أثناء هذه العملية.",
            reply_markup=create_cancel_keyboard())
    user_data.pop(chat_id, None)
    return edit_or_send(chat_id, mid, "❌ تعذر إرسال رمز التحقق حالياً. حاول مرة أخرى بعد قليل.",
                        reply_markup=create_session_renew_keyboard())


def add_channel_row(markup):
    """يضيف زر القناة كصف أخير في أي لوحة أزرار."""
    markup.row(InlineKeyboardButton("📢 قناة البوت", url=CHANNEL_URL))
    return markup


def channel_keyboard():
    return add_channel_row(InlineKeyboardMarkup())




def create_subscription_keyboard(not_subscribed):
    """لوحة الاشتراك في القنوات."""
    markup = InlineKeyboardMarkup(row_width=1)
    for channel in not_subscribed:
        channel_data = channel['data']
        channel_title = channel_data.get('title', channel_data.get('username', 'قناة'))
        link = item_link(channel_data)
        if link:
            icon = "🗳" if channel.get('type') == 'vote' else "📢"
            markup.row(InlineKeyboardButton(f"{icon} {channel_title}", url=link))

    # قنوات روابط الدعوة (للعرض فقط، لا يمكن التحقق منها)
    shown = {item_link(c['data']) for c in not_subscribed}
    for ch in load_channels():
        if isinstance(ch, dict) and ch.get('is_invite_link'):
            link = item_link(ch)
            if link and link not in shown:
                markup.row(InlineKeyboardButton(f"📢 {ch.get('title', 'قناة')}", url=link))

    markup.row(InlineKeyboardButton("✅ تم الاشتراك والبدء", callback_data="check_subscription"))
    return markup


def split_pending(not_subscribed):
    """يفصل المطلوب إلى (قنوات/مجموعات الاشتراك الإجباري، التصويتات)."""
    channels = [x for x in not_subscribed if x.get('type') != 'vote']
    votes = [x for x in not_subscribed if x.get('type') == 'vote']
    return channels, votes


def vote_prompt_text(votes):
    """رسالة التصويت (الرسالة الثانية) بخط عريض كاملة."""
    lines = ["مهلا ⛔", ""]
    for v in votes:
        word = html.escape(str(v['data'].get('word', '')), quote=False)
        lines.append(f"يجب عليك الدخول والتصويت على المنشور بكلمة {word} ✅")
        if vote_requires_reply(v['data']):
            lines.append("اكتب الكلمة في المجموعة كرد (Reply) على المنشور ↩️")
    lines.append("لو لم تدخل الى القناة لا يهم المهم التصويت ❗")
    return "<b>" + "\n".join(lines) + "</b>"


def vote_keyboard(votes):
    markup = InlineKeyboardMarkup(row_width=1)
    for x in votes:
        link = item_link(x['data'])
        if link:
            markup.row(InlineKeyboardButton(f"🗳 {x['data'].get('title', 'تصويت')}", url=link))
    markup.row(InlineKeyboardButton("✅ تم التصويت والبدء", callback_data="check_subscription"))
    return markup


def is_vote_prompt_message(message):
    return (getattr(message, 'text', None) or "").startswith("مهلا")


def send_sub_prompt(chat_id, not_subscribed, message_id=None):
    """المرحلة 1: قنوات/مجموعات الاشتراك الإجباري. المرحلة 2 (بعد اكتمالها): أزرار التصويت في رسالة ثانية."""
    channels, votes = split_pending(not_subscribed)
    if channels:
        text, markup, extra = SUB_REQUIRED_MSG, create_subscription_keyboard(channels), {}
    else:
        text, markup, extra = vote_prompt_text(votes), vote_keyboard(votes), {'parse_mode': 'HTML'}
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, **extra)
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True, **extra)


def require_subscription(chat_id):
    """True إذا كان المستخدم مشتركاً، وإلا يرسل له رسالة الاشتراك ويرجع False."""
    try:
        subscribed, not_subscribed = check_subscription(chat_id)
    except Exception as e:
        logging.error(f"خطأ في التحقق من الاشتراك: {e}")
        return True
    if not_subscribed:
        try:
            send_sub_prompt(chat_id, not_subscribed)
        except Exception as e:
            if "blocked" in str(e).lower():
                logging.info(f"المستخدم {chat_id} قام بحظر البوت")
            else:
                logging.error(f"خطأ في إرسال رسالة الاشتراك: {e}")
        return False
    # وضع الصيانة: الاشتراك والتصويتات يبقيان إجباريين، وبعد اجتيازهما تظهر رسالة الصيانة (المشرف مستثنى)
    if is_maintenance() and chat_id not in ADMIN_IDS:
        send_maintenance(chat_id)
        return False
    return True



# ==========================================
#   ميزات إضافية: الدعم، الدعوات، التذكيرات
# ==========================================

def feature_db():
    conn = sqlite3.connect(FEATURES_DB, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_features_db():
    """قاعدة SQLite للميزات الجديدة دون المساس بملفات JSON القديمة."""
    with feature_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS support_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT DEFAULT '',
            content_type TEXT NOT NULL,
            content_text TEXT DEFAULT '',
            file_id TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            admin_reply TEXT DEFAULT ''
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inviter_id INTEGER NOT NULL,
            invitee_id INTEGER NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            reward_status TEXT NOT NULL DEFAULT 'pending'
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS offer_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            phone TEXT NOT NULL,
            offer_key TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            sent INTEGER NOT NULL DEFAULT 0
        )""")
        conn.commit()


def add_offer_reminder(user_id, phone, offer_key):
    """ينشئ تذكيراً بعد نجاح العرض وفق المدة المعتمدة لكل باقة."""
    seconds = {
        "walk1": 86400,
        "walk2": 7 * 86400,
        "walk6": 86400,
        "shake6": 86400,
    }.get(offer_key)
    if not seconds:
        return False
    remind_at = (datetime.now() + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    with feature_db() as conn:
        conn.execute("DELETE FROM offer_reminders WHERE user_id=? AND phone=? AND offer_key=? AND sent=0",
                     (int(user_id), str(phone), str(offer_key)))
        conn.execute("INSERT INTO offer_reminders(user_id,phone,offer_key,remind_at,sent) VALUES(?,?,?,?,0)",
                     (int(user_id), str(phone), str(offer_key), remind_at))
        conn.commit()
    return True


def reminder_loop():
    offer_names = {
        "walk1": "1GB",
        "walk2": "2 Go الأسبوعية",
        "walk6": "6 Go",
        "shake6": "6GB Shake",
    }
    while True:
        try:
            now = datetime.now().isoformat(timespec="seconds")
            with feature_db() as conn:
                due = conn.execute("SELECT id,user_id,phone,offer_key FROM offer_reminders WHERE sent=0 AND remind_at<=?",
                                   (now,)).fetchall()
            for item in due:
                offer_name = offer_names.get(item["offer_key"], "العرض")
                try:
                    bot.send_message(item["user_id"],
                        f"🔔 تذكير: أصبح بإمكانك إعادة التحقق من توفر عرض {offer_name} للرقم {mask_msisdn(item['phone'])}.\n"
                        "اضغط على العرض من القائمة؛ التوفر النهائي يحدده نظام جيزي.")
                except Exception as exc:
                    logging.warning("تعذر إرسال تذكير العرض للمستخدم %s: %s", item["user_id"], exc)
                with feature_db() as conn:
                    conn.execute("UPDATE offer_reminders SET sent=1 WHERE id=?", (item["id"],))
                    conn.commit()
        except Exception as exc:
            logging.error("خطأ في reminder_loop: %s", exc)
        time.sleep(60)


def register_referral(inviter_id, invitee_id):
    inviter_id, invitee_id = int(inviter_id), int(invitee_id)
    if inviter_id == invitee_id:
        return False
    with feature_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM referrals WHERE inviter_id=?", (inviter_id,)).fetchone()[0]
        if count >= 50:
            return False
        try:
            conn.execute("INSERT INTO referrals(inviter_id,invitee_id,created_at) VALUES(?,?,?)",
                         (inviter_id, invitee_id, datetime.now().isoformat(timespec="seconds")))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False


def referral_count(user_id):
    with feature_db() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM referrals WHERE inviter_id=?", (int(user_id),)).fetchone()[0])


def referral_message(user_id):
    try:
        username = bot.get_me().username or BOT_USERNAME
    except Exception:
        username = BOT_USERNAME
    count = referral_count(user_id)
    link = f"https://t.me/{username}?start=ref_{user_id}"
    status = "🎉 وصلت إلى 50 دعوة مسجلة؛ ستتم مراجعتها والتحقق منها." if count >= 50 else f"باقي لك {50-count} دعوة للوصول إلى الحد الأقصى."
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("📤 مشاركة رابط الدعوة", url=f"https://t.me/share/url?url={urllib.parse.quote(link)}"))
    markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return (f"🎁 <b>نظام الدعوات</b>\n\nرابطك الخاص:\n<code>{html.escape(link)}</code>\n\n"
            f"الدعوات المسجلة: <b>{count}/50</b>\n{status}\n\n"
            "📌 ملاحظة: عند تسجيل إحالة صديقك في البوت، لن تحصل على إنترنت حتى تصل إلى 50 دعوة لصديق متأكد منها. بعد ذلك سنراجع دعواتك ونتحقق منها، وعند التأكد من صحتها سنرسل لك باقة إنترنت أسبوعية أو يومية مجانية 📌🙏🏻"), markup


def create_support_ticket(message):
    user = message.from_user
    content_type = getattr(message, "content_type", "text") or "text"
    content_text = (message.text or message.caption or "").strip()
    file_id = ""
    if content_type == "photo" and message.photo:
        file_id = message.photo[-1].file_id
    elif content_type == "document" and message.document:
        file_id = message.document.file_id
    with feature_db() as conn:
        cur = conn.execute("INSERT INTO support_tickets(user_id,username,content_type,content_text,file_id,status,created_at) VALUES(?,?,?,?,?,'open',?)",
            (user.id, user.username or "", content_type, content_text, file_id, datetime.now().isoformat(timespec="seconds")))
        ticket_id = cur.lastrowid
        conn.commit()
    return ticket_id


def open_support_tickets(limit=12):
    with feature_db() as conn:
        return conn.execute("SELECT * FROM support_tickets WHERE status IN ('open','replied') ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()


def get_support_ticket(ticket_id):
    with feature_db() as conn:
        return conn.execute("SELECT * FROM support_tickets WHERE id=?", (int(ticket_id),)).fetchone()


def finish_support_ticket(ticket_id, status="closed", reply=""):
    with feature_db() as conn:
        conn.execute("UPDATE support_tickets SET status=?,admin_reply=? WHERE id=?",
                     (status, reply, int(ticket_id)))
        conn.commit()


def support_ticket_keyboard(ticket_id):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("✉️ الرد على البلاغ", callback_data=f"support_reply_{ticket_id}"),
               InlineKeyboardButton("✅ إغلاق البلاغ", callback_data=f"support_close_{ticket_id}"))
    return markup


def support_tickets_menu():
    rows = open_support_tickets()
    markup = InlineKeyboardMarkup(row_width=1)
    for row in rows:
        label = f"#{row['id']} • {row['user_id']} • {row['status']}"
        markup.row(InlineKeyboardButton(label[:60], callback_data=f"support_view_{row['id']}"))
    markup.row(InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="back_to_admin"))
    if not rows:
        return "📨 لا توجد بلاغات مفتوحة حالياً.", markup
    return "📨 <b>البلاغات المفتوحة</b>\nاختر بلاغاً لعرضه والرد عليه:", markup


def admin_referrals_text():
    with feature_db() as conn:
        rows = conn.execute("SELECT inviter_id,COUNT(*) AS total FROM referrals GROUP BY inviter_id ORDER BY total DESC LIMIT 20").fetchall()
    if not rows:
        return "🎁 لا توجد دعوات مسجلة حالياً."
    return "🎁 <b>إحصائيات الدعوات</b>\n\n" + "\n".join(
        f"• <code>{r['inviter_id']}</code>: {r['total']}/5" for r in rows)


def admin_users_menu():
    users = sorted(users_db.values(), key=lambda x: x.get('last_seen', ''), reverse=True)[:20]
    markup = InlineKeyboardMarkup(row_width=1)
    lines = ["👥 <b>آخر المستخدمين</b>"]
    for u in users:
        uid = int(u.get('id', 0))
        blocked = bool(u.get('blocked'))
        state = "محظور" if blocked else "نشط"
        name = html.escape(str(u.get('first_name') or 'مستخدم'))[:24]
        lines.append(f"\n{name} — <code>{uid}</code> — {state}")
        if blocked:
            markup.row(InlineKeyboardButton(f"🔓 فك حظر {uid}", callback_data=f"user_unblock_{uid}"))
        else:
            markup.row(InlineKeyboardButton(f"🚫 حظر {uid}", callback_data=f"user_block_{uid}"))
    markup.row(InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="back_to_admin"))
    return "\n".join(lines), markup


def set_user_blocked(uid, blocked=True):
    with users_lock:
        user = users_db.get(str(uid))
        if not user:
            return False
        user['blocked'] = bool(blocked)
        _save_users_locked()
    return True


def is_user_blocked(uid):
    with users_lock:
        return bool((users_db.get(str(uid)) or {}).get('blocked'))



# ==========================================
#       إدارة البروكسيات من لوحة الأدمن
# ==========================================
ADMIN_PROXIES_FILE = "admin_proxies.json"

def load_admin_proxies():
    try:
        with open(ADMIN_PROXIES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []

def save_admin_proxies(items):
    tmp = ADMIN_PROXIES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ADMIN_PROXIES_FILE)

def normalize_admin_proxy(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    candidate = raw if "://" in raw else "http://" + raw
    try:
        parsed = urllib.parse.urlsplit(candidate)
        if parsed.scheme not in ("http", "https", "socks5", "socks5h") or not parsed.hostname or not parsed.port:
            return None
        return candidate
    except Exception:
        return None

def proxy_expiry_label(item):
    value = item.get("expires_at")
    if not value:
        return "غير محددة"
    try:
        end = datetime.fromisoformat(value)
        seconds = int((end - datetime.now()).total_seconds())
        if seconds <= 0:
            return "منتهية"
        days, rem = divmod(seconds, 86400)
        hours, rem = divmod(rem, 3600)
        minutes = rem // 60
        return f"{days} يوم، {hours} ساعة، {minutes} دقيقة"
    except Exception:
        return "تاريخ غير صالح"

def proxy_admin_menu():
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("➕ إضافة بروكسي", callback_data="admin_proxy_add"))
    markup.row(InlineKeyboardButton("📋 البروكسيات والصلاحية", callback_data="admin_proxy_list"))
    markup.row(InlineKeyboardButton("🟢 فحص البروكسيات", callback_data="admin_proxy_check_all"))
    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
    return markup

def proxy_admin_list_text():
    items = load_admin_proxies()
    if not items:
        return "📋 لا توجد بروكسيات مضافة حالياً."
    out = ["📋 <b>قائمة البروكسيات</b>"]
    for i, item in enumerate(items, 1):
        status = item.get("status", "لم يُفحص")
        out.append(
            f"\n{i}. <code>{html.escape(item.get('host', 'غير معروف'))}</code>"
            f"\n   الحالة: {html.escape(status)}"
            f"\n   الصلاحية المتبقية: {html.escape(proxy_expiry_label(item))}"
        )
    return "\n".join(out)

def check_admin_proxy(proxy_url):
    # فحص اتصال عام فقط؛ لا يرسل بيانات حسابات أو طلبات خدمات.
    try:
        response = requests.get(
            "https://api.ipify.org",
            proxies={"http": proxy_url, "https": proxy_url},
            timeout=8,
        )
        return response.status_code == 200
    except Exception:
        return False


def comprehensive_proxy_diagnostic():
    """يفحص اتصال جميع البروكسيات المهيأة على وجهة عامة فقط، دون تنفيذ تفعيلات."""
    targets = []
    for index, raw in enumerate(PROXIES, 1):
        proxy_url = _health_proxy_url(raw)
        if proxy_url:
            targets.append((f"ثابت #{index}", proxy_url))
    try:
        for index, item in enumerate(load_admin_proxies(), 1):
            if isinstance(item, dict) and item.get("url"):
                targets.append((f"إضافي #{index}", item["url"]))
    except Exception as exc:
        logging.warning("تعذر تحميل قائمة البروكسيات الإضافية للتشخيص: %s", type(exc).__name__)

    # إزالة التكرار مع الحفاظ على أول تسمية، وعدم إظهار بيانات الدخول.
    unique = []
    seen = set()
    for label, url in targets:
        if url not in seen:
            seen.add(url)
            unique.append((label, url))

    if not unique:
        return "🌐 <b>فحص البروكسيات الشامل</b>\nلا توجد بروكسيات صالحة مهيأة حالياً."

    results = [None] * len(unique)
    def _test(item):
        label, url = item
        return label, check_admin_proxy(url)

    # اختبار متوازٍ لتقليل وقت الانتظار، مع مهلة اتصال مستقلة لكل بروكسي.
    with ThreadPoolExecutor(max_workers=min(10, len(unique))) as pool:
        futures = {pool.submit(_test, item): i for i, item in enumerate(unique)}
        for future, idx in list(futures.items()):
            try:
                results[idx] = future.result(timeout=12)
            except Exception:
                results[idx] = (unique[idx][0], False)

    alive = sum(1 for item in results if item and item[1])
    dead = len(results) - alive
    lines = [
        "🌐 <b>نتيجة فحص جميع البروكسيات</b>",
        f"📋 إجمالي البروكسيات الفريدة: {len(results)}",
        f"🟢 تستجيب للاتصال العام: {alive}",
        f"🔴 فشل اتصالها: {dead}",
        "",
    ]
    for label, ok in results:
        lines.append(f"{'🟢' if ok else '🔴'} {html.escape(label)}: {'متصل' if ok else 'تعذر الاتصال'}")
    lines += [
        "",
        "ℹ️ الاختبار يتحقق من الوصول إلى خدمة إنترنت عامة فقط، ولا يرسل طلبات تفعيل أو بيانات حسابات.",
        "⚠️ إذا فشل التفعيل بسبب رفض الخدمة أو صلاحية الحساب أو قيود المشغل، فهذا لا يعني أن البروكسي معطّل؛ لا ينبغي تبديل عناوين IP لتجاوز الرفض."
    ]
    return "\n".join(lines)


# ==========================================
#          دوال الأزرار - الأدمن
# ==========================================

def admin_network_control_text():
    counts = get_registered_operator_counts()
    djz_state = "🛠 تحت الصيانة" if is_operator_maintenance("djezzy") else "🟢 يعمل"
    oor_state = "🛠 تحت الصيانة" if is_operator_maintenance("ooredoo") else "🟢 يعمل"
    return (
        "📡 <b>إدارة شبكات الاتصالات</b>\n\n"
        f"🔴 <b>جيزي:</b> {counts['djezzy']} مستخدم مسجّل\n"
        f"الحالة: {djz_state}\n\n"
        f"🔴 <b>أوريدو:</b> {counts['ooredoo']} مستخدم مسجّل\n"
        f"الحالة: {oor_state}\n\n"
        "يمكنك إيقاف أي شبكة للصيانة دون التأثير على الشبكات الأخرى."
    )


def admin_network_control_menu():
    markup = InlineKeyboardMarkup(row_width=2)
    djz_label = "🔧 إيقاف جيزي" if not is_operator_maintenance("djezzy") else "▶️ تشغيل جيزي"
    oor_label = "🔧 إيقاف أوريدو" if not is_operator_maintenance("ooredoo") else "▶️ تشغيل أوريدو"
    markup.row(InlineKeyboardButton(djz_label, callback_data="admin_network_toggle_djezzy"))
    markup.row(InlineKeyboardButton(oor_label, callback_data="admin_network_toggle_ooredoo"))
    markup.row(InlineKeyboardButton("🔄 تحديث الإحصائيات", callback_data="admin_network_control"))
    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
    return markup



BOT_STARTED_AT = time.time()

# تنبيه تجديد الاستضافة بعد أربعة أيام من أول تشغيل محفوظ.
HOSTING_REMINDER_FILE = data_file("hosting_reminder.json")
HOSTING_REMINDER_SECONDS = 4 * 24 * 60 * 60
HOSTING_TIMER_LOCK = threading.Lock()


def _load_hosting_timer():
    try:
        with open(HOSTING_REMINDER_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict) and state.get("started_at"):
            return state
    except Exception:
        pass
    state = {"started_at": time.time(), "notified": False}
    _save_hosting_timer(state)
    return state


def _save_hosting_timer(state):
    tmp = HOSTING_REMINDER_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, HOSTING_REMINDER_FILE)


def hosting_reminder_loop():
    while True:
        try:
            with HOSTING_TIMER_LOCK:
                state = _load_hosting_timer()
                elapsed = max(0, time.time() - float(state.get("started_at", time.time())))
                if elapsed >= HOSTING_REMINDER_SECONDS and not state.get("notified"):
                    for admin_id in ADMIN_IDS:
                        try:
                            bot.send_message(
                                admin_id,
                                "⏰ تنبيه الاستضافة\\n\\n"
                                "مرّت 4 أيام على تشغيل البوت. تفقّد استضافتك وجدّدها إذا كان موعد التجديد قد حان.\\n"
                                "بعد التجديد أرسل الأمر /hosting_renewed لإعادة ضبط عدّاد التنبيه."
                            )
                        except Exception as notify_error:
                            logging.warning("تعذر إرسال تنبيه الاستضافة للمشرف %s: %s", admin_id, notify_error)
                    state["notified"] = True
                    state["notified_at"] = time.time()
                    _save_hosting_timer(state)
        except Exception as exc:
            logging.error("خطأ في مؤقت تنبيه الاستضافة: %s", exc, exc_info=True)
        time.sleep(60)


@bot.message_handler(commands=["hosting_renewed"])
def reset_hosting_reminder_command(message):
    if not message or message.chat.id not in ADMIN_IDS:
        return
    with HOSTING_TIMER_LOCK:
        _save_hosting_timer({"started_at": time.time(), "notified": False})
    bot.send_message(message.chat.id, "✅ تم إعادة ضبط عدّاد الاستضافة. سيصلك تنبيه جديد بعد 4 أيام من الآن.")




def _health_proxy_url(raw):
    """يبني عنوان اختبار من صيغة البروكسي الثابت دون إظهار بيانات الدخول."""
    parsed = parse_proxy(raw)
    if not parsed:
        return None
    host = parsed.get("host", "")
    auth = parsed.get("userpass", "")
    if auth:
        user, _, password = auth.partition(":")
        return "http://" + urllib.parse.quote(user, safe="") + ":" + urllib.parse.quote(password, safe="") + "@" + host
    return "http://" + host


def bot_health_report():
    """فحص تشخيصي للقراءة فقط: Telegram، الملفات، قواعد البيانات، والبروكسيات."""
    lines = ["🩺 <b>تقرير حالة ROF-BOT</b>", ""]
    issues = []

    # عمر العملية الحالية
    uptime = max(0, int(time.time() - BOT_STARTED_AT))
    days, rem = divmod(uptime, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    lines.append(f"⏱ <b>مدة تشغيل هذه العملية:</b> {days} يوم، {hours} س، {minutes} د، {seconds} ث")
    lines.append("🟢 <b>استجابة لوحة الأدمن:</b> تعمل (وصل طلب الفحص)")

    # اتصال Telegram والتحقق من هوية البوت
    try:
        me = bot.get_me()
        lines.append(f"🟢 <b>Telegram API:</b> متصل — @{html.escape(me.username or 'بدون اسم')}")
        try:
            webhook = bot.get_webhook_info()
            if getattr(webhook, "url", ""):
                lines.append("⚠️ <b>Webhook:</b> مضبوط؛ تأكد من توافقه مع طريقة التشغيل الحالية (Polling)")
                issues.append("Webhook مضبوط بالتزامن المحتمل مع Polling")
            else:
                lines.append("🟢 <b>Webhook:</b> غير مضبوط؛ مناسب لتشغيل Polling")
        except Exception as exc:
            lines.append(f"⚠️ <b>Webhook:</b> تعذر الفحص ({type(exc).__name__})")
    except Exception as exc:
        lines.append(f"🔴 <b>Telegram API:</b> فشل الاتصال ({type(exc).__name__})")
        issues.append("تعذر الاتصال بـ Telegram API")

    # إعدادات أساسية، دون عرض قيم حساسة
    lines.append("")
    lines.append("<b>⚙️ الإعدادات الأساسية</b>")
    lines.append(f"{'🟢' if bool(BOT_TOKEN) else '🔴'} رمز البوت: {'موجود' if BOT_TOKEN else 'مفقود'}")
    lines.append(f"{'🟢' if bool(CLIENT_ID) else '🔴'} إعداد Client ID لجيزي: {'موجود' if CLIENT_ID else 'مفقود'}")
    lines.append(f"{'🟢' if bool(CLIENT_SECRET) else '🔴'} إعداد Client Secret لجيزي: {'موجود' if CLIENT_SECRET else 'مفقود'}")
    if not CLIENT_ID or not CLIENT_SECRET:
        issues.append("إعدادات اعتماد جيزي ناقصة")
    lines.append(f"🛠 الصيانة العامة: {'مفعّلة' if is_maintenance() else 'متوقفة'}")
    lines.append(f"📡 صيانة جيزي: {'مفعّلة' if is_operator_maintenance('djezzy') else 'متوقفة'}")
    lines.append(f"📡 صيانة أوريدو: {'مفعّلة' if is_operator_maintenance('ooredoo') else 'متوقفة'}")

    # ملفات البيانات
    lines.append("")
    lines.append("<b>📁 ملفات البيانات</b>")
    required_files = [
        ("المستخدمون", USERS_FILE), ("الجلسات", SESSIONS_FILE),
        ("الإعدادات", SETTINGS_FILE), ("قنوات الاشتراك", CHANNELS_FILE),
        ("سجل التفعيلات", REGISTERED_NUMBERS_FILE),
    ]
    for label, path in required_files:
        exists = os.path.isfile(path)
        readable = exists and os.access(path, os.R_OK)
        writable = os.access(os.path.dirname(os.path.abspath(path)) or ".", os.W_OK)
        if readable and writable:
            state = "🟢 موجود وقابل للقراءة ومجلده قابل للكتابة"
        elif readable:
            state = "⚠️ موجود وقابل للقراءة لكن مجلده غير قابل للكتابة"
            issues.append(f"صلاحيات الكتابة غير متاحة لملف {label}")
        elif exists:
            state = "🔴 موجود لكن غير قابل للقراءة"
            issues.append(f"تعذر قراءة ملف {label}")
        else:
            state = "⚠️ غير موجود حالياً (قد يُنشأ تلقائياً عند التشغيل)"
        lines.append(f"{label}: {state}")

    # فحص قواعد SQLite المتاحة
    lines.append("")
    lines.append("<b>🗄 قواعد البيانات</b>")
    db_paths = [("قاعدة الميزات", FEATURES_DB), ("أعداد الحسابات الاجتماعية", SOCIAL_COUNTS_DB_FILE)]
    for label, db_path in db_paths:
        if not os.path.isfile(db_path):
            lines.append(f"⚠️ {label}: لم يُنشأ الملف بعد")
            continue
        try:
            with sqlite3.connect(db_path, timeout=3) as conn:
                result = conn.execute("PRAGMA quick_check").fetchone()
            ok = bool(result and result[0] == "ok")
            lines.append(f"{'🟢' if ok else '🔴'} {label}: {'سليمة' if ok else 'نتيجة الفحص: ' + str(result[0] if result else 'غير معروفة')}")
            if not ok:
                issues.append(f"فحص {label} لم يرجع OK")
        except Exception as exc:
            lines.append(f"🔴 {label}: خطأ ({type(exc).__name__})")
            issues.append(f"تعذر فتح {label}")

    # فحص البروكسيات الثابتة والمضافة. فحص اتصال عام فقط، ولا يعرض بياناتها السرية.
    lines.append("")
    lines.append("<b>🌐 حالة البروكسيات</b>")
    fixed = [x for x in PROXIES if parse_proxy(x)]
    admin_items = [x for x in load_admin_proxies() if isinstance(x, dict) and x.get("url")]
    lines.append(f"📌 بروكسيات ثابتة في الكود: {len(fixed)}")
    lines.append(f"➕ بروكسيات مضافة من لوحة الأدمن: {len(admin_items)}")
    tested = []
    # اختبار البروكسيات الثابتة حتى 5 لتجنب تعليق تقرير الحالة طويلاً.
    for idx, raw in enumerate(fixed[:5], 1):
        url = _health_proxy_url(raw)
        ok = check_admin_proxy(url) if url else False
        tested.append(ok)
        lines.append(f"{'🟢' if ok else '🔴'} ثابت #{idx}: {'يستجيب لاتصال الإنترنت العام' if ok else 'فشل اختبار الاتصال'}")
    if len(fixed) > 5:
        lines.append(f"ℹ️ لم يتم اختبار {len(fixed)-5} بروكسيات ثابتة في هذا التقرير لتجنب التأخير")
    if tested and not any(tested) and not admin_items:
        lines.append("⚠️ لا يوجد بروكسي ثابت اجتاز الفحص، ولا توجد بروكسيات إضافية؛ قد تحتاج إلى إضافة بروكسي.")
        issues.append("لا يوجد بروكسي اجتاز الفحص")
    elif tested and any(tested):
        lines.append("🟢 يوجد بروكسي ثابت واحد على الأقل يستجيب للفحص العام؛ هذا لا يضمن نجاح كل خدمات جيزي/أوريدو عبره.")
    elif not fixed and not admin_items:
        lines.append("⚠️ لا توجد بروكسيات مهيأة؛ أضف بروكسي إذا كانت الخدمة أو الشبكة تتطلبه.")
        issues.append("قائمة البروكسيات فارغة")
    if admin_items:
        lines.append("ℹ️ البروكسيات الإضافية لم تُفحص هنا؛ استخدم زر فحص البروكسيات في إدارة البروكسيات.")

    # أحدث أخطاء سجل التشغيل دون إظهار أي بيانات اعتماد محتملة
    lines.append("")
    lines.append("<b>🧾 سجل الأخطاء الأخير</b>")
    log_path = "djezzy_bot.log"
    recent_errors = []
    try:
        if os.path.isfile(log_path):
            with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-250:]
            recent_errors = [x.strip() for x in tail if "ERROR" in x or "CRITICAL" in x]
        if recent_errors:
            lines.append(f"⚠️ تم العثور على {len(recent_errors)} سطر خطأ/حرج ضمن آخر 250 سطراً.")
            for entry in recent_errors[-4:]:
                # لا نعرض السطر الخام لاحتمال احتوائه على بيانات اعتماد.
                match = re.search(r"-\s*(ERROR|CRITICAL)\s*-\s*(.*)", entry)
                summary = match.group(2) if match else "خطأ مسجل"
                summary = re.sub(r"\d{8,}:\w{20,}", "[TOKEN مخفي]", summary)
                summary = re.sub(r"(?i)(password|passwd|secret|token)=?\s*[^\s,;]+", r"=[مخفي]", summary)
                lines.append("• " + html.escape(summary[:150]))
            issues.append(f"يوجد {len(recent_errors)} سطر خطأ حديث في السجل")
        else:
            lines.append("🟢 لا توجد أسطر ERROR/CRITICAL في آخر 250 سطراً من السجل.")
    except Exception as exc:
        lines.append(f"⚠️ تعذر قراءة سجل الأخطاء ({type(exc).__name__})")

    lines.append("")
    if issues:
        lines.append(f"<b>⚠️ ملاحظات تحتاج مراجعة: {len(issues)}</b>")
        for item in issues[:8]:
            lines.append("• " + html.escape(item))
    else:
        lines.append("🟢 <b>لم يرصد الفحص مشاكل واضحة في العناصر التي أمكن اختبارها.</b>")
    lines.append("\n<i>ملاحظة: هذا فحص تشخيصي لحظي؛ لا يستطيع ضمان نجاح كل عمليات التفعيل أو مراقبة استقرار الاستضافة بعد انتهاء الفحص.</i>")
    return "\n".join(lines)


def admin_panel():
    """لوحة إدارة ROF-BOT: تنظيم كامل للأقسام مع الحفاظ على مسارات الإدارة الحالية."""
    markup = InlineKeyboardMarkup(row_width=2)

    # إنشاء روليت RAOUF
    markup.row(InlineKeyboardButton("🎡 إنشاء روليت RAOUF", callback_data="admin_create_roulette"))

    # الإحصائيات والمستخدمون
    markup.row(
        InlineKeyboardButton("📊 الإحصائيات", callback_data="admin_stats"),
        InlineKeyboardButton("👥 إدارة المستخدمين", callback_data="admin_users_list")
    )
    markup.row(InlineKeyboardButton("🩺 حالة عمل البوت والأخطاء", callback_data="admin_bot_health"))
    markup.row(InlineKeyboardButton("📡 إدارة جيزي وأوريدو والصيانة", callback_data="admin_network_control"))
    markup.row(
        InlineKeyboardButton("📢 إذاعة جماعية", callback_data="admin_broadcast"),
        InlineKeyboardButton("📨 بلاغات الدعم", callback_data="admin_support_tickets")
    )

    # إضافة مشرفين جدد (التحقق من صلاحية المالك يتم عند الضغط).
    markup.row(InlineKeyboardButton("➕ إضافة أدمن بوت", callback_data="admin_add_admin"))

    # إعدادات المجتمع
    markup.row(InlineKeyboardButton("📡 قنوات الاشتراك", callback_data="admin_channels_menu"))
    markup.row(InlineKeyboardButton("🎁 إحصائيات الدعوات", callback_data="admin_referrals"))

    # الشبكة والإعدادات التشغيلية
    markup.row(InlineKeyboardButton("🌐 إدارة البروكسيات", callback_data="admin_proxy_menu"))
    markup.row(
        InlineKeyboardButton(f"🔢 حد التفعيل: {get_max_activations()}", callback_data="admin_max_activations"),
        InlineKeyboardButton(f"⏰ الهدية التلقائية: {get_auto_gift_time()}", callback_data="admin_gift_time")
    )
    maintenance_label = "🛠 الصيانة: مفعّلة" if is_maintenance() else "🛠 الصيانة: متوقفة"
    markup.row(InlineKeyboardButton(maintenance_label, callback_data="admin_maintenance_toggle"))

    # النسخ الاحتياطي والجلسات
    markup.row(
        InlineKeyboardButton("📤 تصدير المستخدمين", callback_data="admin_export_users"),
        InlineKeyboardButton("📥 استيراد مستخدمين", callback_data="admin_add_users")
    )
    markup.row(InlineKeyboardButton("🧹 مسح الجلسات المحفوظة", callback_data="admin_clear_tokens"))
    markup.row(InlineKeyboardButton("🔙 العودة إلى واجهة البوت", callback_data="back_to_main"))
    return markup




def admin_cancel_keyboard():
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("❌ إلغاء", callback_data="admin_cancel_action"))
    return markup

def channels_menu():
    """قائمة إدارة القنوات"""
    markup = InlineKeyboardMarkup(row_width=1)
    markup.row(InlineKeyboardButton("➕ إضافة قناة إضافية", callback_data="add_channel"))
    markup.row(InlineKeyboardButton("🗑️ حذف قناة", callback_data="delete_channel_menu"))
    markup.row(InlineKeyboardButton("📋 عرض القنوات", callback_data="show_channels_list"))
    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
    return markup


def delete_channel_menu():
    """قائمة حذف القنوات"""
    markup = InlineKeyboardMarkup(row_width=1)
    channels = load_channels()
    if channels:
        for i, channel in enumerate(channels):
            if isinstance(channel, dict):
                channel_name = channel.get('title', channel.get('username', 'قناة'))
                if channel.get('is_default'):
                    markup.row(InlineKeyboardButton(f"🔒 {channel_name} (أساسية)", callback_data="no_channels"))
                else:
                    markup.row(InlineKeyboardButton(f"❌ حذف {channel_name}", callback_data=f"del_channel_{i}"))
    else:
        markup.row(InlineKeyboardButton("⚠️ لا توجد قنوات", callback_data="no_channels"))
    markup.row(InlineKeyboardButton("🔙 رجوع لإدارة القنوات", callback_data="back_to_channels_menu"))
    return markup


def votes_menu():
    """قائمة إدارة التصويتات"""
    markup = InlineKeyboardMarkup(row_width=1)
    markup.row(InlineKeyboardButton("➕ إضافة زر تصويت", callback_data="admin_vote_add"))
    markup.row(InlineKeyboardButton("🗑️ حذف زر تصويت", callback_data="admin_vote_delete_menu"))
    markup.row(InlineKeyboardButton("📋 عرض التصويتات", callback_data="admin_vote_list"))
    markup.row(
        InlineKeyboardButton("💾 تحميل التصويتات", callback_data="admin_vote_export"),
        InlineKeyboardButton("📥 إضافة ملف تصويتات", callback_data="admin_vote_import")
    )
    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
    return markup


def delete_vote_menu():
    markup = InlineKeyboardMarkup(row_width=1)
    votes = get_votes()
    if votes:
        for v in votes:
            markup.row(InlineKeyboardButton(f"❌ حذف {v.get('title', 'تصويت')} ({v.get('word')})", callback_data=f"admin_vote_del_{v['id']}"))
    else:
        markup.row(InlineKeyboardButton("⚠️ لا توجد تصويتات", callback_data="admin_vote_none"))
    markup.row(InlineKeyboardButton("🔙 رجوع للتصويتات", callback_data="admin_votes_menu"))
    return markup


def show_votes_list():
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🔙 رجوع للتصويتات", callback_data="admin_votes_menu"))
    votes = get_votes()
    if not votes:
        return "⚠️ لا توجد تصويتات حالياً", markup
    msg = "📋 قائمة التصويتات:\n\n"
    for i, v in enumerate(votes, 1):
        msg += (f"{i} • {v.get('title', 'تصويت')}\n"
                f"   📍 النوع: {'منشور قناة (الكلمة في البوت)' if v.get('kind') == 'channel' else ('منشور + مجموعة تحقق' if v.get('group_link') else 'مجموعة')}\n"
                f"   🔤 الكلمة: {v.get('word')}\n"
                + (f"   ↩️ يشترط الرد على: {'منشور القناة' if v.get('anchor_mode') == 'post' else 'رسالة محددة #' + str(v.get('anchor_id'))}\n" if vote_requires_reply(v) else "") +
                f"   🔗 {'المنشور' if v.get('group_link') else 'الرابط'}: {v.get('link')}\n"
                + (f"   💬 مجموعة التحقق: {v.get('group_link')}\n" if v.get('group_link') else "") +
                f"   🆔 معرّف المجموعة: {v.get('group_id')}\n"
                f"   ✅ عدد من صوّتوا: {len(v.get('voters') or [])}\n\n")
    return msg, markup


def broadcast_pin_button():
    """زر تشغيل/إيقاف التثبيت داخل الإذاعة (أخضر عند التفعيل)."""
    on = bool(temp_broadcast.get('pin'))
    return InlineKeyboardButton(
        "📌 التثبيت: مفعّل ✅" if on else "📌 التثبيت: متوقف ⛔",
        callback_data="broadcast_toggle_pin",
        style="success" if on else "primary"
    )


def broadcast_audience_stats():
    """إحصاء جمهور الإذاعة من قاعدة البيانات المحلية، دون ادعاء أن التوكن يكشف كل مستخدمي تيليجرام."""
    ids = get_all_users()
    with users_lock:
        blocked_ids = {
            str(uid) for uid, row in users_db.items()
            if isinstance(row, dict) and row.get("blocked")
        }
        known_rows = list(users_db.values())
    blocked = sum(1 for uid in ids if str(uid) in blocked_ids)
    return {
        "total": len(ids),
        "blocked": blocked,
        "targets": max(0, len(ids) - blocked),
        "tracked": len(known_rows),
    }


def create_broadcast_start_keyboard():
    """أزرار شاشة بدء الإذاعة مع تحديث عدد الجمهور قبل تجهيز الرسالة."""
    markup = InlineKeyboardMarkup()
    markup.row(broadcast_pin_button())
    markup.row(InlineKeyboardButton("👥 تحديث عدد المستخدمين", callback_data="broadcast_refresh_audience"))
    markup.row(InlineKeyboardButton("❌ إلغاء", callback_data="broadcast_cancel"))
    return markup


def create_broadcast_buttons_menu():
    """قائمة إعدادات الإذاعة"""
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(InlineKeyboardButton("➕ إضافة زر رابط", callback_data="broadcast_add_url"))
    markup.row(broadcast_pin_button())
    
    if temp_broadcast.get('buttons'):
        markup.row(InlineKeyboardButton("🗑️ حذف آخر زر", callback_data="broadcast_remove_button"))
        markup.row(InlineKeyboardButton("📋 عرض الأزرار", callback_data="broadcast_show_buttons"))
    
    markup.row(InlineKeyboardButton("👥 تحديث عدد المستخدمين", callback_data="broadcast_refresh_audience"))
    markup.row(
        InlineKeyboardButton("🚀 بدء الإرسال", callback_data="broadcast_send"),
        InlineKeyboardButton("❌ إلغاء", callback_data="broadcast_cancel")
    )
    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
    return markup



def show_channels_list():
    """عرض قائمة القنوات"""
    channels = load_channels()
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🔙 رجوع لإدارة القنوات", callback_data="back_to_channels_menu"))
    if channels:
        msg = "📋 قائمة القنوات المشتركة:\n\n"
        for i, channel in enumerate(channels, 1):
            if isinstance(channel, dict):
                channel_name = channel.get('title', channel.get('username', 'قناة'))
                link = item_link(channel) or "—"
                kind_mark = " 🔒 (خاصة)" if channel.get('private') else ""
                msg += f"{i} • {channel_name}{kind_mark}\n   الرابط: {link}\n\n"
        return msg, markup
    return "⚠️ لا توجد قنوات مشتركة حالياً", markup




def stats_detailed():
    """الإحصائيات التفصيلية"""
    stats = get_stats()
    us = user_stats()

    msg = "📊 الإحصائيات التفصيلية\n\n"
    msg += f"✅ إجمالي التفعيلات: {stats['total']}\n\n"
    msg += f"👥 المستخدمون : {us['total']}\n"
    msg += f"   ├─ 🆕 الجديدون اليوم : {us['new_today']}\n"
    msg += f"   ├─ 🟢 نشطون : {us['active_24h']}\n"
    msg += f"   └─ 🚫 حظروا البوت : {us['blocked']}"

    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("🔄 تحديث", callback_data="admin_stats_refresh"),
        InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin")
    )
    return msg, markup

# ==========================================
#          دوال الإذاعة
# ==========================================

def broadcast_mode_label():
    return "📌 الوضع: إذاعة مع تثبيت" if temp_broadcast.get('pin') else "📢 الوضع: إذاعة عادية"


def broadcast_prompt_text():
    audience = broadcast_audience_stats()
    return (
        "📢 وضع الإذاعة\n\n"
        f"👥 إجمالي المستخدمين المحفوظين: {audience['total']}\n"
        f"🚫 حظروا البوت: {audience['blocked']}\n"
        f"📨 يمكن محاولة الإرسال إليهم: {audience['targets']}\n\n"
        "أرسل النص أو الصورة أو الفيديو الذي تريد إذاعته:\n\n"
        + broadcast_mode_label()
    )


def _retry_after(e):
    try:
        rj = getattr(e, 'result_json', None) or {}
        ra = (rj.get('parameters') or {}).get('retry_after')
        if ra:
            return int(ra)
    except Exception:
        pass
    m = re.search(r'retry after (\d+)', str(e), re.I)
    return int(m.group(1)) if m else None


def _is_blocked_error(e):
    s = str(e).lower()
    return any(k in s for k in ('blocked by the user', 'user is deactivated', 'chat not found', 'bot was kicked'))


def send_broadcast_to_users(snapshot, pin=False):
    """يرسل الإذاعة لكل المستخدمين. يرجع (نجاح, فشل, عدد المثبّت)."""
    users = list(snapshot.get('target_ids') or get_broadcast_targets())
    success = fail = pinned = 0
    markup = None
    if snapshot.get('buttons'):
        markup = InlineKeyboardMarkup()
        for btn in snapshot['buttons']:
            markup.row(InlineKeyboardButton(btn['text'], url=btn['data']))

    ctype = snapshot.get('content_type')
    for user_id in users:
        sent_msg = None
        for attempt in range(2):
            try:
                if ctype == 'text':
                    sent_msg = bot.send_message(user_id, snapshot['content'], reply_markup=markup, plain=True)
                elif ctype == 'photo':
                    sent_msg = bot.send_photo(user_id, snapshot['content'], caption=snapshot.get('caption'), reply_markup=markup)
                elif ctype == 'video':
                    sent_msg = bot.send_video(user_id, snapshot['content'], caption=snapshot.get('caption'), reply_markup=markup)
                break
            except Exception as e:
                wait = _retry_after(e)
                if wait and attempt == 0:
                    time.sleep(wait + 1)
                    continue
                if _is_blocked_error(e):
                    mark_blocked(user_id)
                logging.error(f"فشل إرسال البث للمستخدم {user_id}: {e}")
                break

        if sent_msg is None:
            fail += 1
            continue
        success += 1
        if pin:
            try:
                bot.pin_chat_message(user_id, sent_msg.message_id, disable_notification=True)
                pinned += 1
            except Exception as e:
                logging.warning(f"تعذر التثبيت عند {user_id}: {e}")
        time.sleep(0.05)   # احترام حدود تيليجرام (~30 رسالة/ثانية)

    return success, fail, pinned


def run_broadcast(chat_id, snapshot, pin):
    """تُشغَّل في الخلفية حتى لا يتجمد البوت أثناء الإرسال لعدد كبير."""
    try:
        success, fail, pinned = send_broadcast_to_users(snapshot, pin)
        msg = (f"📊 نتيجة البث\n\n"
               f"👥 عدد الحسابات المستهدفة: {success + fail}\n"
               f"✅ وصلت الرسالة: {success}\n"
               f"❌ لم تصل الرسالة: {fail}")
        if pin:
            msg += f"\n📌 تم التثبيت: {pinned}"
        msg += f"\n👥 إجمالي المستهدفين: {success + fail}"
        bot.send_message(chat_id, msg, reply_markup=admin_panel())
    finally:
        broadcast_lock.release()

def get_open_bot_button():
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🚀 افتتح البوت ✅", url=f"https://t.me/{BOT_USERNAME}?start=✅"))
    return markup

GIZI_SIM_NAME = "جيزي 🔴"
GIZI_SIZE = "6 Go"
GIZI_VALIDITY = "1"


def gizi_success_text(user_info=None, offer_key=None):
    """رسالة نجاح موحدة لجيزي بنفس قالب نجاح Daily 30."""
    title = str(offer_key or "عرض جيزي")
    size = None
    validity = None
    if offer_key in WALK_OFFERS:
        title, _package_code, size, days = WALK_OFFERS[offer_key]
        validity = "24 ساعة" if str(days) == "1" else ("أسبوع واحد" if str(days) == "7" else f"{days} أيام")
    elif offer_key in DJZ_FREE_PACKAGES:
        package = DJZ_FREE_PACKAGES[offer_key]
        title = package.get("title") or title
        size = package.get("size")
        cooldown = int(package.get("cooldown", 0))
        validity = "24 ساعة" if cooldown == 86400 else (f"{cooldown // 86400} أيام" if cooldown else None)
    elif offer_key == "scan":
        title = "Scan"
    return ooredoo_universal_success_text(title, data=size, validity=validity)


def send_to_log_channel(user_info, promo_type=None, phone=None):
    info = user_info or {}
    service = "أوريدو" if info.get("operator") == "ooredoo" else "جيزي"
    package = str(OFFER_TITLES.get(promo_type, promo_type or "عرض جيزي"))
    extra = None
    if promo_type in WALK_OFFERS:
        title, _code, size, days = WALK_OFFERS[promo_type]
        validity = "24 ساعة" if str(days) == "1" else ("أسبوع واحد" if str(days) == "7" else f"{days} أيام")
        package, extra = title, f"حجم الإنترنت: {size} | الصلاحية: {validity}"
    elif promo_type in DJZ_FREE_PACKAGES:
        item = DJZ_FREE_PACKAGES[promo_type]
        cooldown = int(item.get("cooldown", 0))
        validity = "24 ساعة" if cooldown == 86400 else (f"{cooldown // 86400} أيام" if cooldown else "غير محددة")
        package = item.get("title") or promo_type
        extra = f"حجم الإنترنت: {item.get('size') or 'غير محدد'} | الصلاحية: {validity}"
    return publish_unified_activation_result(service, package, phone or info.get("phone") or info.get("sender"), info, extra)


def send_paid_djezzy_log(chat_id, phone, offer):
    try:
        try:
            info = build_user_info(bot.get_chat(chat_id))
        except Exception:
            info = {"id": chat_id, "first_name": "مستخدم", "username": ""}
        offer = offer if isinstance(offer, dict) else {}
        package = offer.get("catalog_display") or offer.get("name") or "باقة جيزي"
        duration = offer.get("dur") or "غير محددة"
        price = offer.get("price")
        extra = f"الصلاحية: {duration}" + (f" | السعر: {price} دج" if price not in (None, "") else "")
        return publish_unified_activation_result("جيزي", package, phone, info, extra)
    except Exception as exc:
        logging.error("فشل إرسال سجل الباقة المدفوعة إلى القناة: %s", exc, exc_info=True)
        return False


# ==========================================
#          تدفق الرقم أولاً ثم العروض
# ==========================================

WELCOME_MSG = (
    "مـرحـبـا بـك 😍🫶🏻\n"
    "فـي بـوت ROF-BOT يـقـدم لـڪـم تـفـعـيـل عـروض انـتـرنـت فـي مـخـتـلـف شـبـڪـاات الـجـزائـࢪيـة 🇩🇿😎\n\n"
    "خـطـوات اسـتـخـدام؛ \n"
    "1️⃣• ادخـل رقـم هـاتـفـك 📲\n"
    "2️⃣• اكـمـل خـطـوات وأدخـل رمـز ✅\n"
    "3️⃣• اخـتـر عـرض الـذي تـريـده 📌🥷🏻\n"
    "4️⃣• انـتـظـر رد الـبـوت.... ⏳\n\n"
    "📱 أرسل رقم جيزي مثل؛ 0770000000\n"
    "📱 أرسل رقم أوريدو مثل؛ 0550000000\n"
    "أولاً لإتمام التسجيل والتحقق من ملكيته حت تظهر لك قائمة كل لعروض متاحة  ✅❤️‍🔥"
)

ASK_NUMBER_MSG = "📲"


def ask_for_number(chat_id, note=None, message_id=None, with_welcome=False):
    """الشاشة الأولى: رسالة الترحيب ثم رسالة طلب الرقم. تُصفّر أي حالة سابقة.
    إن مُرّر message_id تُعدَّل تلك الرسالة بدل إرسال رسالة جديدة."""
    user_data.pop(chat_id, None)
    user_numbers.pop(chat_id, None)
    user_otp_codes.pop(chat_id, None)
    user_data[chat_id] = {'step': 'waiting_number'}
    text = f"{note}\n\n{ASK_NUMBER_MSG}" if note else ASK_NUMBER_MSG
    try:
        if message_id:
            if with_welcome:
                text = f"{WELCOME_MSG}\n\n{text}"
            edit_or_send(chat_id, message_id, text, reply_markup=create_ask_number_keyboard(chat_id))
        else:
            bot.send_message(chat_id, WELCOME_MSG)
            bot.send_message(chat_id, text, reply_markup=create_ask_number_keyboard(chat_id))
    except Exception as e:
        logging.error(f"خطأ في ask_for_number: {e}")


def menu_text(chat_id, note=None):
    """رسالة العروض الموحّدة للشريحتين (جيزي وأوريدو)."""
    info = user_numbers.get(chat_id)
    local = info['local'] if info else ""
    body = (
            "اهـلا بـك مـجـددا فـي بـوت  ROF-BOT 🫶🏻😍 \n\n"
        f" 👈🏻🥷🏻 رقـم هـاتـفـك : {local}\n\n"
        "اضـغـط عـلـى زر الـعـرض الـذي تـريـده👇"
    )
    # أظهر بيانات رقم جيزي في كل مرة تُعرض فيها قائمة العروض.
    if info and info.get('operator') == 'djezzy':
        session = get_verified(chat_id, info.get('intl'))
        token = session.get('access_token') if isinstance(session, dict) else None
        if token:
            body += "\n\n" + djezzy_main_account_summary(chat_id, info['intl'], token)
    return f"{note}\n\n{body}" if note else body


def send_djezzy_menu(chat_id, message_id=None, note=None):
    try:
        if chat_id not in ADMIN_IDS and is_operator_maintenance("djezzy"):
            send_maintenance(chat_id, message_id, "djezzy")
            return
        info = user_numbers.get(chat_id)
        session = get_verified(chat_id, info.get('intl')) if info and info.get('operator') == 'djezzy' else None
        if not info or info.get('operator') != 'djezzy':
            return ask_for_number(chat_id, message_id=message_id)
        if not session or not session.get('access_token'):
            return begin_djezzy_registration(chat_id, info)
        menu_message_id = edit_or_send(
            chat_id, message_id, menu_text(chat_id, note),
            reply_markup=create_main_keyboard(chat_id)
        )
        return menu_message_id
    except Exception as e:
        logging.error(f"خطأ في send_djezzy_menu: {e}")


def send_ooredoo_menu(chat_id, message_id=None, note=None):
    try:
        if chat_id not in ADMIN_IDS and is_operator_maintenance("ooredoo"):
            send_maintenance(chat_id, message_id, "ooredoo")
            return
        info = user_numbers.get(chat_id)
        if not info or info.get('operator') != 'ooredoo':
            return ask_for_number(chat_id, message_id=message_id)
        if not ooredoo_is_verified(chat_id):
            return begin_ooredoo_login(chat_id, info, message_id=message_id)
        edit_or_send(chat_id, message_id, menu_text(chat_id, note), reply_markup=create_ooredoo_keyboard(chat_id))
    except Exception as e:
        logging.error(f"خطأ في send_ooredoo_menu: {e}")


def send_welcome_message(chat_id, message_id=None, note=None, with_welcome=False):
    """يعرض قائمة الشريحة الحالية (بتعديل الرسالة إن مُرّر message_id)، وإن لم يُدخل المستخدم رقمه بعد يطلبه."""
    if is_maintenance() and chat_id not in ADMIN_IDS:
        send_maintenance(chat_id, message_id)
        return
    info = user_numbers.get(chat_id)
    if chat_id not in ADMIN_IDS and info and is_operator_maintenance(info.get("operator")):
        send_maintenance(chat_id, message_id)
        return
    if not info:
        ask_for_number(chat_id, note=note, message_id=message_id, with_welcome=with_welcome)
    elif info['operator'] == 'ooredoo':
        send_ooredoo_menu(chat_id, message_id, note)
    else:
        send_djezzy_menu(chat_id, message_id, note)


def begin_djezzy_reverification(chat_id, info, message_id=None, reason="انتهت صلاحية جلسة الرقم"):
    """يرسل OTP مباشرة عند انتهاء الجلسة، دون عرض قائمة التفعيلات أو طلب اختيار عرض."""
    phone = info.get("intl")
    if not phone:
        return ask_for_number(chat_id, message_id=message_id)
    user_numbers[chat_id] = info
    clear_flow(chat_id)
    mid = edit_or_send(
        chat_id, message_id,
        f"🔐 {reason}.\n\n⏳ جاري إرسال رمز تحقق جديد إلى {info.get('local', phone)}..."
    )
    if request_otp_djezzy(phone):
        user_data[chat_id] = {
            "step": "djezzy_otp",
            "offer": "walk2",
            "phone": phone,
            "registration_only": True,
            "session_renewal": True,
        }
        edit_or_send(
            chat_id, mid,
            "📩 تم إرسال رمز التحقق مباشرة.\n\nأرسل رمز SMS هنا لتجديد الجلسة.\nلن تظهر قائمة التفعيلات ولن يتم تفعيل أي عرض قبل إكمال التحقق.",
            reply_markup=create_cancel_keyboard()
        )
    else:
        user_data[chat_id] = {"step": "waiting_number"}
        edit_or_send(
            chat_id, mid,
            "❌ تعذر إرسال رمز التحقق حالياً. أعد إرسال رقم الهاتف للمحاولة من جديد."
        )


def begin_djezzy_registration(chat_id, info):
    """يتحقق من ملكية رقم جيزي قبل إظهار أي قائمة عروض، دون تفعيل عرض."""
    phone = info['intl']
    if get_verified(chat_id, phone) and get_verified(chat_id, phone).get('access_token'):
        user_numbers[chat_id] = info
        clear_flow(chat_id)
        send_djezzy_menu(chat_id, note="✅ رقمك مسجل وموثّق بالفعل.")
        return
    user_numbers[chat_id] = info
    user_data[chat_id] = {'step': 'djezzy_registration_sending', 'phone': phone}
    msg = bot.send_message(chat_id, f"⏳ جاري إرسال رمز التسجيل والتحقق إلى {info['local']}...")
    otp_sent = request_otp_djezzy(phone)
    current = user_data.get(chat_id) or {}
    if current.get('step') != 'djezzy_registration_sending' or current.get('phone') != phone:
        return  # ألغى المستخدم العملية أثناء انتظار رد الخدمة؛ لا نعيد تشغيلها.
    if otp_sent:
        user_data[chat_id] = {
            'step': 'djezzy_otp', 'offer': 'walk2', 'phone': phone,
            'registration_only': True
        }
        edit_or_send(chat_id, msg.message_id,
                     "📩 تم إرسال رمز التحقق إلى رقمك✅.\n\nأرسل الرمز لإكمال التسجيل وإظهار قائمة العروض.\nلن يتم تفعيل أي عرض أثناء التسجيل.",
                     reply_markup=create_cancel_keyboard())
    else:
        user_data[chat_id] = {'step': 'waiting_number'}
        edit_or_send(chat_id, msg.message_id,
                     "❌ تعذر إرسال رمز التحقق حالياً. أرسل رقمك مرة أخرى للمحاولة.")


def handle_number_input(chat_id, text):
    info = parse_phone(text)
    if not info:
        bot.send_message(
            chat_id,
            "❌ رقم غير صحيح\n\nأرسل رقم جيزي 07XXXXXXXX أو أوريدو 05XXXXXXXX فقط."
        )
        return
    # لا تُعرض قوائم العروض إلا بعد إثبات ملكية الرقم.
    clear_flow(chat_id)
    user_numbers[chat_id] = info
    if info['operator'] == 'djezzy':
        begin_djezzy_registration(chat_id, info)
    elif info['operator'] == 'ooredoo':
        begin_ooredoo_login(chat_id, info)


# ==========================================
#          جيزي: كود التحقق والتفعيل
# ==========================================

def build_user_info(from_user):
    operator = get_user_operator(from_user.id)
    return {
        'id': from_user.id,
        'first_name': from_user.first_name,
        'username': f"@{from_user.username}" if from_user.username else "لا يوجد",
        'operator': operator,
    }


def _djezzy_activate_with_token(offer_key, phone, token):
    """يرجع (نجاح, رسالة, فشل_التوثيق)."""
    if offer_key == 'scan':
        ok, auth_failed = activate_scan_reward(f"Bearer {token}", phone)
        if ok:
            return True, "🎉 مبروك! تم تفعيل عرض Scan بنجاح 🎉", False
        return False, f"❌ للأسف، فشلت العملية\n\n{FAILURE_MSG_SCAN}", auth_failed
    if offer_key == 'walk6':
        title, code, _size, _days = WALK_OFFERS[offer_key]
        ok, err, auth_failed = activate_walk_reward(token, phone, code)
        if ok:
            return True, f"🎉 مبروك! تم تفعيل عرض {title} بنجاح 🎉", False
        return False, err, auth_failed
    return False, "❌ عرض غير متاح", False



# ==========================================
#       هدية جيزي 2 Go — Walk & Win (محدّثة)
# ==========================================

DJZ_2GO_HISTORY_URL = (
    "https://apim.djezzy.dz/mobile-api/api/v1/"
    "subscribers/subscription-history/{msisdn}"
)
DJZ_2GO_ACTIVATE_URL = (
    "https://apim.djezzy.dz/mobile-api/api/v1/"
    "services/walk/activate-reward/{msisdn}"
)
DJZ_2GO_PACKAGE_CODE = "GIFTWALKWIN2GO"
DJZ_2GO_COOLDOWN_SECONDS = 7 * 24 * 60 * 60
_djz_2go_locks = {}
_djz_2go_locks_guard = threading.Lock()


def _djz_2go_lock(chat_id):
    with _djz_2go_locks_guard:
        if chat_id not in _djz_2go_locks:
            _djz_2go_locks[chat_id] = threading.Lock()
        return _djz_2go_locks[chat_id]


def _djz_2go_remaining_text(seconds):
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} يوم" if days == 1 else f"{days} أيام")
    if hours:
        parts.append(f"{hours} ساعة")
    if minutes:
        parts.append(f"{minutes} دقيقة")
    if secs or not parts:
        parts.append(f"{secs} ثانية")
    return " و ".join(parts)


def djz_2go_check_cooldown(msisdn, access_token):
    """يفحص آخر تفعيل لباقة Walk & Win ويتأكد من مرور سبعة أيام."""
    url = DJZ_2GO_HISTORY_URL.format(msisdn=msisdn)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": UA,
        "Accept-Language": "fr",
    }
    try:
        response = djezzy_request("GET", url, headers=headers, timeout=20)
        if response is None or response.status_code != 200:
            return False, -1, "غير معروف", False

        body = response.json()
        records = body.get("data", []) if isinstance(body, dict) else []
        latest = None
        for item in records:
            if not isinstance(item, dict):
                continue
            if item.get("packageCode") != DJZ_2GO_PACKAGE_CODE:
                continue
            date_value = item.get("subscriptionDateTime")
            if not date_value:
                continue
            try:
                parsed = datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
                if latest is None or parsed > latest:
                    latest = parsed
            except (TypeError, ValueError):
                continue

        if latest is None:
            return True, 0, "جاهز للتفعيل ✨", True
        if latest.tzinfo is None:
            from datetime import timezone
            latest = latest.replace(tzinfo=timezone.utc)

        remaining = DJZ_2GO_COOLDOWN_SECONDS - (
            datetime.now(latest.tzinfo) - latest
        ).total_seconds()
        if remaining <= 0:
            return True, 0, "جاهز للتفعيل ✨", True
        return False, remaining, _djz_2go_remaining_text(remaining), True

    except Exception as exc:
        logging.warning("djz_2go_check_cooldown: %s", exc, exc_info=True)
        return False, -1, "غير معروف", False


def djz_2go_activate(msisdn, access_token):
    """يرسل طلب تفعيل 2 Go بعد التحقق من الأهلية."""
    url = DJZ_2GO_ACTIVATE_URL.format(msisdn=msisdn)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": UA,
        "Accept-Language": "fr",
    }
    for attempt in range(3):
        response = djezzy_request(
            "POST", url, headers=headers,
            json={"packageCode": DJZ_2GO_PACKAGE_CODE}, timeout=20
        )
        if response is not None:
            try:
                body = response.json()
            except Exception:
                body = {}
            status = body.get("status", response.status_code) if isinstance(body, dict) else response.status_code
            if status == 200 or response.status_code in (200, 201):
                return True
            # لا نكرر طلباً رفضته الخدمة صراحةً؛ نعيد المحاولة فقط عند أخطاء الخادم.
            if response.status_code < 500:
                return False
        if attempt < 2:
            time.sleep(2)
    return False


def _djz_2go_get_token(chat_id, msisdn):
    session = get_verified(chat_id, msisdn)
    token = session.get("access_token") if session else None
    if token:
        return token
    token = refresh_djezzy_token(chat_id, msisdn)
    return token


# --- جدولة تفعيل عروض جيزي 2Go و6Go بطلب المستخدم ---
DJZ_AUTO_ACTIVATIONS_FILE = os.path.join(SCRIPT_DIR, "djezzy_auto_activations.json")
_djz_auto_lock = threading.RLock()
_djz_auto_jobs = {}


def _djz_auto_load():
    try:
        with open(DJZ_AUTO_ACTIVATIONS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _djz_auto_save():
    tmp = DJZ_AUTO_ACTIVATIONS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_djz_auto_jobs, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DJZ_AUTO_ACTIVATIONS_FILE)


def _djz_auto_next_time(offer_key, hhmm):
    now = datetime.now(BOT_TZ)
    hour, minute = map(int, hhmm.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    # لا توجد قيود أيام خاصة بعرض 6Go.
    if target <= now:
        target += timedelta(days=1)
    return target


def _djz_auto_schedule_prompt(chat_id, message_id, offer_key):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return ask_for_number(chat_id, message_id=message_id)
    phone = info.get("intl")
    if not phone or not get_verified(chat_id, phone):
        return edit_or_send(chat_id, message_id,
            "⚠️ يجب التحقق من ملكية رقم جيزي وتجديد الجلسة أولاً قبل جدولة التفعيل.",
            reply_markup=create_verify_keyboard())
    note = "أرسل وقت التفعيل بصيغة HH:MM بنظام 24 ساعة (مثال 09:30)."
    user_data[chat_id] = {"step": "djz_auto_time", "offer": offer_key, "phone": phone}
    return edit_or_send(chat_id, message_id,
        "⏰ <b>جدولة تفعيل تلقائي</b>\n\n" + note + "\n\nأرسل /cancel للإلغاء.",
        parse_mode="HTML", reply_markup=create_cancel_keyboard())


def _djz_auto_save_time(chat_id, hhmm):
    state = user_data.get(chat_id) or {}
    offer_key = state.get("offer")
    info = user_numbers.get(chat_id) or {}
    phone = state.get("phone")
    if offer_key not in ("walk2", "walk6") or info.get("operator") != "djezzy" or info.get("intl") != phone:
        user_data.pop(chat_id, None)
        bot.send_message(chat_id, "⚠️ انتهت جلسة الجدولة. افتح العرض وحاول مجدداً.")
        return
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hhmm):
        bot.send_message(chat_id, "⚠️ الوقت غير صحيح. أرسله هكذا: 09:30")
        return
    if not get_verified(chat_id, phone):
        user_data.pop(chat_id, None)
        bot.send_message(chat_id, "⚠️ جلسة التحقق غير متاحة. تحقق من الرقم ثم أعد الجدولة.", reply_markup=create_verify_keyboard())
        return
    target = _djz_auto_next_time(offer_key, hhmm)
    with _djz_auto_lock:
        _djz_auto_jobs[f"{chat_id}:{offer_key}"] = {
            "chat_id": chat_id, "phone": phone, "offer": offer_key,
            "run_at": target.isoformat(), "created_at": datetime.now(BOT_TZ).isoformat()
        }
        _djz_auto_save()
    user_data.pop(chat_id, None)
    title = "2 Go" if offer_key == "walk2" else "6 Go"
    bot.send_message(chat_id,
        f"✅ تم حفظ موعد التفعيل التلقائي لعرض {title}.\n📅 الموعد: {target.strftime('%Y-%m-%d')}\n⏰ الساعة: {target.strftime('%H:%M')} (توقيت الجزائر)\nلن يُرسل طلب التفعيل إلا بعد إعادة فحص أهلية العرض وقت الموعد.",
        reply_markup=create_main_keyboard(chat_id))


def djz_auto_activation_loop():
    """ينفذ المواعيد المحفوظة مرة واحدة، مع فحص الجلسة ووقت إتاحة 6Go."""
    global _djz_auto_jobs
    with _djz_auto_lock:
        _djz_auto_jobs = _djz_auto_load()
    while True:
        time.sleep(5)
        now = datetime.now(BOT_TZ)
        due = []
        with _djz_auto_lock:
            for key, job in list(_djz_auto_jobs.items()):
                try:
                    run_at = datetime.fromisoformat(job["run_at"])
                    if run_at.tzinfo is None:
                        run_at = run_at.replace(tzinfo=BOT_TZ)
                    if now >= run_at:
                        due.append((key, job))
                except Exception:
                    _djz_auto_jobs.pop(key, None)
            for key, _job in due:
                _djz_auto_jobs.pop(key, None)
            if due:
                _djz_auto_save()
        for key, job in due:
            chat_id, phone, offer_key = job.get("chat_id"), job.get("phone"), job.get("offer")
            try:
                info = user_numbers.get(chat_id) or {}
                if info.get("operator") != "djezzy" or info.get("intl") != phone or not get_verified(chat_id, phone):
                    bot.send_message(chat_id, "⚠️ تعذر تنفيذ التفعيل التلقائي: جلسة جيزي غير متاحة. تحقق من الرقم وأعد جدولة العرض.")
                    continue
                bot.send_message(chat_id, "⏰ حان موعد التفعيل التلقائي. يجري فحص أهلية العرض...")
                if offer_key == "walk2":
                    run_async(djz_2go_confirm, chat_id, build_user_info(bot.get_chat(chat_id)))
                elif offer_key == "walk6":
                    run_async(start_djezzy_offer, chat_id, None, "walk6", build_user_info(bot.get_chat(chat_id)))
                else:
                    bot.send_message(chat_id, "⚠️ نوع العرض المجدول غير معروف.")
            except Exception as exc:
                logging.error("خطأ في التفعيل المجدول للمستخدم %s: %s", chat_id, exc, exc_info=True)
                try:
                    bot.send_message(chat_id, "❌ تعذر تنفيذ التفعيل التلقائي بسبب خطأ تقني. يمكنك المحاولة يدوياً.")
                except Exception:
                    pass


def _djz_offer_action_keyboard(offer_key):
    markup = InlineKeyboardMarkup(row_width=1)
    if offer_key == "walk2":
        markup.add(InlineKeyboardButton("🚀 تفعيل الآن", callback_data="djz_offer_2go"))
    else:
        markup.add(InlineKeyboardButton("🚀 تفعيل الآن", callback_data="djz_now_walk6"))
    markup.add(InlineKeyboardButton("⏰ تفعيل تلقائي بوقت أحدده", callback_data=f"djz_auto:{offer_key}"))
    markup.add(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return markup


def _djz_2go_keyboard(ready=False, retry=False):
    markup = InlineKeyboardMarkup(row_width=1)
    if ready:
        markup.add(InlineKeyboardButton(
            "🚀 تفعيل 2 Go الآن", callback_data="djz_confirm_2go", style="success"
        ))
    markup.add(InlineKeyboardButton(
        "⏰ تفعيل تلقائي بوقت أحدده", callback_data="djz_auto:walk2"
    ))
    if retry:
        markup.add(InlineKeyboardButton(
            "🔄 إعادة الفحص", callback_data="djz_offer_2go", style="primary"
        ))
    markup.add(InlineKeyboardButton(
        "🏠 رجوع للقائمة", callback_data="back_to_main", style="danger"
    ))
    return markup


def djz_2go_show(chat_id, message_id=None):
    """يعرض حالة هدية 2 Go؛ ويطلب إثبات الملكية إذا لم توجد جلسة موثقة."""
    lock = _djz_2go_lock(chat_id)
    if not lock.acquire(blocking=False):
        return bot.send_message(chat_id, "⏳ انتظر قليلاً ثم أعد المحاولة.")
    try:
        info = user_numbers.get(chat_id)
        if not info or info.get("operator") != "djezzy":
            return ask_for_number(chat_id, message_id=message_id)
        msisdn = info["intl"]
        if not get_verified(chat_id, msisdn):
            return begin_djezzy_reverification(
                chat_id, info, message_id,
                reason="لا توجد جلسة موثقة لهذا الرقم"
            )

        token = _djz_2go_get_token(chat_id, msisdn)
        if not token:
            drop_verified(chat_id, msisdn)
            return begin_djezzy_reverification(
                chat_id, info, message_id,
                reason="انتهت صلاحية جلسة جيزي"
            )

        progress_id = edit_or_send(chat_id, message_id, "⏳ جاري فحص سجل هدية Walk & Win...")
        ready, _remaining, status_text, record_ok = djz_2go_check_cooldown(msisdn, token)
        if not record_ok:
            refreshed = refresh_djezzy_token(chat_id, msisdn)
            if refreshed:
                token = refreshed
                ready, _remaining, status_text, record_ok = djz_2go_check_cooldown(msisdn, token)
        if not record_ok:
            drop_verified(chat_id, msisdn)
            return begin_djezzy_reverification(
                chat_id, info, progress_id,
                reason="انتهت صلاحية جلسة جيزي أو تعذر التحقق منها"
            )
        if not ready:
            return edit_or_send(
                chat_id, progress_id,
                "⚠️ الهدية غير متاحة بعد\n\n"
                f"⏳ الوقت المتبقي: <b>{status_text}</b>\n\n"
                "يمكن الاستفادة من الهدية مرة كل 7 أيام.",
                parse_mode="HTML",
                reply_markup=_djz_2go_keyboard()
            )
        return edit_or_send(
            chat_id, progress_id,
            "🎁 <b>هدية Walk & Win جاهزة!</b>\n\n"
            "✨ العرض: <b>2 Go مجانية</b>\n"
            "⏳ الصلاحية: <b>24 ساعة</b>\n"
            f"📱 الرقم: <code>{html.escape(info['local'])}</code>",
            parse_mode="HTML",
            reply_markup=_djz_2go_keyboard(ready=True)
        )
    finally:
        lock.release()


def djz_2go_confirm(chat_id, user_info=None):
    """يعيد فحص شرط الأسبوع عند التأكيد ثم يفعّل الهدية ويسجل النجاح."""
    lock = _djz_2go_lock(chat_id)
    if not lock.acquire(blocking=False):
        return bot.send_message(chat_id, "⏳ انتظر قليلاً ثم أعد المحاولة.")
    try:
        info = user_numbers.get(chat_id)
        if not info or info.get("operator") != "djezzy":
            return ask_for_number(chat_id)
        msisdn = info["intl"]
        if not get_verified(chat_id, msisdn):
            return begin_djezzy_reverification(
                chat_id, info, reason="لا توجد جلسة موثقة لهذا الرقم"
            )

        token = _djz_2go_get_token(chat_id, msisdn)
        if not token:
            drop_verified(chat_id, msisdn)
            return begin_djezzy_reverification(
                chat_id, info, reason="انتهت صلاحية جلسة جيزي"
            )

        progress = bot.send_message(chat_id, "🚀 جاري التحقق ثم تفعيل هدية 2 Go...")
        ready, _remaining, status_text, record_ok = djz_2go_check_cooldown(msisdn, token)
        if not record_ok:
            refreshed = refresh_djezzy_token(chat_id, msisdn)
            if refreshed:
                token = refreshed
                ready, _remaining, status_text, record_ok = djz_2go_check_cooldown(msisdn, token)
        if not record_ok:
            drop_verified(chat_id, msisdn)
            return begin_djezzy_reverification(
                chat_id, info, progress.message_id,
                reason="انتهت صلاحية جلسة جيزي أو تعذر التحقق منها"
            )
        if not ready:
            return edit_or_send(
                chat_id, progress.message_id,
                f"⚠️ الهدية غير متاحة بعد.\n\nالوقت المتبقي: {status_text}\n"
                "الهدية متاحة مرة كل 7 أيام.",
                reply_markup=_djz_2go_keyboard()
            )

        success = djz_2go_activate(msisdn, token)
        if success:
            edit_or_send(
                chat_id, progress.message_id,
                ooredoo_universal_success_text(
                    "Walk & Win", data="2 Go", validity="24 ساعة"
                ),
                parse_mode="HTML", reply_markup=daily30_result_keyboard()
            )
            record_djezzy_success(chat_id, msisdn, "walk2", user_info or {})
        else:
            edit_or_send(
                chat_id, progress.message_id,
                "❌ <b>فشل التفعيل</b>\n\n"
                "قد يكون الرقم غير مؤهل للعرض، أو توجد مشكلة مؤقتة في خدمة جيزي. "
                "لم يتم تسجيل العملية كنجاح.",
                parse_mode="HTML", reply_markup=_djz_2go_keyboard(retry=True)
            )
    except Exception as exc:
        logging.error("خطأ في djz_2go_confirm: %s", exc, exc_info=True)
        bot.send_message(chat_id, "❌ حدث خطأ أثناء معالجة هدية 2 Go. حاول لاحقاً.")
    finally:
        lock.release()


def refresh_djezzy_token(chat_id, phone):
    """محاولة تجديد التوكن المحفوظ بصمت (إن توفر refresh_token)."""
    sess = get_verified(chat_id, phone)
    refresh_token = sess.get('refresh_token') if sess else None
    if not refresh_token:
        return None
    try:
        res = djezzy_request(
            "POST", "https://apim.djezzy.dz/mobile-api/oauth2/token",
            data={"grant_type": "refresh_token", "refresh_token": refresh_token,
                  "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
            headers={'User-Agent': UA},
        )
        if res and res.status_code == 200:
            body = res.json()
            if body.get('access_token'):
                set_verified(chat_id, phone, body)
                return body['access_token']
    except Exception as e:
        logging.error(f"خطأ في تجديد توكن جيزي: {e}")
    return None


def try_saved_djezzy_session(chat_id, phone, offer_key):
    """يفعّل العرض بالجلسة المحفوظة. يرجع ('ok'|'fail'|'need_verify', رسالة)."""
    sess = get_verified(chat_id, phone)
    token = sess.get('access_token') if sess else None
    if not token:
        return 'need_verify', None
    for attempt in range(2):
        ok, msg, auth_failed = _djezzy_activate_with_token(offer_key, phone, token)
        if not auth_failed:
            return ('ok' if ok else 'fail'), msg
        token = refresh_djezzy_token(chat_id, phone) if attempt == 0 else None
        if not token:
            break
    drop_verified(chat_id, phone)   # الجلسة انتهت فعلاً → يلزم تحقق جديد
    return 'need_verify', None


def record_djezzy_success(chat_id, phone, offer_key, user_info):
    save_registered_number({
        "sender": phone,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "success", "user_id": chat_id, "type": offer_key
    })
    user_sessions[chat_id] = phone
    save_sessions()
    add_offer_reminder(chat_id, phone, offer_key)
    # استكمال بيانات صاحب التفعيل حتى تظهر هوية تيليجرام ونوع الشريحة في سجل النتائج.
    info = dict(user_info or {})
    info.setdefault("id", chat_id)
    info.setdefault("operator", get_user_operator(chat_id))
    if not info.get("username") or info.get("username") == "لا يوجد":
        try:
            info.update(build_user_info(bot.get_chat(chat_id)))
        except Exception:
            info.setdefault("first_name", "مستخدم")
            info.setdefault("username", "لا يوجد")
    send_to_log_channel(info, offer_key, phone)


def start_djezzy_offer(chat_id, message_id, offer_key, user_info):
    """بعد اختيار العرض: تفعيل مباشر إن كان الرقم موثّقاً، وإلا شاشة التحقق من الملكية."""
    info = user_numbers.get(chat_id)
    if not info or info['operator'] != 'djezzy':
        ask_for_number(chat_id)
        return
    title = OFFER_TITLES[offer_key]
    clear_flow(chat_id)

    if get_verified(chat_id, info['intl']):
        edit_or_send(chat_id, message_id, f"🔄 جاري تفعيل {title}...\n⏳ يرجى الانتظار")
        status, msg = try_saved_djezzy_session(chat_id, info['intl'], offer_key)
        if status != 'need_verify':
            if status == 'ok':
                edit_or_send(chat_id, message_id, gizi_success_text(offer_key=offer_key),
                             reply_markup=daily30_result_keyboard(), parse_mode='HTML')
            else:
                failure_text = (
                    "للأسف هذه عملية اوقفت ⛔\n\n"
                    "جرب يوم جمعة القادم في وقت مبكر ولا تتأخر 🙂🖤"
                    if offer_key == "walk6" else msg
                )
                edit_or_send(chat_id, message_id, failure_text,
                         reply_markup=channel_keyboard())
            if status == 'ok':
                record_djezzy_success(chat_id, info['intl'], offer_key, user_info)
            send_welcome_message(chat_id)
            return

    begin_djezzy_reverification(
        chat_id, info, message_id,
        reason="انتهت صلاحية جلسة الرقم"
    )


def send_djezzy_otp(chat_id, message_id, offer_key, info):
    """بعد الضغط على «التحقق من الملكية»: إرسال كود التحقق."""
    title = OFFER_TITLES[offer_key]
    phone = info['intl']
    user_data[chat_id] = {'step': 'djezzy_sending_otp', 'offer': offer_key, 'phone': phone}
    edit_or_send(chat_id, message_id, f"📤 جاري إرسال كود التحقق إلى {info['local']}...")
    otp_sent = request_otp_djezzy(phone, full_headers=(offer_key == 'scan'))
    current = user_data.get(chat_id) or {}
    if current.get('step') != 'djezzy_sending_otp' or current.get('phone') != phone:
        return  # تم الإلغاء؛ لا تعرض شاشة إدخال الرمز بعد الإلغاء.
    if otp_sent:
        user_data[chat_id] = {'step': 'djezzy_otp', 'offer': offer_key, 'phone': phone}
        edit_or_send(
            chat_id, message_id,
            f"✅ تم إرسال رمز التحقق بنجاح!\n\n📦 العرض المختار: {html.escape(title)}\n📨 أرسل رمز SMS لإكمال التحقق لهذا العرض:",
            reply_markup=create_cancel_keyboard()
        )
    else:
        clear_flow(chat_id)
        edit_or_send(chat_id, message_id, "❌ فشل إرسال الكود\nالرجاء المحاولة مرة أخرى")
        send_welcome_message(chat_id)


def handle_verify_ownership(chat_id, message_id):
    st = user_data.get(chat_id) or {}
    info = user_numbers.get(chat_id)
    if st.get('step') != 'await_verify' or not info:
        edit_or_send(chat_id, message_id, "⚠️ انتهت الجلسة، يرجى المحاولة من جديد")
        send_welcome_message(chat_id)
        return
    if info['operator'] == 'djezzy' and st.get('offer') in OFFER_TITLES:
        send_djezzy_otp(chat_id, message_id, st['offer'], info)
    elif info['operator'] == 'ooredoo':
        begin_ooredoo_login(chat_id, info, message_id=message_id)
    else:
        send_welcome_message(chat_id)


def handle_djezzy_otp_input(chat_id, text):
    st = user_data.get(chat_id) or {}
    otp_code = normalize_djezzy_otp(text)
    if st.get('offer') in OFFER_TITLES and otp_code.isdigit() and 4 <= len(otp_code) <= 6:
        run_async(complete_djezzy_verification, chat_id, otp_code)
    else:
        bot.send_message(chat_id, "❌ كود غير صحيح\n\nالرجاء إرسال كود التحقق الصحيح (4-6 أرقام)", reply_markup=create_cancel_keyboard())


def djezzy_main_account_summary(chat_id, phone, token):
    """ملخص واضح لبيانات الرقم بعد نجاح التحقق، دون معلومات Troniclo."""
    separator = "ــــــــــــــــــــــــــــــــــــــــــــــــــــــــــــــ"
    lines = ["📋 <b>معلومات رقمك</b>"]

    # حالة عرض 2Go أولاً حتى يفهم المستخدم إن كان العرض متاحاً ومتى يعود.
    ready, remaining, status_text, known = djz_2go_check_cooldown(phone, token)
    if known:
        if ready:
            offer_status = "🟢 متاح للتفعيل الآن"
        else:
            offer_status = (
                "🔴 غير متاح حالياً\n"
                f"⏳ الوقت المتبقي: <b>{html.escape(_djz_2go_remaining_text(remaining))}</b>"
            )
    else:
        offer_status = "⚠️ تعذر التحقق من حالة العرض حالياً"
    lines.extend([
        "🎁 <b>حالة 2Go:</b>",
        offer_status,
        separator,
    ])

    balance = djz_get_balance(phone, token)
    if balance.get("success"):
        sim_type = html.escape(str(balance.get("sim_type") or "غير معروف"))
        main_balance = html.escape(str(balance.get("main_balance", "غير معروف")))
    else:
        sim_type = "تعذر جلب نوع الشريحة حالياً"
        main_balance = "تعذر جلب الرصيد حالياً"

    lines.extend([
        f"📶 <b>نوع الشريحة:</b>\n{sim_type}",
        separator,
        f"💰 <b>الرصيد الرئيسي:</b>\n<b>{main_balance} دج</b>",
        separator,
    ])

    # عرض أرصدة الإنترنت إن أعادتها واجهة الرصيد.
    packs = balance.get("internet_packs") or [] if balance.get("success") else []
    if packs:
        lines.append("📦 <b>أرصدة الإنترنت:</b>")
        for pack in packs[:6]:
            pname = html.escape(str(pack.get("name", "باقة")))
            rem = html.escape(str(pack.get("remaining", "—")))
            total = html.escape(str(pack.get("initial", "—")))
            expiry = html.escape(str(pack.get("expiry", "غير محدد")))
            lines.append(f"• {pname}: <b>{rem}/{total}</b>\nانتهاء الصلاحية: {expiry}")
            lines.append(separator)

    return "\n".join(lines)


def complete_djezzy_verification(chat_id, otp_code):
    """يتحقق من الكود فقط (إثبات الملكية) ثم يعيد عرض الأزرار دون تفعيل أي عرض."""
    st = user_data.get(chat_id) or {}
    if st.get('step') != 'djezzy_otp' or not st.get('phone'):
        return
    phone = st['phone']
    user_data[chat_id] = {**st, 'step': 'djezzy_verifying'}   # يمنع إرسال كودين معاً
    vm = bot.send_message(chat_id, "🔐 جاري التحقق من الكود...")
    data = login_djezzy_full(phone, otp_code)
    current = user_data.get(chat_id) or {}
    if current.get('step') != 'djezzy_verifying' or current.get('phone') != phone:
        return  # أُلغي التحقق أثناء الاتصال؛ تجاهل النتيجة.
    if not data:
        user_data[chat_id] = {**st, 'step': 'djezzy_otp'}
        selected_title = djezzy_selected_offer_title(st)
        error_text = "❌ تعذر إكمال تسجيل الدخول برمز SMS. قد يكون الرمز منتهي الصلاحية أو توجد مشكلة في إعدادات اتصال/API جيزي. اطلب رمزاً جديداً وحاول مجدداً."
        edit_or_send(chat_id, vm.message_id,
                     f"{error_text}\n\n📦 العرض المختار: <b>{html.escape(selected_title)}</b>\nأرسل رمزاً جديداً أو اضغط إلغاء.",
                     reply_markup=create_cancel_keyboard(), parse_mode="HTML")
        return
    set_verified(chat_id, phone, data)
    save_saved_number(chat_id, phone, 'djezzy')
    user_sessions[chat_id] = phone
    save_sessions()
    clear_flow(chat_id)
    send_djezzy_menu(
        chat_id, vm.message_id,
        note="✅ تم التحقق من ملكية الرقم بنجاح!"
    )


# ==========================================
#          أوريدو: تسجيل الدخول والتفعيل
# ==========================================

def ooredoo_is_verified(chat_id):
    """هل رقم أوريدو الحالي موثّق (حساب مربوط بنفس الرقم)؟"""
    info = user_numbers.get(chat_id)
    user = ooredoo_get_user(chat_id)
    return bool(info and user and user.get('msisdn') == info['intl'])


def begin_ooredoo_login(chat_id, info, force=False, message_id=None):
    """يرسل كود التحقق لرقم أوريدو، أو يتخطاه إن كان الحساب مربوطاً بنفس الرقم.
    message_id: رسالة تُعدَّل في كل خطوة بدل حذفها وإرسال غيرها."""
    msisdn = info['intl']
    mid = message_id
    try:
        ooredoo_use_account(chat_id, msisdn)
        saved = ooredoo_get_user(chat_id)
        if saved and not force and saved.get('msisdn') == msisdn:
            clear_flow(chat_id)
            user_numbers[chat_id] = info
            balance_note = ooredoo_send_balance_after_login(chat_id, msisdn, saved)
            send_ooredoo_menu(chat_id, mid, note="✅ تم التحقق من ملكية الرقم بنجاح!\n\n" + balance_note)
            return
        # انتظار 5 دقائق بعد كل تسجيل ناجح لتفادي الضغط (قبل حذف الجلسة الحالية)
        reg_last = ooredoo_store.get(f"reg_cooldown:{chat_id}")
        if reg_last:
            reg_elapsed = time.time() - float(reg_last)
            if reg_elapsed < REGISTER_COOLDOWN_SECONDS:
                remaining = int(REGISTER_COOLDOWN_SECONDS - reg_elapsed)
                clear_flow(chat_id)
                if saved:
                    send_ooredoo_menu(chat_id, mid, note=f"⏳ يرجى الانتظار {remaining // 60}:{remaining % 60:02d} دقيقة قبل تسجيل رقم جديد.")
                else:
                    edit_or_send(chat_id, mid, f"⏳ يرجى الانتظار {remaining // 60}:{remaining % 60:02d} دقيقة قبل تسجيل رقم جديد.")
                return
        if saved and force:
            ooredoo_delete_user(chat_id)

        cooldown_key = f"otp_cooldown:{msisdn}"
        last_sent = ooredoo_store.get(cooldown_key)
        if last_sent:
            elapsed = time.time() - float(last_sent)
            if elapsed < 40:
                clear_flow(chat_id)
                send_ooredoo_menu(chat_id, mid, note=f"⚠️ يرجى الانتظار {int(40 - elapsed)} ثانية قبل طلب رمز تحقق جديد.")
                return

        user_data[chat_id] = {'step': 'ooredoo_sending'}
        mid = edit_or_send(chat_id, mid, "⏳ جاري إرسال رمز التحقق...")
        device = ooredoo_get_or_create_device(chat_id)
        res = ooredoo_send_otp(msisdn, device)
        if not res or not res.get("ok"):
            user_data[chat_id] = {'step': 'waiting_number'}
            edit_or_send(chat_id, mid, "❌ حدث خطأ، يرجى إعادة المحاولة لاحقا.\n\nأرسل رقمك مرة أخرى للمحاولة.")
            return

        ooredoo_store.set(cooldown_key, str(time.time()), ex=40)
        user_data[chat_id] = {
            'step': 'ooredoo_otp',
            'info': info,
        }
        edit_or_send(chat_id, mid, "📲✅ تم إرسال رمز التحقق بنجاح.\n\n📝 أدخل الرمز المكون من 6 أرقام:", reply_markup=create_cancel_keyboard())
    except Exception as e:
        logging.error(f"خطأ في begin_ooredoo_login: {e}", exc_info=True)
        user_data[chat_id] = {'step': 'waiting_number'}
        edit_or_send(chat_id, mid, "❌ حدث خطأ، يرجى إعادة المحاولة لاحقا.\n\nأرسل رقمك مرة أخرى للمحاولة.")


def handle_ooredoo_otp(chat_id, text, from_user=None):
    st = user_data.get(chat_id) or {}
    if st.get('step') != 'ooredoo_otp':
        return
    if not text.isdigit() or len(text) != 6:
        bot.send_message(chat_id, "❌ الرمز يجب أن يكون 6 أرقام صحيحة.", reply_markup=create_cancel_keyboard())
        return

    info = st['info']
    msisdn = info['intl']
    device = ooredoo_get_or_create_device(chat_id)
    vm = bot.send_message(chat_id, "🔐 جاري التحقق من الرمز...")
    res = ooredoo_verify_otp(msisdn, text, device)

    if res == "wrong_otp":
        edit_or_send(chat_id, vm.message_id, "❌ رمز التحقق خاطئ، يرجى المحاولة مرة أخرى.", reply_markup=create_cancel_keyboard())
        return
    if not res:
        user_data[chat_id] = {'step': 'waiting_number'}
        edit_or_send(chat_id, vm.message_id, "❌ حدث خطأ، يرجى إعادة المحاولة لاحقا.\n\nأرسل رقمك مرة أخرى للمحاولة.")
        return

    new_user = {"msisdn": msisdn, "operator": "ooredoo", "created_at": int(time.time())}
    new_user.update(res)
    ooredoo_save_user(chat_id, new_user)
    set_verified(chat_id, msisdn)
    ooredoo_store.set(f"reg_cooldown:{chat_id}", str(time.time()), ex=REGISTER_COOLDOWN_SECONDS)
    clear_flow(chat_id)
    user_numbers[chat_id] = info
    save_saved_number(chat_id, info.get('local') or msisdn, 'ooredoo')
    # يجلب الرصيد والباقات ويدمجها في رسالة التحقق نفسها.
    balance_note = ooredoo_send_balance_after_login(chat_id, msisdn, new_user)
    send_ooredoo_menu(
        chat_id, vm.message_id,
        note="✅ تم التحقق من ملكية الرقم بنجاح!\n\n" + balance_note + "\n\nاضغط «تفعيل إنترنت» لتفعيل العرض 👇"
    )


_ooredoo_user_locks = {}
_ooredoo_user_locks_guard = threading.Lock()


def _get_ooredoo_user_lock(chat_id):
    with _ooredoo_user_locks_guard:
        if chat_id not in _ooredoo_user_locks:
            _ooredoo_user_locks[chat_id] = threading.Lock()
        return _ooredoo_user_locks[chat_id]


def perform_ooredoo_activation(chat_id, from_user, call=None):
    lock = _get_ooredoo_user_lock(chat_id)
    if not lock.acquire(blocking=False):
        if call:
            bot.answer_callback_query(call.id, "⏳ انتظر قليلاً...")
        return
    try:
        _do_ooredoo_activation(chat_id, from_user, call)
    finally:
        lock.release()


def _do_ooredoo_activation(chat_id, from_user, call=None):
    user = ooredoo_get_user(chat_id)
    if not user:
        bot.send_message(chat_id, "❌ انتهت الجلسة، أرسل /start")
        return

    msisdn = user.get("msisdn")
    mid = call.message.message_id if call else None
    allowed, _ = check_and_record_activation(msisdn)
    if not allowed:
        if call:
            bot.answer_callback_query(call.id, f"⚠️ عذراً، هذا الرقم استنفد الحد الأقصى ({get_max_activations()} تفعيلات) خلال 24 ساعة!", show_alert=True)
        edit_or_send(
            chat_id, mid,
            f"⚠️ عذراً، هذا الرقم استنفد الحد الأقصى المسموح به ({get_max_activations()} تفعيلات) خلال الـ 24 ساعة الماضية.",
            reply_markup=create_ooredoo_keyboard(chat_id)
        )
        return

    if call:
        bot.answer_callback_query(call.id, "⏳ جاري تفعيل إنترنت...")
    mid = edit_or_send(chat_id, mid, "⏳ جاري تفعيل إنترنت... 🚀")
    ok, result = ooredoo_activate_target_bundle(chat_id, msisdn, user)
    if ok:
        edit_or_send(
            chat_id, mid,
            ooredoo_universal_success_text(
                "هدية الإنترنت المجانية", data=result.get('size'), validity=result.get('validity')
            ),
            reply_markup=daily30_result_keyboard(), parse_mode='HTML'
        )
    else:
        edit_or_send(chat_id, mid, result, reply_markup=create_ooredoo_keyboard(chat_id))

    if ok:
        save_registered_number({
            "sender": msisdn,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "success", "user_id": chat_id, "type": "ooredoo"
        })
        send_ooredoo_log(from_user, result, msisdn, "هدية إنترنت 2 Go المجانية")


def _do_ooredoo_daily_gift(chat_id, from_user, call=None):
    user = ooredoo_get_user(chat_id)
    if not user:
        bot.send_message(chat_id, "❌ انتهت الجلسة، أرسل /start")
        return
    msisdn = user.get("msisdn")
    mid = call.message.message_id if call else None
    if call:
        bot.answer_callback_query(call.id, "🎁 جاري تفعيل الهدية...")
    mid = edit_or_send(chat_id, mid, "🎁 جاري تفعيل الهدية اليومية... 🎲")
    ok, result = ooredoo_activate_daily_gift(chat_id, msisdn, user)
    if ok:
        edit_or_send(
            chat_id, mid,
            ooredoo_universal_success_text(
                "الهدية اليومية", data=result.get('gift'),
                validity=(f"{result['hours']} ساعة" if result.get('hours') else None)
            ),
            reply_markup=daily30_result_keyboard(), parse_mode='HTML'
        )
        save_registered_number({
            "sender": msisdn,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "success", "user_id": chat_id, "type": "ooredoo_daily_gift"
        })
        send_ooredoo_daily_gift_log(from_user, result, msisdn)
    else:
        edit_or_send(chat_id, mid, result, reply_markup=create_daily_gift_keyboard(chat_id))


def daily30_details_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.row(InlineKeyboardButton("✅ تأكيد شراء العرض بـ 30 دج", callback_data="oo_daily30_buy", style="success"))
    kb.row(InlineKeyboardButton("🔙 رجوع إلى أوريدو", callback_data="back_to_main"))
    return kb


def daily30_result_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.row(InlineKeyboardButton("💙 تابع حساب المطور على فايسبوك", url=DEVELOPER_FACEBOOK_URL))
    kb.row(InlineKeyboardButton("🏠 عودة إلى الصفحة الرئيسية", callback_data="back_to_main"))
    return kb


def ooredoo_universal_success_text(offer_name, price=None, data=None, validity=None, extra=None):
    """قالب نجاح موحد لكل عروض أوريدو، بنفس تصميم رسالة Daily 30."""
    lines = ["<b>✅ تم تفعيل عرض بنجاح</b>", "", f"💎 {html.escape(str(offer_name or 'عرض أوريدو'))}"]
    if price:
        lines.append(f"💰 السعر: {html.escape(str(price))}")
    if data:
        lines.append(f"📶 {html.escape(str(data))}")
    if validity:
        lines.append(f"⏳ الصلاحية: {html.escape(str(validity))}")
    if extra:
        lines.append(f"🎁 {html.escape(str(extra))}")
    return "\n".join(lines)


def daily30_failure_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.row(InlineKeyboardButton("🔄 إعادة المحاولة", callback_data="oo_daily30_buy", style="primary"))
    kb.row(InlineKeyboardButton("🏠 عودة إلى الصفحة الرئيسية", callback_data="back_to_main"))
    return kb




def handle_ooredoo_daily30_view(call):
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get("operator") != "ooredoo" or not ooredoo_is_verified(chat_id):
        bot.answer_callback_query(call.id, "❌ يجب ربط حساب أوريدو والتحقق منه أولاً.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    text = (
        "💎 <b>عرض أوريدو Daily 30</b>\n\n"
        "💰 السعر: <b>30 دج</b>\n"
        "📶 الإنترنت: <b>200MB</b>\n"
        "📘 فايسبوك: <b>غير محدود</b>\n"
        "🐍 هدية: <b>Power Snake</b>\n\n"
        "اضغط على تأكيد الشراء لتنفيذ الطلب لدى خادم أوريدو."
    )
    edit_or_send(chat_id, call.message.message_id, text, reply_markup=daily30_details_keyboard(), parse_mode="HTML")


def _do_ooredoo_daily30_purchase(chat_id, from_user, call):
    user = ooredoo_get_user(chat_id)
    if not user or not user.get("access_token"):
        edit_or_send(chat_id, call.message.message_id,
                     "❌ جلسة أوريدو غير متوفرة أو منتهية. أعد توثيق حسابك ثم حاول مجدداً.",
                     reply_markup=create_ooredoo_keyboard(chat_id))
        return
    msisdn = user.get("msisdn")
    mid = edit_or_send(chat_id, call.message.message_id, "⏳ جارٍ إرسال طلب شراء عرض 30 دج إلى خادم أوريدو...")
    result = ooredoo_purchase_daily30(chat_id, msisdn, user)

    if isinstance(result, dict) and result.get("success"):
        success_text = ooredoo_universal_success_text(
            "عرض Daily 30", "30 دج", "200MB + فايسبوك غير محدود",
            extra="هدية Power Snake"
        )
        edit_or_send(chat_id, mid, success_text, reply_markup=daily30_result_keyboard(), parse_mode="HTML")
        save_registered_number({
            "sender": msisdn,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "success", "user_id": chat_id, "type": "ooredoo_daily30"
        })
        publish_unified_activation_result(
            "أوريدو", "Daily 30 | 30 دج | 200MB + فايسبوك غير محدود + Power Snake",
            msisdn, from_user, "استجابة الخادم: Purchase Success!"
        )
        return

    error = result.get("error") if isinstance(result, dict) else "unknown"
    if error in ("insufficient_balance", "not_eligible", "purchase_failed"):
        fail_text = (
            "❌ تعذر تفعيل عرض 30 دج.\n\n"
            "قد يكون السبب عدم كفاية الرصيد أو أن شريحتك لا تدعم هذا العرض.\n\n"
            "تحقق من رصيدك وأهلية الشريحة ثم حاول لاحقاً."
        )
    else:
        fail_text = ooredoo_activation_failure_text(
            error,
            result.get("http_code") if isinstance(result, dict) else None
        )

    edit_or_send(chat_id, mid, fail_text, reply_markup=daily30_failure_keyboard())


def handle_ooredoo_daily30_buy(call):
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get("operator") != "ooredoo":
        bot.answer_callback_query(call.id, "❌ اختر رقم أوريدو أولاً.", show_alert=True)
        return
    if not ooredoo_is_verified(chat_id):
        bot.answer_callback_query(call.id, "❌ يجب التحقق من ملكية الرقم أولاً.", show_alert=True)
        user_data[chat_id] = {"step": "await_verify", "offer": "ooredoo"}
        edit_or_send(chat_id, call.message.message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        return
    lock = _get_ooredoo_user_lock(chat_id)
    if not lock.acquire(blocking=False):
        bot.answer_callback_query(call.id, "⏳ هناك طلب جارٍ، انتظر قليلاً.")
        return
    try:
        bot.answer_callback_query(call.id, "⏳ جارٍ تنفيذ الشراء...")
        _do_ooredoo_daily30_purchase(chat_id, call.from_user, call)
    finally:
        lock.release()


def handle_ooredoo_daily_gift(call):
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'ooredoo':
        bot.answer_callback_query(call.id, "❌ انتهت الجلسة، أرسل /start", show_alert=True)
        return
    if not ooredoo_is_verified(chat_id):
        bot.answer_callback_query(call.id)
        user_data[chat_id] = {'step': 'await_verify', 'offer': 'ooredoo'}
        edit_or_send(chat_id, call.message.message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        return
    lock = _get_ooredoo_user_lock(chat_id)
    if not lock.acquire(blocking=False):
        bot.answer_callback_query(call.id, "⏳ انتظر قليلاً...")
        return
    try:
        _do_ooredoo_daily_gift(chat_id, call.from_user, call)
    finally:
        lock.release()


def handle_daily_gift_menu(call):
    """شاشة الهدية اليومية: شرح + زر الطلب + زر الحصول التلقائي."""
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'ooredoo':
        bot.answer_callback_query(call.id, "❌ انتهت الجلسة، أرسل /start", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    edit_or_send(chat_id, call.message.message_id, daily_gift_text(chat_id),
                 reply_markup=create_daily_gift_keyboard(chat_id))


def handle_daily_gift_toggle(call):
    """تفعيل/إيقاف الحصول التلقائي على الهدية اليومية لرقم المستخدم."""
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'ooredoo':
        bot.answer_callback_query(call.id, "❌ انتهت الجلسة، أرسل /start", show_alert=True)
        return
    if not ooredoo_is_verified(chat_id) or not ooredoo_get_user(chat_id):
        bot.answer_callback_query(call.id)
        user_data[chat_id] = {'step': 'await_verify', 'offer': 'ooredoo'}
        edit_or_send(chat_id, call.message.message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        return
    user = ooredoo_get_user(chat_id)
    new_state = not user.get("auto_gift")
    user["auto_gift"] = new_state
    if new_state:
        # إن فات موعد اليوم يبدأ من الغد، وإلا يُطلب تلقائياً عند حلول الموعد
        user["auto_gift_day"] = _today_str() if _auto_gift_time_passed_today() else ""
    ooredoo_save_user(chat_id, user)
    bot.answer_callback_query(
        call.id,
        "🟢 تم تفعيل الحصول التلقائي على الهدية اليومية" if new_state else "🔴 تم إيقاف الحصول التلقائي"
    )
    edit_or_send(chat_id, call.message.message_id, daily_gift_text(chat_id),
                 reply_markup=create_daily_gift_keyboard(chat_id))


# --- جدولة الهدية التلقائية: تتبّع يومي لكل مستخدم + إعادة المحاولة + تعويض إعادة التشغيل ---
AUTO_GIFT_CATCHUP_SEC = 3 * 3600   # إن كان البوت متوقفاً وقت الموعد، يُكمل الطلبات بعد عودته خلال 3 ساعات
AUTO_GIFT_MAX_TRIES = 3            # عدد المحاولات عند خطأ مؤقت من السيرفر
AUTO_GIFT_RETRY_SEC = 120          # الفاصل بين المحاولات
_auto_gift_state = {}              # chat_id -> {'day', 'tries', 'next'}
_auto_gift_inflight = set()
_auto_gift_guard = threading.Lock()


def _today_str():
    return datetime.now(BOT_TZ).strftime("%Y-%m-%d")


def _auto_gift_time_passed_today():
    h, mi = map(int, get_auto_gift_time().split(":"))
    now = datetime.now(BOT_TZ)
    return now >= now.replace(hour=h, minute=mi, second=0, microsecond=0)


def _auto_gift_mark_done(chat_id, day):
    user = ooredoo_get_user(chat_id)
    if user is not None:
        user["auto_gift_day"] = day
        ooredoo_save_user(chat_id, user)


def _auto_gift_run_one(chat_id, day):
    finished = True      # False = خطأ مؤقت، يُعاد لاحقاً
    last_msg = None
    try:
        lock = _get_ooredoo_user_lock(chat_id)
        if not lock.acquire(timeout=60):
            finished = False
            return
        try:
            user = ooredoo_get_user(chat_id)
            if not user or not user.get("auto_gift"):
                return
            msisdn = user.get("msisdn")
            ok, result = ooredoo_activate_daily_gift(chat_id, msisdn, user)
            if ok:
                bot.send_message(
                    chat_id,
                    ooredoo_universal_success_text(
                        "الهدية اليومية التلقائية", data=result.get('gift'),
                        validity=(f"{result['hours']} ساعة" if result.get('hours') else None)
                    ),
                    reply_markup=daily30_result_keyboard(), parse_mode='HTML'
                )
                save_registered_number({
                    "sender": msisdn,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "status": "success", "user_id": chat_id, "type": "ooredoo_daily_gift_auto"
                })
                try:
                    send_ooredoo_daily_gift_log(bot.get_chat(chat_id), result, msisdn)
                except Exception as log_error:
                    logging.error(f"تعذر تجهيز هوية مستخدم الهدية التلقائية: {log_error}")
            elif "مسبقاً" in str(result):
                pass   # استلمها يدوياً قبل الموعد: لا داعي لإزعاجه برسالة
            elif "السيرفر غير متاح" in str(result):
                finished = False
                last_msg = str(result)
            else:
                bot.send_message(chat_id, "🎁 الحصول التلقائي على الهدية اليومية\n\n" + str(result),
                                 reply_markup=create_daily_gift_keyboard(chat_id))
        finally:
            lock.release()
    except Exception as e:
        finished = False
        logging.error(f"خطأ في الهدية التلقائية للمستخدم {chat_id}: {e}", exc_info=True)
    finally:
        give_up = False
        with _auto_gift_guard:
            st = _auto_gift_state.get(chat_id)
            if not st or st["day"] != day:
                st = _auto_gift_state[chat_id] = {"day": day, "tries": 0, "next": 0}
            st["tries"] += 1
            if finished or st["tries"] >= AUTO_GIFT_MAX_TRIES:
                give_up = not finished
            else:
                st["next"] = time.time() + AUTO_GIFT_RETRY_SEC
            _auto_gift_inflight.discard(chat_id)
        if finished or give_up:
            try:
                _auto_gift_mark_done(chat_id, day)
                if give_up and last_msg:
                    bot.send_message(chat_id, "🎁 الحصول التلقائي على الهدية اليومية\n\n" + last_msg,
                                     reply_markup=create_daily_gift_keyboard(chat_id))
            except Exception as e:
                logging.error(f"خطأ في إنهاء الهدية التلقائية للمستخدم {chat_id}: {e}", exc_info=True)


def auto_gift_loop():
    """يفحص كل 20 ثانية: بعد حلول الوقت الذي حدده الأدمن يطلب الهدية لكل من فعّل الحصول التلقائي
    ولم تُنجَز هديته اليوم (تتبّع لكل مستخدم، فلا يضيع أحد عند إعادة تشغيل البوت)."""
    while True:
        try:
            now = datetime.now(BOT_TZ)
            h, mi = map(int, get_auto_gift_time().split(":"))
            scheduled = now.replace(hour=h, minute=mi, second=0, microsecond=0)
            today = now.strftime("%Y-%m-%d")
            delta = (now - scheduled).total_seconds()
            # auto_gift_last_run == اليوم تعني: الأدمن غيّر الوقت بعد فواته فيبدأ التطبيق من الغد
            if 0 <= delta < AUTO_GIFT_CATCHUP_SEC and get_auto_gift_last_run() != today:
                ts = time.time()
                for cid, u in list(ooredoo_data.items()):
                    if not isinstance(u, dict) or not u.get("auto_gift"):
                        continue
                    if u.get("auto_gift_day") == today:
                        continue
                    with _auto_gift_guard:
                        if cid in _auto_gift_inflight:
                            continue
                        st = _auto_gift_state.get(cid)
                        if st and st["day"] == today and st["next"] > ts:
                            continue
                        _auto_gift_inflight.add(cid)
                    run_async(_auto_gift_run_one, cid, today)
                    time.sleep(0.5)   # تباعد بسيط بين الطلبات
        except Exception as e:
            logging.error(f"خطأ في auto_gift_loop: {e}", exc_info=True)
        time.sleep(20)


def handle_ooredoo_activation(call):
    chat_id = call.message.chat.id
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'ooredoo':
        bot.answer_callback_query(call.id, "❌ انتهت الجلسة، أرسل /start", show_alert=True)
        return
    if not ooredoo_is_verified(chat_id):
        bot.answer_callback_query(call.id)
        user_data[chat_id] = {'step': 'await_verify', 'offer': 'ooredoo'}
        edit_or_send(chat_id, call.message.message_id, VERIFY_MSG, reply_markup=create_verify_keyboard())
        return
    perform_ooredoo_activation(chat_id, call.from_user, call)



# ==========================================
#          معالجات الأوامر
# ==========================================

@bot.message_handler(commands=['start'])
def send_welcome(message):
    try:
        if not hasattr(message, 'chat'):
            logging.error(f"تم استلام كائن غير صحيح: {type(message)}")
            return
        chat_id = message.chat.id
        if message.chat.type != 'private':
            return   # لا يتحدث في المجموعات/القنوات
        track_user(message.from_user)
        if is_user_blocked(chat_id):
            bot.send_message(chat_id, "⛔ تم تقييد استخدامك لهذا البوت. تواصل مع الدعم إذا كنت تعتقد أن ذلك حدث بالخطأ.")
            return
        start_parts = (message.text or "").split(maxsplit=1)
        if len(start_parts) == 2 and start_parts[1].startswith("ref_"):
            try:
                inviter = int(start_parts[1][4:])
                if register_referral(inviter, chat_id):
                    logging.info("تم تسجيل دعوة جديدة: %s -> %s", inviter, chat_id)
            except (TypeError, ValueError):
                pass

        # حتى لا يبقى المشرف عالقاً في وضع الإذاعة فتُعتبر رسائله محتوى بث
        if chat_id in ADMIN_IDS:
            save_broadcast_status({"is_broadcasting": False, "step": None})


        if not require_subscription(chat_id):
            return
        if not require_group_activity(chat_id, message.from_user.id):
            return


        # الخطوة الأولى دائماً: طلب رقم الهاتف
        ask_for_number(chat_id)
    except Exception as e:
        logging.error(f"خطأ في send_welcome: {e}")


@bot.message_handler(commands=['admin'])
def admin_command(message):
    try:
        chat_id = message.chat.id
        if message.chat.type != 'private':
            return
        if chat_id not in ADMIN_IDS:
            bot.send_message(chat_id, "⛔ عذراً، هذه الصفحة خاصة بالمشرفين فقط")
            return
        bot.send_message(chat_id, "⚙️ لوحة التحكم", reply_markup=admin_panel())
    except Exception as e:
        logging.error(f"خطأ في admin_command: {e}")

@bot.message_handler(commands=['developer'])
def developer_command(message):
    try:
        chat_id = message.chat.id
        if message.chat.type != 'private':
            return
        dev_info = f"👨‍💻 معلومات المطور\n\n📝 الاسم: {DEVELOPER_USERNAME}\n🆔 الآيدي: {DEVELOPER_ID}\n📱 التواصل: https://t.me/{DEVELOPER_USERNAME}\n\n✨ مهام المطور:\n• صيانة البوت\n• تحديث النظام\n• حل المشاكل التقنية\n• إضافة مميزات جديدة\n\n💬 للتواصل المباشر: @{DEVELOPER_USERNAME}"
        bot.send_message(chat_id, dev_info, disable_web_page_preview=True)
    except Exception as e:
        logging.error(f"خطأ في developer_command: {e}")


@bot.message_handler(commands=['cancel'])
def cancel_command(message):
    try:
        chat_id = message.chat.id
        if message.chat.type != 'private':
            return
        clear_flow(chat_id)
        bot.send_message(chat_id, "✅ تم إلغاء العملية بنجاح")
        send_welcome_message(chat_id)
    except Exception as e:
        logging.error(f"خطأ في cancel_command: {e}")



# ==========================================
#        نظام روليت المجموعة @osuim_bot2
# ==========================================
ROULETTE_GROUP = "@osuim_bot2"
ROULETTE_DB = data_file("roulette.sqlite3")
ROULETTE_LOCK = threading.RLock()
ROULETTE_REFRESH_EVERY_MESSAGES = 10
ROULETTE_MESSAGE_COUNTER = 0


def roulette_db():
    conn = sqlite3.connect(ROULETTE_DB, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS roulette_state (
            id INTEGER PRIMARY KEY CHECK(id=1),
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            prize TEXT NOT NULL,
            chat_id INTEGER NOT NULL,
            message_id INTEGER,
            status TEXT NOT NULL DEFAULT 'open',
            created_at REAL NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS roulette_participants (
            user_id INTEGER PRIMARY KEY,
            display_name TEXT NOT NULL,
            username TEXT,
            joined_at REAL NOT NULL
        )
    """)
    conn.commit()
    return conn


def roulette_get_state():
    with roulette_db() as conn:
        row = conn.execute("SELECT * FROM roulette_state WHERE id=1").fetchone()
        return dict(row) if row else None


def roulette_get_participants():
    with roulette_db() as conn:
        rows = conn.execute(
            "SELECT user_id, display_name, username FROM roulette_participants ORDER BY joined_at"
        ).fetchall()
        return [dict(row) for row in rows]


def roulette_render(state):
    participants = roulette_get_participants()
    lines = [
        "🎡 روليت RAOUF",
        "",
        f"🏆 المسابقة: {state['title']}",
        f"🎁 الجائزة: {state['prize']}",
        "",
        state["description"],
        "",
        f"👥 عدد المشاركين: {len(participants)}",
        "",
        "📋 قائمة المشاركين:"
    ]
    if participants:
        # حدّ القائمة حتى لا تتجاوز رسالة تيليجرام الحد الأقصى.
        shown = participants[:45]
        for index, participant in enumerate(shown, 1):
            name = participant["display_name"]
            username = participant.get("username")
            suffix = f" (@{username})" if username else ""
            lines.append(f"{index}. {name}{suffix}")
        if len(participants) > len(shown):
            lines.append(f"... و{len(participants) - len(shown)} مشاركاً آخر")
    else:
        lines.append("لا يوجد مشاركون حتى الآن. اضغط زر المشاركة للانضمام!")
    if state.get("status") == "open":
        lines.extend(["", "⏳ التسجيل مفتوح — يتم تحديث هذه الرسالة كل دقيقة."])
    return "\n".join(lines), participants


def roulette_keyboard(status="open"):
    markup = InlineKeyboardMarkup(row_width=1)
    if status == "open":
        markup.row(InlineKeyboardButton("🎟️ مشاركة في RAOUF", callback_data="roulette:join"))
        markup.row(InlineKeyboardButton("🎡 بدء RAOUF", callback_data="roulette:start"))
        markup.row(InlineKeyboardButton("⏸️ إيقاف الروليت مؤقتاً", callback_data="roulette:pause"))
    elif status == "paused":
        markup.row(InlineKeyboardButton("▶️ استئناف الروليت", callback_data="roulette:resume"))
    return markup


def roulette_publish_new_message(state, delete_old=True):
    """استبدال رسالة الروليت دون ترك نسخ قديمة في المجموعة."""
    text, _ = roulette_render(state)
    old_id = state.get("message_id")

    # احذف الرسالة القديمة أولاً. إذا تعذر الحذف، حدّثها في مكانها
    # بدلاً من إرسال رسالة ثانية وترك الرسالة السابقة في المجموعة.
    if delete_old and old_id:
        try:
            bot.delete_message(state["chat_id"], old_id)
        except Exception as delete_exc:
            logging.warning(
                "تعذر حذف رسالة الروليت القديمة (%s)، ستتم محاولة تحديثها مكانها.",
                type(delete_exc).__name__
            )
            try:
                bot.edit_message_text(
                    text, state["chat_id"], old_id,
                    reply_markup=roulette_keyboard(state.get("status", "open")),
                    disable_web_page_preview=True
                )
                return old_id
            except Exception as edit_exc:
                logging.error(
                    "تعذر حذف أو تحديث رسالة الروليت القديمة: %s",
                    type(edit_exc).__name__
                )
                raise RuntimeError(
                    "تعذر حذف رسالة الروليت السابقة أو تحديثها. "
                    "تأكد من صلاحيات البوت كمشرف مع صلاحية حذف الرسائل."
                ) from edit_exc

    sent = bot.send_message(
        state["chat_id"], text,
        reply_markup=roulette_keyboard(state.get("status", "open")),
        disable_web_page_preview=True
    )
    with roulette_db() as conn:
        conn.execute("UPDATE roulette_state SET message_id=? WHERE id=1", (sent.message_id,))
        conn.commit()
    return sent.message_id


def roulette_create(chat_id, title, description, prize):
    group = bot.get_chat(ROULETTE_GROUP)
    if group.type not in ("group", "supergroup"):
        raise RuntimeError("الوجهة المحددة ليست مجموعة تيليجرام.")
    me = bot.get_me()
    member = bot.get_chat_member(group.id, me.id)
    if member.status not in ("administrator", "creator"):
        raise RuntimeError("يجب ترقية البوت إلى مشرف في @osuim_bot2.")
    if not getattr(member, "can_delete_messages", False):
        raise RuntimeError("يجب منح البوت صلاحية حذف الرسائل حتى يستبدل رسالة الروليت القديمة.")

    with ROULETTE_LOCK:
        old = roulette_get_state()
        old_message_id = old.get("message_id") if old else None
        with roulette_db() as conn:
            conn.execute("DELETE FROM roulette_participants")
            conn.execute("""
                INSERT OR REPLACE INTO roulette_state
                (id,title,description,prize,chat_id,message_id,status,created_at)
                VALUES (1,?,?,?,?,?,'open',?)
            """, (title, description, prize, group.id, old_message_id, time.time()))
            conn.commit()
        state = roulette_get_state()
        roulette_publish_new_message(state, delete_old=True)
    return group


def roulette_join(call):
    state = roulette_get_state()
    if not state or state.get("status") != "open":
        bot.answer_callback_query(call.id, "الروليت متوقفة مؤقتاً أو لا توجد مسابقة مفتوحة.", show_alert=True)
        return
    if call.message.message_id != state.get("message_id"):
        bot.answer_callback_query(call.id, "هذه رسالة روليت قديمة؛ استخدم الرسالة الحالية.", show_alert=True)
        return
    if call.message.chat.id != int(state["chat_id"]):
        bot.answer_callback_query(call.id, "هذه الروليت لم تعد نشطة.", show_alert=True)
        return
    user = call.from_user
    display_name = " ".join(
        part for part in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if part
    ) or f"مستخدم {user.id}"
    with ROULETTE_LOCK, roulette_db() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO roulette_participants(user_id,display_name,username,joined_at) VALUES(?,?,?,?)",
            (user.id, display_name, getattr(user, "username", None), time.time())
        )
        conn.commit()
        added = cur.rowcount > 0
    bot.answer_callback_query(call.id, "✅ تمت إضافتك إلى الروليت!" if added else "أنت مسجل بالفعل في هذه الروليت.")
    # تحديث فوري لعدد المشاركين والقائمة، دون انتظار الدقيقة التالية.
    try:
        fresh = roulette_get_state()
        if fresh and fresh.get("message_id") == call.message.message_id:
            text, _ = roulette_render(fresh)
            bot.edit_message_text(
                text, fresh["chat_id"], fresh["message_id"],
                reply_markup=roulette_keyboard("open"),
                disable_web_page_preview=True
            )
    except Exception as exc:
        logging.warning("تعذر تحديث رسالة الروليت بعد المشاركة: %s", type(exc).__name__)


def roulette_start(call):
    state = roulette_get_state()
    if not state or state.get("status") != "open":
        bot.answer_callback_query(call.id, "الروليت متوقفة مؤقتاً أو لا توجد مسابقة مفتوحة.", show_alert=True)
        return
    if call.message.message_id != state.get("message_id"):
        bot.answer_callback_query(call.id, "هذه رسالة روليت قديمة؛ استخدم الرسالة الحالية.", show_alert=True)
        return
    if call.from_user.id not in ADMIN_IDS:
        bot.answer_callback_query(call.id, "بدء الروليت للمشرف فقط.", show_alert=True)
        return
    participants = roulette_get_participants()
    if not participants:
        bot.answer_callback_query(call.id, "لا يوجد مشاركون بعد.", show_alert=True)
        return
    winner = __import__("random").choice(participants)
    with ROULETTE_LOCK, roulette_db() as conn:
        conn.execute("UPDATE roulette_state SET status='finished' WHERE id=1")
        conn.commit()
    winner_name = winner["display_name"]
    winner_user = f"@{winner['username']}" if winner.get("username") else f"ID: {winner['user_id']}"
    result_text = (
        "🏁 انتهت روليت RAOUF!\n\n"
        f"🏆 المسابقة: {state['title']}\n"
        f"🎁 الجائزة: {state['prize']}\n"
        f"🎉 الفائز: {winner_name}\n"
        f"👤 الحساب: {winner_user}\n"
        f"👥 عدد المشاركين: {len(participants)}\n\n"
        "مبروك للفائز! ❤️"
    )
    try:
        bot.delete_message(state["chat_id"], state["message_id"])
    except Exception:
        pass
    sent = bot.send_message(state["chat_id"], result_text)
    with roulette_db() as conn:
        conn.execute("UPDATE roulette_state SET message_id=? WHERE id=1", (sent.message_id,))
        conn.commit()
    bot.answer_callback_query(call.id, "تم السحب وإعلان الفائز!")


def roulette_pause_or_resume(call, new_status):
    if call.from_user.id not in ADMIN_IDS:
        bot.answer_callback_query(call.id, "هذا الإجراء للمشرف فقط.", show_alert=True)
        return
    with ROULETTE_LOCK:
        state = roulette_get_state()
        if not state or state.get("status") not in ("open", "paused"):
            bot.answer_callback_query(call.id, "لا توجد روليت نشطة.", show_alert=True)
            return
        if call.message.message_id != state.get("message_id"):
            bot.answer_callback_query(call.id, "هذه رسالة قديمة.", show_alert=True)
            return
        with roulette_db() as conn:
            conn.execute("UPDATE roulette_state SET status=? WHERE id=1", (new_status,))
            conn.commit()
        state = roulette_get_state()
        text, _ = roulette_render(state)
        if new_status == "paused":
            text += "\n\n⏸️ التسجيل متوقف مؤقتاً بأمر المشرف. لن يتم قبول مشاركات جديدة."
            answer = "تم إيقاف الروليت مؤقتاً."
        else:
            text += "\n\n▶️ تم استئناف التسجيل."
            answer = "تم استئناف الروليت."
        try:
            bot.edit_message_text(
                text, state["chat_id"], state["message_id"],
                reply_markup=roulette_keyboard(new_status),
                disable_web_page_preview=True
            )
        except Exception as exc:
            logging.error("تعذر تحديث حالة الروليت: %s", type(exc).__name__)
        bot.answer_callback_query(call.id, answer)


def roulette_count_group_message(message):
    """استبدل رسالة الروليت بعد كل 10 رسائل مستخدمين في المجموعة، لا حسب الوقت."""
    global ROULETTE_MESSAGE_COUNTER
    if not message or not message.chat:
        return
    if not message.from_user or getattr(message.from_user, "is_bot", False):
        return
    with ROULETTE_LOCK:
        state = roulette_get_state()
        if not state or state.get("status") != "open":
            return
        ROULETTE_MESSAGE_COUNTER += 1
        if ROULETTE_MESSAGE_COUNTER < ROULETTE_REFRESH_EVERY_MESSAGES:
            return
        ROULETTE_MESSAGE_COUNTER = 0
        try:
            roulette_publish_new_message(state, delete_old=True)
        except Exception:
            logging.exception("فشل استبدال رسالة الروليت بعد 10 رسائل")


@bot.message_handler(commands=["roulette"])
def roulette_admin_command(message):
    if message.chat.type != "private" or message.from_user.id not in ADMIN_IDS:
        return
    user_data[message.chat.id] = {"action": "roulette_wait_title"}
    bot.send_message(
        message.chat.id,
        "🎡 إنشاء روليت جديدة\n\nأرسل عنوان المسابقة الآن.",
        reply_markup=admin_cancel_keyboard()
    )


# ==========================================
#          معالج الرسائل الرئيسي
# ==========================================

@bot.message_handler(func=lambda message: True)
def handle_messages(message):
    try:
        chat_id = message.chat.id
        if message.chat.type != 'private':
            # تحديث رسالة الروليت بعد كل 10 رسائل بشرية في مجموعة المسابقة فقط.
            try:
                active_roulette = roulette_get_state()
                if active_roulette and message.chat.id == int(active_roulette["chat_id"]):
                    roulette_count_group_message(message)
            except Exception as roulette_count_exc:
                logging.debug("roulette message counter: %s", type(roulette_count_exc).__name__)
            # في المجموعات: إذا أرسل المستخدم رقماً يُحذف ويُطلب منه استخدام البوت في الخاص
            if message.chat.type in ('group', 'supergroup'):
                try:
                    if (getattr(message.chat, "username", None) or "").lower() == GROUP_VERIFICATION_USERNAME:
                        if message.from_user and not getattr(message.from_user, "is_bot", False):
                            mark_group_activity(message.from_user.id)
                    if capture_channel_group(message):
                        return
                    if capture_vote_group(message):
                        return
                    process_vote_message(message)
                except Exception as e:
                    logging.error(f"خطأ في تسجيل التصويت: {e}")
                if is_vote_chat(chat_id):
                    return   # مجموعات التصويتات: البوت لا يتحدث ولا يتدخل فيها أبداً
                group_text = (message.text or "").strip()
                if group_text and len(group_text) <= 20 and parse_phone(group_text):
                    try:
                        bot.delete_message(chat_id, message.message_id)
                    except Exception as e:
                        logging.warning(f"تعذر حذف رسالة الرقم في المجموعة (يجب أن يكون البوت مشرفاً بصلاحية الحذف): {e}")
                    try:
                        user = message.from_user
                        name = html.escape(user.first_name or "عزيزي المستخدم")
                        bot.send_message(
                            chat_id,
                            f"⚠️ <a href=\"tg://user?id={user.id}\">{name}</a>، يرجى استخدام البوت في الخاص فقط.",
                            parse_mode='HTML',
                            reply_markup=get_open_bot_button()
                        )
                    except Exception as e:
                        logging.error(f"خطأ في إرسال تنبيه المجموعة: {e}")
            return   # لا يتحدث في المجموعات/القنوات
        text = message.text.strip() if message.text else ""
        track_user(message.from_user)
        if chat_id not in ADMIN_IDS:
            if not require_subscription(chat_id):
                return
            if not require_group_activity(chat_id, message.from_user.id):
                return
        if chat_id not in ADMIN_IDS and is_user_blocked(chat_id):
            bot.send_message(chat_id, "⛔ تم تقييد استخدامك لهذا البوت. تواصل مع الدعم إذا كنت تعتقد أن ذلك حدث بالخطأ.")
            return

        # معالجة أوامر الإذاعة للمشرفين
        if chat_id in ADMIN_IDS:
            current_action = (user_data.get(chat_id) or {}).get("action")
            if current_action == "waiting_new_admin_id":
                if message.from_user.id != DEVELOPER_ID:
                    user_data.pop(chat_id, None)
                    bot.send_message(chat_id, "⛔ لا تملك صلاحية إضافة مشرفين.")
                    return
                normalized_id = (text or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
                if not normalized_id.isdigit() or int(normalized_id) <= 0:
                    bot.send_message(chat_id, "⚠️ أرسل User ID صحيحاً بالأرقام فقط.")
                    return
                new_admin_id = int(normalized_id)
                if new_admin_id == DEVELOPER_ID:
                    user_data.pop(chat_id, None)
                    bot.send_message(chat_id, "ℹ️ هذا الحساب هو المالك الأساسي بالفعل.", reply_markup=admin_panel())
                    return
                try:
                    saved_ids = load_extra_admins()
                    if new_admin_id not in saved_ids:
                        saved_ids.append(new_admin_id)
                        save_extra_admins(saved_ids)
                    if new_admin_id not in ADMIN_IDS:
                        ADMIN_IDS.append(new_admin_id)
                    user_data.pop(chat_id, None)
                    bot.send_message(
                        chat_id,
                        f"✅ تمت إضافة الأدمن بنجاح.\\n🆔 المعرف: <code>{new_admin_id}</code>\\n\\n"
                        "يمكنه الآن فتح لوحة الإدارة بإرسال /admin إلى البوت.",
                        parse_mode="HTML",
                        reply_markup=admin_panel()
                    )
                    try:
                        bot.send_message(
                            new_admin_id,
                            "✅ تم منحك صلاحية أدمن في البوت.\\nأرسل /admin لفتح لوحة الإدارة.",
                            reply_markup=admin_panel()
                        )
                    except Exception as notify_exc:
                        logging.info("تعذر إشعار الأدمن الجديد مباشرة: %s", type(notify_exc).__name__)
                except Exception as save_exc:
                    logging.exception("فشل حفظ الأدمن الجديد")
                    bot.send_message(chat_id, "❌ تعذرت إضافة الأدمن بسبب خطأ أثناء الحفظ.")
                return

            if current_action == "roulette_wait_title":
                if not text or len(text) > 120:
                    bot.send_message(chat_id, "⚠️ أرسل عنواناً واضحاً لا يتجاوز 120 حرفاً.")
                    return
                user_data[chat_id] = {"action": "roulette_wait_description", "roulette_title": text}
                bot.send_message(chat_id, "📝 أرسل وصف المسابقة أو شروط المشاركة.")
                return
            if current_action == "roulette_wait_description":
                if not text or len(text) > 900:
                    bot.send_message(chat_id, "⚠️ أرسل وصفاً لا يتجاوز 900 حرف.")
                    return
                state = user_data.get(chat_id) or {}
                user_data[chat_id] = {
                    "action": "roulette_wait_prize",
                    "roulette_title": state.get("roulette_title", ""),
                    "roulette_description": text
                }
                bot.send_message(chat_id, "🎁 أرسل الجائزة التي سيفوز بها الفائز.")
                return
            if current_action == "roulette_wait_prize":
                if not text or len(text) > 200:
                    bot.send_message(chat_id, "⚠️ أرسل وصف جائزة لا يتجاوز 200 حرف.")
                    return
                state = user_data.get(chat_id) or {}
                try:
                    group = roulette_create(
                        chat_id,
                        state.get("roulette_title", "مسابقة"),
                        state.get("roulette_description", ""),
                        text
                    )
                    user_data.pop(chat_id, None)
                    bot.send_message(
                        chat_id,
                        f"✅ تم نشر الروليت في المجموعة {ROULETTE_GROUP}.\n"
                        "🔄 ستُستبدل الرسالة كل دقيقة مع الاحتفاظ بجميع المشاركين.\n"
                        "🆕 عند إنشاء روليت جديدة سيبدأ التسجيل من الصفر."
                    )
                except Exception as exc:
                    logging.error("فشل إنشاء الروليت: %s", exc, exc_info=True)
                    bot.send_message(chat_id, f"❌ تعذر نشر الروليت: {str(exc)[:250]}")
                return
            if current_action == "waiting_admin_proxy_value":
                normalized = normalize_admin_proxy(text)
                # دعم التنسيق التقليدي host:port:user:password وتحويله إلى URL.
                if not normalized and text.count(":") >= 3 and "://" not in text:
                    parts = text.split(":", 3)
                    if len(parts) == 4 and parts[1].isdigit():
                        normalized = "http://" + urllib.parse.quote(parts[2], safe="") + ":" + urllib.parse.quote(parts[3], safe="") + "@" + parts[0] + ":" + parts[1]
                if not normalized:
                    bot.send_message(chat_id, "⚠️ صيغة البروكسي غير صحيحة. أعد الإرسال بصيغة صحيحة.", reply_markup=admin_cancel_keyboard())
                    return
                user_data[chat_id] = {"action": "waiting_admin_proxy_expiry", "proxy_url": normalized}
                bot.send_message(chat_id, "⏳ أرسل تاريخ انتهاء الصلاحية بصيغة YYYY-MM-DD أو أرسل (بدون) إذا كانت غير محددة.", reply_markup=admin_cancel_keyboard())
                return

            if current_action == "waiting_admin_proxy_expiry":
                state = user_data.get(chat_id, {})
                expiry = None
                if text.strip().lower() not in ("بدون", "لا", "none", "no"):
                    try:
                        expiry = datetime.strptime(text.strip(), "%Y-%m-%d").replace(hour=23, minute=59, second=59).isoformat()
                    except ValueError:
                        bot.send_message(chat_id, "⚠️ التاريخ غير صحيح. أرسله هكذا: 2027-12-31 أو اكتب (بدون).", reply_markup=admin_cancel_keyboard())
                        return
                proxy_url = state.get("proxy_url", "")
                parsed_proxy = urllib.parse.urlsplit(proxy_url)
                items = load_admin_proxies()
                if any(x.get("url") == proxy_url for x in items):
                    user_data.pop(chat_id, None)
                    bot.send_message(chat_id, "ℹ️ هذا البروكسي مضاف مسبقاً.", reply_markup=proxy_admin_menu())
                    return
                items.append({
                    "url": proxy_url,
                    "host": parsed_proxy.hostname or "غير معروف",
                    "expires_at": expiry,
                    "status": "لم يُفحص",
                    "added_at": datetime.now().isoformat(timespec="seconds")
                })
                save_admin_proxies(items)
                user_data.pop(chat_id, None)
                bot.send_message(chat_id, "✅ تمت إضافة البروكسي وحفظه بنجاح.", reply_markup=proxy_admin_menu())
                return

            admin_action = (user_data.get(chat_id) or {}).get('action')
            if admin_action == 'waiting_support_reply':
                ticket_id = int((user_data.get(chat_id) or {}).get('ticket_id', 0))
                ticket = get_support_ticket(ticket_id)
                if not ticket:
                    user_data.pop(chat_id, None)
                    bot.send_message(chat_id, "⚠️ البلاغ غير موجود.", reply_markup=admin_panel())
                    return
                reply_text = (message.text or message.caption or "").strip()
                if not reply_text:
                    bot.send_message(chat_id, "⚠️ أرسل الرد كنص.", reply_markup=admin_cancel_keyboard())
                    return
                finish_support_ticket(ticket_id, "replied", reply_text)
                user_data.pop(chat_id, None)
                try:
                    bot.send_message(ticket['user_id'], f"📩 <b>رد الإدارة على البلاغ #{ticket_id}</b>\n\n{html.escape(reply_text)}", parse_mode='HTML')
                except Exception as exc:
                    logging.warning("تعذر إرسال رد البلاغ للمستخدم %s: %s", ticket['user_id'], exc)
                bot.send_message(chat_id, f"✅ تم إرسال الرد على البلاغ #{ticket_id}.", reply_markup=admin_panel())
                return

            broadcast_status = load_broadcast_status()
            
            if broadcast_status.get("step") == "waiting_url_text":
                broadcast_status["button_text"] = text
                broadcast_status["step"] = "waiting_url"
                save_broadcast_status(broadcast_status)
                bot.send_message(chat_id, "🔗 أرسل رابط الزر:")
                return
                
            elif broadcast_status.get("step") == "waiting_url":
                temp_broadcast['buttons'].append({
                    'type': 'url',
                    'text': broadcast_status.get('button_text', 'زر'),
                    'data': text
                })
                broadcast_status["step"] = None
                save_broadcast_status({"is_broadcasting": True, "step": None})
                markup = create_broadcast_buttons_menu()
                bot.send_message(
                    chat_id,
                    f"✅ تم إضافة الزر: {text}\n\nيمكنك إضافة المزيد من الأزرار أو بدء الإرسال:",
                    reply_markup=markup
                )
                return
                
            elif broadcast_status.get("is_broadcasting") and broadcast_status.get("step") is None:
                if message.text:
                    temp_broadcast['content_type'] = 'text'
                    temp_broadcast['content'] = text
                    temp_broadcast['caption'] = None
                elif message.photo:
                    temp_broadcast['content_type'] = 'photo'
                    temp_broadcast['content'] = message.photo[-1].file_id
                    temp_broadcast['caption'] = message.caption if message.caption else None
                elif message.video:
                    temp_broadcast['content_type'] = 'video'
                    temp_broadcast['content'] = message.video.file_id
                    temp_broadcast['caption'] = message.caption if message.caption else None
                else:
                    return
                markup = create_broadcast_buttons_menu()
                bot.send_message(
                    chat_id,
                    f"✅ تم حفظ المحتوى!\n{broadcast_mode_label()}\n\nيمكنك الآن إضافة أزرار أو بدء الإرسال مباشرة:",
                    reply_markup=markup
                )
                return

        # كلمة تصويت منشور قناة تُرسل للبوت في الخاص
        if text and record_channel_vote(chat_id, text):
            bot.send_message(chat_id, "✅ تم تسجيل تصويتك")
            if require_subscription(chat_id):
                send_welcome_message(chat_id, with_welcome=True)
            return

        # وضع الصيانة العام: يبقى الاشتراك/التصويت إجبارياً ثم تظهر رسالة الصيانة (المشرف مستثنى)
        if chat_id not in ADMIN_IDS and is_maintenance():
            require_subscription(chat_id)
            return

        # ==========================================
        # استقبال بلاغ الصيانة قبل تطبيق حاجز الصيانة على رسائل الشبكة.
        # ==========================================
        st = user_data.get(chat_id) or {}
        step = st.get('step')
        if step == "maintenance_report":
            if message.content_type not in ("text", "photo", "document"):
                bot.send_message(chat_id, "⚠️ أرسل البلاغ كنص أو صورة أو ملف.")
                return
            operator = st.get("operator")
            ticket_id = create_support_ticket(message)
            user_data.pop(chat_id, None)
            bot.send_message(chat_id, f"✅ تم إرسال بلاغك بخصوص قسم {operator_label} إلى المطور. رقم البلاغ: #{ticket_id}")
            uname = f"@{message.from_user.username}" if message.from_user.username else "بدون يوزر"
            for admin_id in ADMIN_IDS:
                try:
                    admin_text = (f"📨 <b>بلاغ صيانة جديد #{ticket_id}</b>\n"
                                  f"القسم: {operator_label}\n"
                                  f"المستخدم: <code>{chat_id}</code>\n{html.escape(uname)}\n\n"
                                  f"{html.escape(message.text or message.caption or '[مرفق]')}")
                    bot.send_message(admin_id, admin_text, parse_mode="HTML", reply_markup=support_ticket_keyboard(ticket_id))
                    if message.content_type in ("photo", "document"):
                        bot.forward_message(admin_id, chat_id, message.message_id)
                except Exception as exc:
                    logging.warning("تعذر إرسال بلاغ الصيانة إلى الأدمن %s: %s", admin_id, exc)
            return

        # صيانة الشبكة الخاصة بالمستخدم: نكتشف الشبكة من الرقم الجاري إدخاله أيضاً.
        if chat_id not in ADMIN_IDS:
            operator = get_user_operator(chat_id)
            pending_phone = st.get("phone")
            if not operator and pending_phone:
                pending_info = parse_phone(pending_phone)
                operator = pending_info.get("operator") if pending_info else None
            if not operator and step == "waiting_number" and text:
                incoming_info = parse_phone(text)
                operator = incoming_info.get("operator") if incoming_info else None
            if operator and is_operator_maintenance(operator):
                send_maintenance(chat_id, operator=operator)
                return

        # ==========================================
        # خطوات المستخدم: الرقم أولاً ثم الكود
        # ==========================================

        if step == 'mgm_invite_phone':
            if not text:
                bot.send_message(chat_id, "⚠️ أرسل رقم جيزي بصيغة 07XXXXXXXX.")
                return
            run_async(djz_mgm_invite_send, chat_id, text)
            return

        if step == 'support_ticket':
            if message.content_type not in ('text', 'photo', 'document'):
                bot.send_message(chat_id, "⚠️ أرسل البلاغ كنص أو صورة أو ملف.")
                return
            ticket_id = create_support_ticket(message)
            user_data.pop(chat_id, None)
            bot.send_message(chat_id, f"✅ تم استلام بلاغك بنجاح.\n🎫 رقم البلاغ: <b>#{ticket_id}</b>\nسيصلك رد الإدارة هنا.", parse_mode='HTML')
            uname = f"@{message.from_user.username}" if message.from_user.username else "بدون يوزر"
            for admin_id in ADMIN_IDS:
                try:
                    admin_text = (f"📨 <b>بلاغ دعم جديد #{ticket_id}</b>\nالمستخدم: <code>{chat_id}</code>\n"
                                  f"{html.escape(uname)}\n\n{html.escape(message.text or message.caption or '[مرفق]')}")
                    bot.send_message(admin_id, admin_text, parse_mode='HTML', reply_markup=support_ticket_keyboard(ticket_id))
                    if message.content_type in ('photo', 'document'):
                        bot.forward_message(admin_id, chat_id, message.message_id)
                except Exception as exc:
                    logging.warning("تعذر إرسال البلاغ إلى المشرف %s: %s", admin_id, exc)
            return

        if step == "djz_auto_time":
            _djz_auto_save_time(chat_id, text)
            return

        if step == 'waiting_number':
            if require_subscription(chat_id):
                handle_number_input(chat_id, text)
            return

        if step == 'djezzy_otp':
            handle_djezzy_otp_input(chat_id, text)
            return

        if step == 'paid_djezzy_otp':
            handle_paid_djezzy_otp(chat_id, text)
            return

        if step == 'ooredoo_otp':
            run_async(handle_ooredoo_otp, chat_id, text, message.from_user)
            return

        if step == 'ooredoo_sending':
            bot.send_message(chat_id, "⏳ جاري إرسال رمز التحقق، يرجى الانتظار...")
            return

        # ==========================================
        # معالجة إضافة القنوات والبوتات (للمشرفين)
        # ==========================================

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_log_chat':
            fwd = extract_forwarded_chat(message)
            ref = fwd.id if fwd else parse_chat_ref(text)
            if ref is None:
                bot.send_message(chat_id, "⚠️ مدخل غير صالح\n\nأرسل @يوزر أو رابط t.me أو آيدي رقمي (مثل -100123...) أو وجّه رسالة من القناة/المجموعة.",
                                 reply_markup=admin_cancel_keyboard())
                return
            chat, err = validate_log_chat(ref)
            if err:
                bot.send_message(chat_id, err, reply_markup=admin_cancel_keyboard())
                return
            apply_log_chat(chat_id, chat)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_vote_post':
            post_link = parse_post_link(text)
            if not post_link:
                bot.send_message(chat_id, "⚠️ رابط غير صالح\n\nأرسل رابط منشور التصويت في القناة (يجب أن يحتوي رقم المنشور)، مثل:\nhttps://t.me/channelname/123\nhttps://t.me/c/1234567890/123",
                                 reply_markup=admin_cancel_keyboard())
                return
            user_data[chat_id] = {'action': 'waiting_vote_link', 'post_link': post_link}
            bot.send_message(chat_id, "✅ تم حفظ رابط المنشور\n\n🔗 أرسل الآن رابط مجموعة التحقق (المجموعة التي يكتب فيها المستخدم الكلمة بعد التصويت):\nhttps://t.me/groupname\nرابط دعوة (t.me/+xxxx) مدعوم أيضاً.\n\nيجب أن يكون البوت عضواً في المجموعة (يفضّل مشرفاً).",
                             reply_markup=admin_cancel_keyboard(), disable_web_page_preview=True)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_vote_capture':
            if not re.fullmatch(r'-100\d+', text or ''):
                bot.send_message(chat_id, "⏳ بانتظار رسالة منك داخل المجموعة، أو أرسل آيدي المجموعة (مثل -100123...).",
                                 reply_markup=admin_cancel_keyboard())
                return
            chat, warn, err = validate_vote_group(int(text))
            if err:
                bot.send_message(chat_id, err, reply_markup=admin_cancel_keyboard())
                return
            begin_vote_word_step(chat_id, user_data[chat_id]['link'], chat, warn)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_vote_link':
            ref, link = parse_vote_link(text)
            if ref is None:
                bot.send_message(chat_id, "⚠️ رابط غير صالح\n\nأرسل رابط مجموعة التحقق، مثل:\nhttps://t.me/groupname\nhttps://t.me/c/1234567890/123",
                                 reply_markup=admin_cancel_keyboard())
                return
            if isinstance(ref, tuple):    # رابط دعوة: لا يكشف معرّف المجموعة
                user_data[chat_id] = {'action': 'waiting_vote_capture', 'link': link,
                                      'post_link': (user_data.get(chat_id) or {}).get('post_link')}
                bot.send_message(chat_id, "🔐 هذا رابط دعوة\n\nلأتعرّف على المجموعة:\n1 • أضف البوت إلى المجموعة (يفضّل مشرفاً)\n2 • اكتب أي رسالة داخل المجموعة من حسابك (غير مجهول)\n\nسأتعرّف عليها بصمت دون أي رد في المجموعة. أو أرسل هنا آيدي المجموعة (-100...).",
                                 reply_markup=admin_cancel_keyboard())
                return
            chat, warn, err = validate_vote_group(ref)
            if err:
                bot.send_message(chat_id, err, reply_markup=admin_cancel_keyboard())
                return
            begin_vote_word_step(chat_id, link, chat, warn)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_vote_word':
            if not message.text or not normalize_word(text) or len(text) > 50:
                bot.send_message(chat_id, "⚠️ كلمة غير صالحة\n\nأرسل كلمة نصية قصيرة (حتى 50 حرفاً).", reply_markup=admin_cancel_keyboard())
                return
            st_vote = user_data.pop(chat_id)
            st_vote['word'] = text
            if st_vote.get('kind') != 'channel':
                st_vote['action'] = 'waiting_vote_anchor'
                user_data[chat_id] = st_vote
                opts = "↩️ أرسل رابط الرسالة داخل المجموعة التي يجب على المستخدم الرد عليها بالكلمة (مثل https://t.me/c/1234567890/45)\n"
                if st_vote.get('post_link'):
                    opts += "📌 أو أرسل: المنشور — ليُشترط الرد على النسخة المحوّلة من منشور القناة داخل المجموعة (تعمل إن كانت المجموعة هي مجموعة نقاش القناة)\n"
                opts += "⏭ أو أرسل: تخطي — لقبول الكلمة من أي رسالة في المجموعة بدون اشتراط الرد"
                bot.send_message(chat_id, "🔒 شرط الرد (اختياري)\n\nالخطوة الأخيرة\n" + opts,
                                 reply_markup=admin_cancel_keyboard(), disable_web_page_preview=True)
                return
            finish_vote_creation(chat_id, st_vote, None)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_vote_anchor':
            st_vote = user_data.get(chat_id)
            raw = (text or "").strip()
            anchor = None
            if raw in ('تخطي', 'تخطى', '-'):
                anchor = None
            elif raw == 'المنشور':
                if not st_vote.get('post_link'):
                    bot.send_message(chat_id, "⚠️ هذا الخيار متاح فقط عند ربط منشور قناة. أرسل رابط رسالة أو تخطي.",
                                     reply_markup=admin_cancel_keyboard())
                    return
                pchat, pmid = parse_post_origin(st_vote['post_link'])
                anchor = {'anchor_mode': 'post', 'post_chat': pchat, 'post_msg_id': pmid, 'anchor_id': None}
            else:
                anchor, err = build_anchor_from_link(st_vote['group_id'], raw)
                if err:
                    bot.send_message(chat_id, err, reply_markup=admin_cancel_keyboard())
                    return
            user_data.pop(chat_id, None)
            finish_vote_creation(chat_id, st_vote, anchor)
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_max_activations':
            value = parse_max_activations(text)
            if value is None:
                bot.send_message(chat_id, f"⚠️ قيمة غير صالحة\n\nأرسل رقماً صحيحاً من 1 إلى {MAX_ACTIVATIONS_LIMIT}.",
                                 reply_markup=admin_cancel_keyboard())
                return
            set_max_activations(value)
            user_data.pop(chat_id, None)
            bot.send_message(chat_id, f"✅ تم تحديث الحد الأقصى للتفعيل\n\n🔢 القيمة الجديدة: {value} تفعيلات للرقم الواحد خلال 24 ساعة",
                             reply_markup=admin_panel())
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_gift_time':
            value = parse_gift_time(text)
            if value is None:
                bot.send_message(chat_id, "⚠️ وقت غير صالح\n\nأرسل الوقت بصيغة 24 ساعة، مثل: 08:30 أو 23:15",
                                 reply_markup=admin_cancel_keyboard())
                return
            passed = set_auto_gift_time(value)
            user_data.pop(chat_id, None)
            when = "ابتداءً من الغد (لأن هذا الوقت مرّ اليوم)" if passed else "اليوم في هذا الوقت"
            bot.send_message(chat_id, f"✅ تم تحديث وقت الهدية التلقائية\n\n⏰ الوقت الجديد: {value} (بتوقيت الجزائر)\nسيُطبّق {when}.",
                             reply_markup=admin_panel())
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_users_file':
            bot.send_message(chat_id, "⚠️ أرسل الآيديات كملف نصي (txt) وليس كرسالة\n\nكل سطر فيه آيدي واحد.",
                             reply_markup=admin_cancel_keyboard())
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_votes_file':
            bot.send_message(chat_id, "⚠️ أرسل ملف النسخة (JSON) وليس رسالة نصية",
                             reply_markup=admin_cancel_keyboard())
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_channel_capture':
            st_cap = user_data[chat_id]
            fwd = extract_forwarded_chat(message)
            if fwd:
                finish_add_channel(chat_id, fwd.id, st_cap.get('link'))
                return
            if (text or "").strip() in ('تخطي', 'تخطى'):
                add_unverified_invite(chat_id, st_cap['link'], st_cap.get('code'))
                return
            parsed = parse_private_chat_input(text)
            if parsed and parsed[0] == 'id':
                finish_add_channel(chat_id, parsed[1], st_cap.get('link'))
                return
            bot.send_message(chat_id, "⏳ بانتظار تعريف القناة/المجموعة\n\n• وجّه (Forward) منشوراً من القناة\n• أو اكتب رسالة داخل المجموعة\n• أو أرسل الآيدي (-100...)\n• أو أرسل: تخطي (للعرض فقط بدون تحقق)",
                             reply_markup=admin_cancel_keyboard())
            return

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_channel':
            parsed = parse_private_chat_input(text)
            if parsed and parsed[0] == 'invite':
                user_data[chat_id] = {'action': 'waiting_channel_capture', 'link': parsed[2], 'code': parsed[1]}
                bot.send_message(chat_id,
                                 "🔐 رابط دعوة (قناة/مجموعة خاصة)\n\nلأتحقق فعلياً من اشتراك المستخدمين يجب أن أتعرّف عليها:\n"
                                 "1 • أضف البوت إليها مشرفاً\n"
                                 "2 • ثم افعل واحداً مما يلي:\n"
                                 "   • وجّه (Forward) أي منشور من القناة إلى هنا\n"
                                 "   • أو اكتب أي رسالة داخل المجموعة (سأتعرّف عليها بصمت)\n"
                                 "   • أو أرسل آيدي الدردشة (-100...)\n\n"
                                 "⏭ أو أرسل: تخطي — لإضافة الرابط للعرض فقط دون تحقق من الاشتراك",
                                 reply_markup=admin_cancel_keyboard(), disable_web_page_preview=True)
                return
            if parsed and parsed[0] == 'id':
                finish_add_channel(chat_id, parsed[1])
                return

        if chat_id in user_data and user_data[chat_id].get('action') == 'waiting_channel':
            channel_info = extract_channel_info(text)
            if channel_info:
                try:
                    channels = load_channels()
                    if channel_info['type'] == 'joinchat':
                        new_channel = {
                            'title': f"قناة {len(channels)+1}",
                            'link': fix_link(channel_info['full_link']),
                            'is_invite_link': True,
                            'invite_code': channel_info['code']
                        }
                        channels.append(new_channel)
                        save_channels(channels)
                        del user_data[chat_id]
                        bot.send_message(chat_id, f"✅ تم إضافة رابط الدعوة بنجاح!\n\n🔗 الرابط: {new_channel['link']}")
                    elif channel_info['type'] == 'normal':
                        username = channel_info['username']
                        channel_title = username
                        try:
                            chat = bot.get_chat(f"@{username}")
                            if hasattr(chat, 'title'):
                                channel_title = chat.title
                        except Exception as e:
                            logging.warning(f"لم يتم العثور على القناة {username}: {e}")
                        
                        new_channel = {
                            'username': username,
                            'title': channel_title,
                            'link': fix_link(channel_info['full_link']),
                            'is_invite_link': False
                        }
                        channels.append(new_channel)
                        save_channels(channels)
                        del user_data[chat_id]
                        bot.send_message(chat_id, f"✅ تم إضافة القناة بنجاح!\n\n📢 معرف القناة: @{username}\n📝 اسم القناة: {channel_title}")
                    else:
                        bot.send_message(chat_id, "❌ نوع الرابط غير مدعوم")
                    
                    # عرض لوحة التحكم مرة أخرى
                    admin_command(message)
                except Exception as e:
                    bot.send_message(chat_id, f"❌ فشل إضافة القناة\nالخطأ: {str(e)}")
            else:
                bot.send_message(
                    chat_id,
                    "❌ رابط غير صحيح\n\nالرجاء إدخال رابط القناة بصيغة:\nhttps://t.me/username\nأو @username\nأو رابط دعوة:\nhttps://t.me/joinchat/xxxxx"
                )
            return
        
        # ==========================================
        # أي رسالة أخرى
        # ==========================================
        if not require_subscription(chat_id):
            return
        if parse_phone(text):
            handle_number_input(chat_id, text)
        else:
            send_welcome_message(chat_id)

    except Exception as e:
        logging.error(f"خطأ في handle_messages: {e}")


# ==========================================
#          معالجات الأزرار (Callbacks)
# ==========================================


# ==========================================
# ==========================================












SOCIAL_COUNTS_DB_FILE = "rof_social_counts.sqlite3"
social_counts_lock = threading.RLock()


def social_counts_connect():
    conn = sqlite3.connect(SOCIAL_COUNTS_DB_FILE, timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def social_counts_init_db():
    """تهيئة قاعدة ميزة أعداد الحسابات الاجتماعية المستقلة عن الألعاب."""
    with social_counts_lock:
        conn = social_counts_connect()
        try:
            conn.execute("""CREATE TABLE IF NOT EXISTS user_social_account_counts (
                user_id INTEGER PRIMARY KEY,
                facebook_count INTEGER NOT NULL DEFAULT 0,
                instagram_count INTEGER NOT NULL DEFAULT 0,
                consent_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            conn.commit()
        finally:
            conn.close()

    # ترحيل أعداد الحسابات الاجتماعية القديمة إن كانت محفوظة في قاعدة اللعبة السابقة.
    legacy_db = "rof_rps_game.sqlite3"
    if os.path.isfile(legacy_db):
        try:
            with social_counts_lock:
                target = social_counts_connect()
                try:
                    target.execute("ATTACH DATABASE ? AS legacy", (legacy_db,))
                    exists = target.execute(
                        "SELECT 1 FROM legacy.sqlite_master WHERE type='table' AND name='user_social_account_counts'"
                    ).fetchone()
                    if exists:
                        target.execute("""INSERT OR IGNORE INTO user_social_account_counts
                            (user_id, facebook_count, instagram_count, consent_at, updated_at)
                            SELECT user_id, facebook_count, instagram_count, consent_at, updated_at
                            FROM legacy.user_social_account_counts""")
                        target.commit()
                    target.execute("DETACH DATABASE legacy")
                finally:
                    target.close()
        except Exception as exc:
            logging.warning("تعذر ترحيل بيانات أعداد الحسابات الاجتماعية القديمة: %s", exc)


def social_counts_user_text(user_id):
    with social_counts_lock:
        conn = social_counts_connect()
        try:
            row = conn.execute(
                "SELECT facebook_count, instagram_count FROM user_social_account_counts WHERE user_id=?",
                (user_id,)
            ).fetchone()
        finally:
            conn.close()
    if not row:
        return ("🔐 معلومات حساباتي\n\n"
                "هذه ميزة اختيارية. يمكنك تسجيل عدد حساباتك بنفسك لمساعدة الإدارة في إحصاءات الحماية.\n"
                "الأعداد يصرّح بها المستخدم ولا يتم التحقق من الحسابات أو الدخول إليها.\n"
                "لن نطلب كلمات المرور أو رموز التحقق.")
    return ("🔐 معلومات حساباتي\n\n"
            f"📘 عدد حسابات Facebook التي صرّحت بها: {row['facebook_count']}\n"
            f"📸 عدد حسابات Instagram التي صرّحت بها: {row['instagram_count']}\n\n"
            "يمكنك تعديل الأعداد في أي وقت. هذه بيانات يدوية وليست فحصاً لحساباتك.")


def social_counts_user_markup(user_id):
    with social_counts_lock:
        conn = social_counts_connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM user_social_account_counts WHERE user_id=?", (user_id,)
            ).fetchone()
        finally:
            conn.close()
    markup = InlineKeyboardMarkup(row_width=2)
    if not row:
        markup.row(InlineKeyboardButton("✅ أوافق وأسجل الأعداد بنفسي", callback_data="social_counts_consent"))
    else:
        markup.row(
            InlineKeyboardButton("📘 Facebook +1", callback_data="social_fb_plus"),
            InlineKeyboardButton("➖ Facebook -1", callback_data="social_fb_minus")
        )
        markup.row(
            InlineKeyboardButton("📸 Instagram +1", callback_data="social_ig_plus"),
            InlineKeyboardButton("➖ Instagram -1", callback_data="social_ig_minus")
        )
        markup.row(InlineKeyboardButton("🗑️ حذف أعدادي", callback_data="social_counts_delete"))
    markup.row(InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_to_main"))
    return markup


def social_counts_admin_text():
    with social_counts_lock:
        conn = social_counts_connect()
        try:
            summary = conn.execute("""
                SELECT COUNT(*) AS users,
                       COALESCE(SUM(facebook_count), 0) AS facebook_total,
                       COALESCE(SUM(instagram_count), 0) AS instagram_total
                FROM user_social_account_counts
            """).fetchone()
            rows = conn.execute("""
                SELECT user_id, facebook_count, instagram_count, updated_at
                FROM user_social_account_counts ORDER BY updated_at DESC LIMIT 30
            """).fetchall()
        finally:
            conn.close()
    msg = ("🔐 معلومات الحسابات المصرّح بها (للأدمن فقط)\n\n"
           f"👥 المستخدمون الذين وافقوا على تسجيل الأعداد: {summary['users']}\n"
           f"📘 مجموع حسابات Facebook المصرّح بها: {summary['facebook_total']}\n"
           f"📸 مجموع حسابات Instagram المصرّح بها: {summary['instagram_total']}\n\n"
           "⚠️ هذه أعداد أدخلها المستخدمون بأنفسهم وليست بيانات مستخرجة أو مؤكدة.\n"
           "━━━━━━━━━━━━━━\n📋 آخر 30 مستخدماً:")
    if not rows:
        msg += "\nلا توجد بيانات بعد."
    else:
        for i, row in enumerate(rows, 1):
            msg += (f"\n\n{i}) المستخدم: {row['user_id']}"
                    f"\nFacebook: {row['facebook_count']} | Instagram: {row['instagram_count']}"
                    f"\nآخر تحديث: {row['updated_at']}")
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🔄 تحديث", callback_data="admin_social_counts"),
               InlineKeyboardButton("🔙 لوحة التحكم", callback_data="back_to_admin"))
    return msg, markup


def social_counts_change(user_id, platform, delta):
    if platform not in ("facebook_count", "instagram_count") or delta not in (-1, 1):
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with social_counts_lock:
        conn = social_counts_connect()
        try:
            row = conn.execute("SELECT 1 FROM user_social_account_counts WHERE user_id=?", (user_id,)).fetchone()
            if row:
                conn.execute(
                    f"UPDATE user_social_account_counts SET {platform}=MAX(0, {platform}+?), updated_at=? WHERE user_id=?",
                    (delta, now, user_id)
                )
                conn.commit()
        finally:
            conn.close()






























HELP_MSG = (
    "📚 شرح استخدام البوت 📚\n\n"
    "📝 طريقة الاستخدام:\n"
    "1 •| أرسل رقم هاتفك أولاً (جيزي 07 / أوريدو 05)\n"
    "2 •| ستظهر لك العروض المتاحة لشريحتك\n"
    "3 •| اختر العرض، وفي أول مرة تحقق من ملكية الرقم بالكود الذي يصلك عبر SMS\n"
    "4 •| بعد التحقق ستعود لك الأزرار، اضغط العرض مرة أخرى ليتم تفعيله\n\n"
    "🎁 عروض جيزي:\n"
    "• 2 Go مجانية — Walk & Win (مرة كل 7 أيام)\n"
    "• 6 جيغا\n\n"
    "💜 أوريدو:\n"
    "• تحقق من الملكية بالكود ثم اختر الهدية اليومية\n\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "✨ مميزات البوت:\n"
    "• سرعة فائقة في التفعيل ⚡\n"
    "• دعم فني متواصل 24/7 💬\n\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    f"📞 للدعم: @{DEVELOPER_USERNAME}\n"
    f"📢 قناة البوت: @{CHANNEL_USERNAME}\n"
    f"👨‍💻 المطور: @{DEVELOPER_USERNAME}"
)


@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    try:
        # التحقق من صحة البيانات
        if not hasattr(call, 'message') or not call.message:
            logging.warning("callback بدون message")
            return

        if not hasattr(call.message, 'chat'):
            logging.warning("callback بدون chat")
            return

        # أزرار الروليت تعمل داخل المجموعة، قبل منع بقية أزرار البوت من العمل هناك.
        if call.data == "roulette:join":
            roulette_join(call)
            return
        if call.data == "roulette:start":
            roulette_start(call)
            return
        if call.data == "roulette:pause":
            roulette_pause_or_resume(call, "paused")
            return
        if call.data == "roulette:resume":
            roulette_pause_or_resume(call, "open")
            return

        if getattr(call.message.chat, 'type', 'private') != 'private':
            return   # لا يتحدث في المجموعات/القنوات
        chat_id = call.message.chat.id
        message_id = call.message.message_id
        data = call.data
        # زر عدد المستخدمين للعرض فقط: لا يغيّر الرسالة ولا يفتح أي قائمة.
        if data == "user_count_static":
            bot.answer_callback_query(call.id)
            return
        track_user(call.from_user)
        if chat_id not in ADMIN_IDS and is_user_blocked(chat_id):
            bot.answer_callback_query(call.id, "⛔ استخدام البوت مقيّد لهذا الحساب", show_alert=True)
            return

        # التحقق من الاشتراك (ما عدا أزرار معينة وأزرار لوحة المشرف)
        if data not in ["check_subscription", "back_to_main"] and not (
                chat_id in ADMIN_IDS and data.startswith(ADMIN_CALLBACK_PREFIXES)):
            try:
                subscribed, not_subscribed = check_subscription(chat_id)
                if not_subscribed:
                    send_sub_prompt(chat_id, not_subscribed, message_id)
                    return
            except Exception as e:
                logging.error(f"خطأ في التحقق من الاشتراك: {e}")

            if data != "check_subscription" and not (chat_id in ADMIN_IDS and data.startswith(ADMIN_CALLBACK_PREFIXES)):
                if not require_group_activity(chat_id, call.from_user.id):
                    bot.answer_callback_query(call.id)
                    return

        # زر الرجوع للرئيسية مستثنى من فحص القنوات أعلاه، لكنه لا يتجاوز توثيق المجموعة.
        if data == "back_to_main" and chat_id not in ADMIN_IDS:
            if not require_group_activity(chat_id, call.from_user.id):
                bot.answer_callback_query(call.id)
                return

        # وضع الصيانة: أي زر (غير التحقق من الاشتراك/الرجوع، فهما يمرّان عبر send_welcome_message) يعرض رسالة الصيانة
        if is_maintenance() and chat_id not in ADMIN_IDS and data not in ["check_subscription", "back_to_main"]:
            try:
                bot.answer_callback_query(call.id)
            except Exception:
                pass
            send_maintenance(chat_id, message_id)
            return

        # صيانة خاصة بالشبكة المختارة فقط، دون تعطيل الشبكة الأخرى.
        if chat_id not in ADMIN_IDS and data not in ["check_subscription", "back_to_main"] and not data.startswith("maintenance_report_"):
            operator = get_user_operator(chat_id)
            if operator and is_operator_maintenance(operator):
                try:
                    bot.answer_callback_query(call.id)
                except Exception:
                    pass
                send_maintenance(chat_id, message_id, operator=operator)
                return

        # ==========================================
        # ==========================================
        # أزرار المستخدم
        # ==========================================

        if data == "check_subscription":
            try:
                subscribed, not_subscribed = check_subscription(chat_id)
                if subscribed:
                    if not require_group_activity(chat_id, call.from_user.id):
                        bot.answer_callback_query(call.id)
                        return
                    send_welcome_message(chat_id, message_id, with_welcome=True)   # يعدّل رسالة الاشتراك؛ يطلب الرقم أولاً إن لم يكن مُدخلاً
                else:
                    channels_left, votes_left = split_pending(not_subscribed)
                    if channels_left:
                        bot.answer_callback_query(call.id, "❌ لم تشترك في جميع القنوات بعد!", show_alert=True)
                    elif is_vote_prompt_message(call.message):
                        bot.answer_callback_query(call.id, "❌ لم يتم التحقق من تصويتك بعد!", show_alert=True)
                    else:
                        bot.answer_callback_query(call.id)
                        bot.send_message(chat_id, vote_prompt_text(votes_left), reply_markup=vote_keyboard(votes_left),
                                         parse_mode='HTML', disable_web_page_preview=True)
            except Exception as e:
                logging.error(f"خطأ في check_subscription: {e}")

        elif data == "change_number":
            ask_for_number(chat_id, message_id=message_id)

        elif data == "show_stats":
            stats = get_stats()
            stats_msg = f"📊 إحصائيات البوت\n\n✅ إجمالي المفعلات: {stats['total']}\n📅 اليوم: {stats['today']}\n⏰ آخر 24 ساعة: {stats['last_24h']}"
            markup = InlineKeyboardMarkup()
            markup.row(InlineKeyboardButton("🔙 رجوع للرئيسية", callback_data="back_to_main"))
            edit_or_send(chat_id, message_id, stats_msg, reply_markup=markup)

        elif data == "help_info":
            markup = InlineKeyboardMarkup()
            markup.row(InlineKeyboardButton("🔙 رجوع للرئيسية", callback_data="back_to_main"))
            edit_or_send(chat_id, message_id, HELP_MSG, reply_markup=markup)

        # --- جيزي: هدية 2 Go Walk & Win المحدّثة ---
        elif data == "djz_offer_1go":
            run_async(djz_free_offer_show, chat_id, message_id, "walk1")
        elif data == "djz_offer_6gb_shake":
            run_async(djz_free_offer_show, chat_id, message_id, "shake6")
        elif data == "djz_confirm_free_walk1":
            run_async(djz_free_offer_confirm, chat_id, "walk1", build_user_info(call.from_user))
        elif data == "djz_confirm_free_shake6":
            run_async(djz_free_offer_confirm, chat_id, "shake6", build_user_info(call.from_user))
        elif data == "djz_offer_status":
            run_async(djz_free_offer_status, chat_id, message_id)
        elif data == "djz_offer_2go":
            run_async(djz_2go_show, chat_id, message_id)
        elif data == "djz_confirm_2go":
            run_async(djz_2go_confirm, chat_id, build_user_info(call.from_user))

        # --- جيزي: اختيار العرض ثم إرسال الكود للرقم المُدخل مسبقاً ---
        elif data in START_CALLBACKS:
            offer_key = START_CALLBACKS[data]
            if offer_key == "walk6":
                if datetime.now(BOT_TZ).weekday() != 4:
                    bot.answer_callback_query(
                        call.id,
                        "عرض 6Go متاح يوم الجمعة فقط. أعد المحاولة يوم الجمعة إن شاء الله 💘😩",
                        show_alert=True
                    )
                    return
                edit_or_send(chat_id, message_id,
                    "🎁 <b>عرض 6Go</b>\\nاختر طريقة التفعيل:",
                    parse_mode="HTML", reply_markup=_djz_offer_action_keyboard("walk6"))
            else:
                run_async(start_djezzy_offer, chat_id, message_id, offer_key, build_user_info(call.from_user))
        elif data == "djz_now_walk6":
            if datetime.now(BOT_TZ).weekday() != 4:
                bot.answer_callback_query(
                    call.id,
                    "عرض 6Go متاح يوم الجمعة فقط. أعد المحاولة يوم الجمعة إن شاء الله 💘😩",
                    show_alert=True
                )
                return
            run_async(start_djezzy_offer, chat_id, message_id, "walk6", build_user_info(call.from_user))
        elif data.startswith("djz_auto:"):
            offer_key = data.split(":", 1)[1]
            if offer_key in ("walk2", "walk6"):
                if offer_key == "walk6" and datetime.now(BOT_TZ).weekday() != 4:
                    bot.answer_callback_query(
                        call.id,
                        "عرض 6Go متاح يوم الجمعة فقط. أعد المحاولة يوم الجمعة إن شاء الله 💘😩",
                        show_alert=True
                    )
                    return
                _djz_auto_schedule_prompt(chat_id, message_id, offer_key)

        elif data == "djz_balance_details":
            run_async(show_djz_balance_details, chat_id, message_id)
        elif data == "djz_menu_subs":
            run_async(show_djz_subscriptions, chat_id, message_id)
        elif data == "djz_offers_menu":
            run_async(djz_offers_menu, chat_id, message_id)
        elif data == "djz_paid_categories":
            run_async(djz_paid_categories_menu, chat_id, message_id)
        elif data.startswith("djz_paid_cat:"):
            category = data.split(":", 1)[1]
            run_async(djz_paid_category_menu, chat_id, message_id, category)
        elif data == "djz_account_card":
            run_async(show_djz_account_card, chat_id, message_id)
        elif data == "session_manage":
            session_management_menu(chat_id, message_id)
        elif data == "session_delete":
            delete_current_session(chat_id, message_id)
        elif data == "session_renew":
            renew_current_session(chat_id, message_id)
        elif data == "saved_numbers_menu":
            saved_numbers_menu(chat_id, message_id)
        elif data.startswith("saved_phone_"):
            try:
                select_saved_number(chat_id, int(data.rsplit("_", 1)[1]), message_id)
            except (ValueError, IndexError):
                saved_numbers_menu(chat_id, message_id)
        elif data == "djz_mgm_invite":
            run_async(djz_mgm_invite_start, chat_id, message_id)
        elif data.startswith("djz_buy:"):
            idx = int(data.split(":", 1)[1])
            run_async(djz_buy_confirm, chat_id, message_id, idx)
        elif data.startswith("djz_confirm_buy:"):
            idx = int(data.split(":", 1)[1])
            run_async(djz_paid_begin_verification, chat_id, message_id, idx)
        elif data.startswith("djz_paid_verify:"):
            idx = int(data.split(":", 1)[1])
            run_async(djz_paid_send_otp, chat_id, message_id, idx)

        # --- التحقق من ملكية الرقم (إرسال الكود) ---
        elif data == "verify_ownership":
            run_async(handle_verify_ownership, chat_id, message_id)

        # --- أوريدو ---
        elif data == "oo_daily30_view":
            run_async(handle_ooredoo_daily30_view, call)
        elif data == "oo_daily30_buy":
            run_async(handle_ooredoo_daily30_buy, call)
        elif data == "menu_daily_gift":
            run_async(handle_daily_gift_menu, call)
        elif data == "oo_snake_boxes":
            run_async(handle_oo_snake_boxes, call)
        elif data.startswith("oo_snake_redeem:"):
            run_async(handle_oo_snake_redeem, call, data.split(":", 1)[1])
        elif data.startswith("oo_snake_confirm:"):
            run_async(handle_oo_snake_confirm, call, data.split(":", 1)[1])
        elif data == "daily_gift_claim":
            run_async(handle_ooredoo_daily_gift, call)
        elif data == "daily_gift_toggle":
            run_async(handle_daily_gift_toggle, call)

        # إلغاء العملية الجارية
        elif data == "cancel_registration":
            clear_flow(chat_id)
            ask_for_number(chat_id, note="❌ تم إلغاء العملية. لن يتم إرسال رمز آخر.", message_id=message_id)

        # العودة للرئيسية
        elif data == "back_to_main":
            send_welcome_message(chat_id, message_id)

        # ==========================================
        # أزرار الأدمن
        # ==========================================

        elif call.data == "admin_panel_button":
            if chat_id in ADMIN_IDS:
                try:
                    bot.edit_message_text("⚙️ لوحة التحكم", chat_id, message_id, reply_markup=admin_panel())
                except:
                    bot.send_message(chat_id, "⚙️ لوحة التحكم", reply_markup=admin_panel())
            else:
                bot.answer_callback_query(call.id, "⛔ غير مصرح لك بهذا الإجراء", show_alert=True)

        elif data == "admin_add_admin":
            if call.from_user.id != DEVELOPER_ID:
                bot.answer_callback_query(call.id, "⛔ إضافة المشرفين متاحة للمالك الأساسي فقط", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            user_data[chat_id] = {"action": "waiting_new_admin_id"}
            bot.send_message(
                chat_id,
                "➕ إضافة أدمن جديد\\n\\nأرسل الآن معرّف حساب تيليجرام (User ID) بالأرقام فقط.",
                reply_markup=admin_cancel_keyboard()
            )

        elif data == "admin_create_roulette":
            if chat_id not in ADMIN_IDS:
                bot.answer_callback_query(call.id, "⛔ هذا الزر للمشرف فقط", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            user_data[chat_id] = {"action": "roulette_wait_title"}
            bot.send_message(
                chat_id,
                "🎡 إنشاء روليت RAOUF جديدة\n\nأرسل عنوان المسابقة الآن.",
                reply_markup=admin_cancel_keyboard()
            )
        
        elif data == "invite_info":
            msg, markup = referral_message(chat_id)
            edit_or_send(chat_id, message_id, msg, reply_markup=markup, parse_mode="HTML", disable_web_page_preview=True)

        elif data == "support_open":
            user_data[chat_id] = {"step": "support_ticket"}
            edit_or_send(chat_id, message_id,
                         "💬 <b>الدعم الفني</b>\n\nأرسل مشكلتك الآن كنص أو صورة أو ملف، وسيتم إنشاء بلاغ وإرسال رقمه لك.",
                         reply_markup=create_cancel_keyboard(), parse_mode="HTML")

        elif data == "admin_support_tickets" and chat_id in ADMIN_IDS:
            msg, markup = support_tickets_menu()
            edit_or_send(chat_id, message_id, msg, reply_markup=markup, parse_mode="HTML")

        elif data.startswith("support_view_") and chat_id in ADMIN_IDS:
            ticket_id = int(data.rsplit("_", 1)[1])
            ticket = get_support_ticket(ticket_id)
            if ticket:
                msg = (f"📨 <b>بلاغ #{ticket_id}</b>\nالمستخدم: <code>{ticket['user_id']}</code>\n"
                       f"الحالة: {ticket['status']}\nالنوع: {ticket['content_type']}\n\n"
                       f"{html.escape(ticket['content_text'] or '[مرفق]')}")
                edit_or_send(chat_id, message_id, msg, reply_markup=support_ticket_keyboard(ticket_id), parse_mode="HTML")
            else:
                bot.answer_callback_query(call.id, "البلاغ غير موجود", show_alert=True)

        elif data.startswith("support_reply_") and chat_id in ADMIN_IDS:
            ticket_id = int(data.rsplit("_", 1)[1])
            if get_support_ticket(ticket_id):
                user_data[chat_id] = {"action": "waiting_support_reply", "ticket_id": ticket_id}
                edit_or_send(chat_id, message_id, f"✉️ أرسل الآن ردك على البلاغ #{ticket_id}.", reply_markup=admin_cancel_keyboard())

        elif data.startswith("support_close_") and chat_id in ADMIN_IDS:
            ticket_id = int(data.rsplit("_", 1)[1])
            ticket = get_support_ticket(ticket_id)
            if ticket:
                finish_support_ticket(ticket_id, "closed", ticket["admin_reply"] or "")
                try:
                    bot.send_message(ticket['user_id'], f"✅ تم إغلاق البلاغ #{ticket_id} من طرف الإدارة.")
                except Exception:
                    pass
                edit_or_send(chat_id, message_id, "✅ تم إغلاق البلاغ.", reply_markup=support_tickets_menu()[1])

        elif data == "admin_users_list" and chat_id in ADMIN_IDS:
            msg, markup = admin_users_menu()
            edit_or_send(chat_id, message_id, msg, reply_markup=markup, parse_mode="HTML")

        elif data.startswith("user_block_") and chat_id in ADMIN_IDS:
            uid = int(data.rsplit("_", 1)[1])
            if set_user_blocked(uid, True):
                bot.answer_callback_query(call.id, "تم حظر المستخدم")
            msg, markup = admin_users_menu()
            edit_or_send(chat_id, message_id, msg, reply_markup=markup, parse_mode="HTML")

        elif data.startswith("user_unblock_") and chat_id in ADMIN_IDS:
            uid = int(data.rsplit("_", 1)[1])
            if set_user_blocked(uid, False):
                bot.answer_callback_query(call.id, "تم فك الحظر")
            msg, markup = admin_users_menu()
            edit_or_send(chat_id, message_id, msg, reply_markup=markup, parse_mode="HTML")

        elif data == "admin_referrals" and chat_id in ADMIN_IDS:
            markup = InlineKeyboardMarkup()
            markup.row(InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="back_to_admin"))
            edit_or_send(chat_id, message_id, admin_referrals_text(), reply_markup=markup, parse_mode="HTML")

        elif data == "admin_clear_tokens" and chat_id in ADMIN_IDS:
            markup = InlineKeyboardMarkup(row_width=2)
            markup.row(InlineKeyboardButton("⚠️ تأكيد المسح", callback_data="admin_clear_tokens_confirm"),
                       InlineKeyboardButton("إلغاء", callback_data="back_to_admin"))
            edit_or_send(chat_id, message_id,
                "⚠️ سيؤدي هذا إلى حذف جلسات جيزي وأوريدو المحفوظة، وسيحتاج المستخدمون إلى إثبات الملكية مجدداً. هل تريد المتابعة؟",
                reply_markup=markup)

        elif data == "admin_clear_tokens_confirm" and chat_id in ADMIN_IDS:
            try:
                with verified_lock:
                    verified_sessions.clear()
                    _save_verified_locked()
                user_sessions.clear()
                save_sessions()
                ooredoo_data.clear()
                ooredoo_accounts.clear()
                save_ooredoo_data()
                save_ooredoo_accounts()
                user_data.clear()
                edit_or_send(chat_id, message_id, "✅ تم مسح الجلسات المحفوظة. سيحتاج المستخدمون إلى التحقق مجدداً.", reply_markup=admin_panel())
            except Exception as exc:
                logging.error("فشل مسح الجلسات: %s", exc, exc_info=True)
                edit_or_send(chat_id, message_id, "❌ تعذر إكمال مسح الجلسات. راجع سجل الأخطاء.", reply_markup=admin_panel())

        elif call.data == "admin_bot_health":
            if chat_id in ADMIN_IDS:
                bot.answer_callback_query(call.id, "جارٍ فحص حالة البوت والبروكسيات...")
                try:
                    report = bot_health_report()
                    markup = InlineKeyboardMarkup(row_width=1)
                    markup.row(InlineKeyboardButton("🔄 إعادة الفحص", callback_data="admin_bot_health"))
                    markup.row(InlineKeyboardButton("🧪 فحص جميع البروكسيات", callback_data="admin_proxy_check_comprehensive"))
                    markup.row(InlineKeyboardButton("🌐 إدارة البروكسيات", callback_data="admin_proxy_menu"))
                    markup.row(InlineKeyboardButton("🔙 رجوع للوحة الأدمن", callback_data="back_to_admin"))
                    edit_or_send(chat_id, message_id, report, reply_markup=markup, parse_mode="HTML", disable_web_page_preview=True)
                except Exception as health_exc:
                    logging.exception("فشل إنشاء تقرير حالة البوت")
                    edit_or_send(chat_id, message_id, f"🔴 تعذر إكمال تقرير الحالة: {html.escape(type(health_exc).__name__)}", reply_markup=admin_panel())

        elif call.data == "admin_proxy_check_comprehensive":
            if chat_id in ADMIN_IDS:
                bot.answer_callback_query(call.id, "جارٍ فحص جميع البروكسيات...")
                try:
                    diagnostic = comprehensive_proxy_diagnostic()
                    markup = InlineKeyboardMarkup(row_width=1)
                    markup.row(InlineKeyboardButton("🔄 إعادة الفحص", callback_data="admin_proxy_check_comprehensive"))
                    markup.row(InlineKeyboardButton("🩺 تقرير حالة البوت", callback_data="admin_bot_health"))
                    markup.row(InlineKeyboardButton("🔙 رجوع للوحة التحكم", callback_data="back_to_admin"))
                    edit_or_send(chat_id, message_id, diagnostic, reply_markup=markup, parse_mode="HTML")
                except Exception as proxy_exc:
                    logging.exception("فشل التشخيص الشامل للبروكسيات")
                    edit_or_send(chat_id, message_id, f"🔴 تعذر إكمال الفحص: {html.escape(type(proxy_exc).__name__)}", reply_markup=admin_panel())

        elif call.data == "admin_proxy_menu":
            if chat_id in ADMIN_IDS:
                edit_or_send(chat_id, message_id, "🌐 إدارة البروكسيات", reply_markup=proxy_admin_menu())

        elif call.data == "admin_proxy_add":
            if chat_id in ADMIN_IDS:
                user_data[chat_id] = {"action": "waiting_admin_proxy_value"}
                bot.send_message(
                    chat_id,
                    "➕ أرسل البروكسي بصيغة URL مثل:\n<code>http://user:password@host:port</code>\nأو <code>host:port:user:password</code>",
                    parse_mode="HTML",
                    reply_markup=admin_cancel_keyboard()
                )

        elif call.data == "admin_proxy_list":
            if chat_id in ADMIN_IDS:
                markup = InlineKeyboardMarkup()
                for idx, item in enumerate(load_admin_proxies()):
                    markup.row(InlineKeyboardButton(
                        f"🗑 حذف البروكسي {idx + 1}",
                        callback_data=f"admin_proxy_delete_{idx}"
                    ))
                markup.row(InlineKeyboardButton("🔙 رجوع", callback_data="admin_proxy_menu"))
                edit_or_send(chat_id, message_id, proxy_admin_list_text(), reply_markup=markup, parse_mode="HTML")

        elif call.data == "admin_proxy_check_all":
            if chat_id in ADMIN_IDS:
                items = load_admin_proxies()
                if not items:
                    bot.answer_callback_query(call.id, "لا توجد بروكسيات للفحص", show_alert=True)
                else:
                    bot.answer_callback_query(call.id, "جارٍ فحص البروكسيات...")
                    for item in items:
                        ok = check_admin_proxy(item.get("url", ""))
                        item["status"] = "يعمل 🟢" if ok else "لا يعمل 🔴"
                        item["checked_at"] = datetime.now().isoformat(timespec="seconds")
                    save_admin_proxies(items)
                    edit_or_send(chat_id, message_id, proxy_admin_list_text(), reply_markup=proxy_admin_menu(), parse_mode="HTML")

        elif call.data.startswith("admin_proxy_delete_"):
            if chat_id in ADMIN_IDS:
                try:
                    idx = int(call.data.rsplit("_", 1)[1])
                    items = load_admin_proxies()
                    if 0 <= idx < len(items):
                        items.pop(idx)
                        save_admin_proxies(items)
                    edit_or_send(chat_id, message_id, proxy_admin_list_text(), reply_markup=proxy_admin_menu(), parse_mode="HTML")
                except Exception:
                    bot.answer_callback_query(call.id, "تعذر حذف البروكسي", show_alert=True)

        elif data == "social_counts_open":
            bot.answer_callback_query(call.id)
            edit_or_send(chat_id, message_id, social_counts_user_text(chat_id),
                         reply_markup=social_counts_user_markup(chat_id))

        elif data == "social_counts_consent":
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with social_counts_lock:
                conn = social_counts_connect()
                try:
                    conn.execute("""
                        INSERT OR IGNORE INTO user_social_account_counts
                        (user_id, facebook_count, instagram_count, consent_at, updated_at)
                        VALUES (?, 0, 0, ?, ?)
                    """, (chat_id, now, now))
                    conn.commit()
                finally:
                    conn.close()
            bot.answer_callback_query(call.id, "تم تفعيل التسجيل الاختياري")
            edit_or_send(chat_id, message_id, social_counts_user_text(chat_id),
                         reply_markup=social_counts_user_markup(chat_id))

        elif data in ("social_fb_plus", "social_fb_minus", "social_ig_plus", "social_ig_minus"):
            platform = "facebook_count" if "fb" in data else "instagram_count"
            delta = -1 if data.endswith("minus") else 1
            social_counts_change(chat_id, platform, delta)
            bot.answer_callback_query(call.id, "تم تحديث العدد")
            edit_or_send(chat_id, message_id, social_counts_user_text(chat_id),
                         reply_markup=social_counts_user_markup(chat_id))

        elif data == "social_counts_delete":
            with social_counts_lock:
                conn = social_counts_connect()
                try:
                    conn.execute("DELETE FROM user_social_account_counts WHERE user_id=?", (chat_id,))
                    conn.commit()
                finally:
                    conn.close()
            bot.answer_callback_query(call.id, "تم حذف بيانات الأعداد")
            edit_or_send(chat_id, message_id, social_counts_user_text(chat_id),
                         reply_markup=social_counts_user_markup(chat_id))

        elif data in ("maintenance_report_djezzy", "maintenance_report_ooredoo"):
            operator = data.removeprefix("maintenance_report_")
            if not is_operator_maintenance(operator):
                bot.answer_callback_query(call.id, "القسم لم يعد في الصيانة.", show_alert=True)
            else:
                user_data[chat_id] = {"step": "maintenance_report", "operator": operator}
                label = {"djezzy": "جيزي", "ooredoo": "أوريدو"}[operator]
                bot.answer_callback_query(call.id)
                bot.send_message(chat_id, f"📨 أرسل الآن تفاصيل بلاغك بخصوص قسم {label}. يمكنك إرسال نص أو صورة أو ملف.")

        elif data == "admin_network_control" and chat_id in ADMIN_IDS:
            edit_or_send(chat_id, message_id, admin_network_control_text(),
                         reply_markup=admin_network_control_menu(), parse_mode="HTML")

        elif data in ("admin_network_toggle_djezzy", "admin_network_toggle_ooredoo") and chat_id in ADMIN_IDS:
            operator = data.removeprefix("admin_network_toggle_")
            new_state = not is_operator_maintenance(operator)
            set_operator_maintenance(operator, new_state)
            label = {"djezzy": "جيزي", "ooredoo": "أوريدو"}[operator]
            bot.answer_callback_query(
                call.id,
                f"🛠 تم وضع {label} في الصيانة" if new_state else f"✅ تم تشغيل {label}",
                show_alert=True
            )
            edit_or_send(chat_id, message_id, admin_network_control_text(),
                         reply_markup=admin_network_control_menu(), parse_mode="HTML")

        elif data == "admin_social_counts":
            if chat_id in ADMIN_IDS:
                msg, markup = social_counts_admin_text()
                try:
                    bot.edit_message_text(msg, chat_id, message_id, reply_markup=markup,
                                           disable_web_page_preview=True)
                except Exception:
                    bot.send_message(chat_id, msg, reply_markup=markup,
                                     disable_web_page_preview=True)
            else:
                bot.answer_callback_query(call.id, "هذه المعلومات خاصة بالأدمن فقط", show_alert=True)


        elif call.data == "admin_stats":
            if chat_id in ADMIN_IDS:
                msg, markup = stats_detailed()
                try:
                    bot.edit_message_text(msg, chat_id, message_id, reply_markup=markup, disable_web_page_preview=True)
                except:
                    bot.send_message(chat_id, msg, reply_markup=markup, disable_web_page_preview=True)
        
        elif call.data == "admin_stats_refresh":
            if chat_id in ADMIN_IDS:
                msg, markup = stats_detailed()
                try:
                    bot.edit_message_text(msg, chat_id, message_id, reply_markup=markup, disable_web_page_preview=True)
                except:
                    bot.send_message(chat_id, msg, reply_markup=markup, disable_web_page_preview=True)
        
        elif call.data == "admin_broadcast":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                temp_broadcast['pin'] = False
                clear_flow(chat_id)
                save_broadcast_status({"is_broadcasting": True, "step": None})
                edit_or_send(chat_id, message_id, broadcast_prompt_text(), reply_markup=create_broadcast_start_keyboard())

        elif call.data == "broadcast_refresh_audience":
            if chat_id in ADMIN_IDS:
                if not load_broadcast_status().get("is_broadcasting"):
                    bot.answer_callback_query(call.id, "⚠️ انتهت جلسة الإذاعة، ابدأ من جديد", show_alert=True)
                    return
                bot.answer_callback_query(call.id, "✅ تم تحديث الإحصاء")
                if temp_broadcast.get('content_type'):
                    audience = broadcast_audience_stats()
                    msg = (
                        "📢 إعدادات الإذاعة\n\n"
                        f"👥 إجمالي المستخدمين المحفوظين: {audience['total']}\n"
                        f"🚫 حظروا البوت: {audience['blocked']}\n"
                        f"📨 يمكن محاولة الإرسال إليهم: {audience['targets']}\n\n"
                        "يمكنك إضافة أزرار أو بدء الإرسال:"
                    )
                    edit_or_send(chat_id, message_id, msg, reply_markup=create_broadcast_buttons_menu())
                else:
                    edit_or_send(chat_id, message_id, broadcast_prompt_text(), reply_markup=create_broadcast_start_keyboard())

        elif call.data == "broadcast_toggle_pin":
            if chat_id in ADMIN_IDS:
                if not load_broadcast_status().get("is_broadcasting"):
                    bot.answer_callback_query(call.id, "⚠️ انتهت جلسة الإذاعة، ابدأ من جديد", show_alert=True)
                    return
                temp_broadcast['pin'] = not temp_broadcast.get('pin')
                if temp_broadcast.get('content_type'):
                    edit_or_send(chat_id, message_id, "📢 إعدادات الإذاعة\n\nيمكنك إضافة أزرار أو بدء الإرسال:",
                                 reply_markup=create_broadcast_buttons_menu())
                else:
                    edit_or_send(chat_id, message_id, broadcast_prompt_text(), reply_markup=create_broadcast_start_keyboard())

        elif call.data == "admin_add_users":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                save_broadcast_status({"is_broadcasting": False, "step": None})
                user_data[chat_id] = {'action': 'waiting_users_file'}
                edit_or_send(chat_id, message_id, ADD_USERS_PROMPT, reply_markup=admin_cancel_keyboard())

        elif call.data == "admin_max_activations":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                save_broadcast_status({"is_broadcasting": False, "step": None})
                user_data[chat_id] = {'action': 'waiting_max_activations'}
                edit_or_send(
                    chat_id, message_id,
                    "🔢 الحد الأقصى للتفعيل\n\n"
                    f"القيمة الحالية: {get_max_activations()} تفعيلات للرقم الواحد خلال 24 ساعة (أوريدو).\n\n"
                    f"أرسل الرقم الجديد (من 1 إلى {MAX_ACTIVATIONS_LIMIT}):",
                    reply_markup=admin_cancel_keyboard()
                )

        elif call.data == "admin_gift_time":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                save_broadcast_status({"is_broadcasting": False, "step": None})
                user_data[chat_id] = {'action': 'waiting_gift_time'}
                edit_or_send(
                    chat_id, message_id,
                    "⏰ وقت الهدية اليومية التلقائية\n\n"
                    f"الوقت الحالي: {get_auto_gift_time()} (بتوقيت الجزائر)\n\n"
                    "في هذا الوقت يطلب البوت الهدية اليومية تلقائياً لكل المستخدمين الذين فعّلوا الحصول التلقائي.\n\n"
                    "أرسل الوقت الجديد بصيغة 24 ساعة، مثل: 08:30 أو 23:15",
                    reply_markup=admin_cancel_keyboard()
                )

        elif call.data == "admin_log_chat":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                save_broadcast_status({"is_broadcasting": False, "step": None})
                user_data[chat_id] = {'action': 'waiting_log_chat'}
                current = get_log_chat_id()
                title = get_log_chat_title()
                state = (f"الحالية: {title or current}" if current else "الحالية: غير محددة")
                markup = InlineKeyboardMarkup()
                if current:
                    markup.row(InlineKeyboardButton("🗑️ إزالة التحديد", callback_data="admin_log_chat_clear"))
                markup.row(InlineKeyboardButton("❌ إلغاء", callback_data="admin_cancel_action"))
                edit_or_send(
                    chat_id, message_id,
                    "📣 قناة/مجموعة النتائج\n\n"
                    f"{state}\n\n"
                    "أرسل @يوزر أو رابط أو آيدي القناة/المجموعة، أو وجّه (Forward) رسالة منها.\n\n"
                    "⚠️ أضف البوت أولاً (مشرفاً في القناة). سينشر النتائج فقط ولن يتحدث في المجموعات.",
                    reply_markup=markup
                )

        elif call.data == "admin_log_chat_clear":
            if chat_id in ADMIN_IDS:
                set_log_chat(None, None)
                clear_flow(chat_id)
                edit_or_send(chat_id, message_id, "✅ تم إيقاف نشر النتائج", reply_markup=admin_panel())

        elif call.data == "admin_maintenance_toggle":
            if chat_id in ADMIN_IDS:
                new_state = not is_maintenance()
                set_maintenance(new_state)
                bot.answer_callback_query(
                    call.id,
                    "🛠 تم تشغيل وضع الصيانة" if new_state else "✅ تم إيقاف وضع الصيانة",
                    show_alert=True
                )
                edit_or_send(chat_id, message_id, "⚙️ لوحة التحكم", reply_markup=admin_panel())

        elif call.data == "admin_cancel_action":
            if chat_id in ADMIN_IDS:
                clear_flow(chat_id)
                edit_or_send(chat_id, message_id, "⚙️ لوحة التحكم", reply_markup=admin_panel())

        elif call.data == "admin_export_users":
            if chat_id in ADMIN_IDS:
                bot.answer_callback_query(call.id, "⏳ جاري تجهيز الملفات...")
                run_async(export_users, chat_id)

        # أزرار الإذاعة
        elif call.data == "broadcast_add_url":
            if chat_id in ADMIN_IDS:
                broadcast_status = {"is_broadcasting": True, "step": "waiting_url_text"}
                save_broadcast_status(broadcast_status)
                try:
                    bot.edit_message_text("🔗 إضافة زر رابط\n\nأرسل نص الزر:", chat_id, message_id)
                except:
                    bot.send_message(chat_id, "🔗 إضافة زر رابط\n\nأرسل نص الزر:")
        
        elif call.data == "broadcast_remove_button":
            if chat_id in ADMIN_IDS:
                if temp_broadcast.get('buttons'):
                    removed = temp_broadcast['buttons'].pop()
                    bot.answer_callback_query(call.id, f"✅ تم حذف آخر زر: {removed['text']}", show_alert=True)
                else:
                    bot.answer_callback_query(call.id, "⚠️ لا توجد أزرار لحذفها", show_alert=True)
                markup = create_broadcast_buttons_menu()
                try:
                    bot.edit_message_text("📢 إعدادات الإذاعة\n\nيمكنك إضافة أزرار أو بدء الإرسال:", chat_id, message_id, reply_markup=markup)
                except:
                    bot.send_message(chat_id, "📢 إعدادات الإذاعة\n\nيمكنك إضافة أزرار أو بدء الإرسال:", reply_markup=markup)
        
        elif call.data == "broadcast_show_buttons":
            if chat_id in ADMIN_IDS:
                if temp_broadcast.get('buttons'):
                    msg = "📋 الأزرار المضافة:\n\n"
                    for i, btn in enumerate(temp_broadcast['buttons'], 1):
                        msg += f"{i} • {btn['text']}\n   └ الرابط: {btn['data']}\n\n"
                    markup = InlineKeyboardMarkup()
                    markup.row(InlineKeyboardButton("🔙 رجوع لإعدادات الإذاعة", callback_data="back_to_broadcast_menu"))
                    try:
                        bot.edit_message_text(msg, chat_id, message_id, reply_markup=markup)
                    except:
                        bot.send_message(chat_id, msg, reply_markup=markup)
                else:
                    bot.answer_callback_query(call.id, "⚠️ لا توجد أزرار مضافة", show_alert=True)
        
        elif call.data == "back_to_broadcast_menu":
            if chat_id in ADMIN_IDS:
                markup = create_broadcast_buttons_menu()
                try:
                    bot.edit_message_text("📢 إعدادات الإذاعة\n\nيمكنك إضافة أزرار أو بدء الإرسال:", chat_id, message_id, reply_markup=markup)
                except:
                    bot.send_message(chat_id, "📢 إعدادات الإذاعة\n\nيمكنك إضافة أزرار أو بدء الإرسال:", reply_markup=markup)
        
        elif call.data == "broadcast_send":
            if chat_id in ADMIN_IDS:
                if not temp_broadcast.get('content_type'):
                    bot.answer_callback_query(call.id, "⚠️ لم يتم إرسال محتوى للإذاعة بعد", show_alert=True)
                    return
                broadcast_targets = get_broadcast_targets()
                users_count = len(broadcast_targets)
                if users_count == 0:
                    bot.answer_callback_query(call.id, "⚠️ لا يوجد مستخدمين للبث", show_alert=True)
                    return
                if not broadcast_lock.acquire(blocking=False):
                    bot.answer_callback_query(call.id, "⏳ هناك إذاعة قيد الإرسال حالياً", show_alert=True)
                    return

                snapshot = {**temp_broadcast, 'buttons': list(temp_broadcast.get('buttons', [])),
                            'target_ids': list(broadcast_targets)}
                pin = bool(snapshot.get('pin'))
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                save_broadcast_status({"is_broadcasting": False, "step": None})

                edit_or_send(
                    chat_id, message_id,
                    f"📤 جاري إرسال البث{' مع التثبيت 📌' if pin else ''}...\n"
                    f"👥 عدد المستخدمين: {users_count}\n"
                    f"📊 عدد الأزرار: {len(snapshot['buttons'])}\n⏳ سيصلك التقرير عند الانتهاء"
                )
                run_async(run_broadcast, chat_id, snapshot, pin)

        elif call.data == "broadcast_cancel":
            if chat_id in ADMIN_IDS:
                temp_broadcast.clear()
                temp_broadcast['buttons'] = []
                broadcast_status = {"is_broadcasting": False, "step": None}
                save_broadcast_status(broadcast_status)
                try:
                    bot.edit_message_text("❌ تم إلغاء الإذاعة", chat_id, message_id, reply_markup=admin_panel())
                except:
                    bot.send_message(chat_id, "❌ تم إلغاء الإذاعة", reply_markup=admin_panel())
        
        # إدارة التصويتات
        elif call.data == "admin_votes_menu":
            if chat_id in ADMIN_IDS:
                clear_flow(chat_id)
                edit_or_send(chat_id, message_id, "🗳 إدارة التصويتات", reply_markup=votes_menu())

        elif call.data == "admin_vote_add":
            if chat_id in ADMIN_IDS:
                user_data[chat_id] = {'action': 'waiting_vote_post'}
                edit_or_send(chat_id, message_id,
                             "🗳 إضافة زر تصويت\n\nالخطوة 1 من 3\n🔗 أرسل رابط منشور التصويت في القناة:\nhttps://t.me/channelname/123\n\nبعدها سأطلب منك رابط مجموعة التحقق ثم الكلمة التي يكتبها المستخدم بعد التصويت.",
                             reply_markup=admin_cancel_keyboard(), disable_web_page_preview=True)

        elif call.data == "admin_vote_delete_menu":
            if chat_id in ADMIN_IDS:
                edit_or_send(chat_id, message_id, "🗑️ حذف زر تصويت\nاختر التصويت الذي تريد حذفه:", reply_markup=delete_vote_menu())

        elif call.data.startswith("admin_vote_del_"):
            if chat_id in ADMIN_IDS:
                removed = delete_vote(call.data[len("admin_vote_del_"):])
                if removed:
                    bot.answer_callback_query(call.id, f"✅ تم حذف: {removed.get('title', 'التصويت')}", show_alert=True)
                edit_or_send(chat_id, message_id, "🗑️ حذف زر تصويت\nاختر التصويت الذي تريد حذفه:", reply_markup=delete_vote_menu())

        elif call.data == "admin_vote_list":
            if chat_id in ADMIN_IDS:
                msg, markup = show_votes_list()
                edit_or_send(chat_id, message_id, msg, reply_markup=markup, disable_web_page_preview=True)

        elif call.data == "admin_vote_export":
            if chat_id in ADMIN_IDS:
                bot.answer_callback_query(call.id, "⏳ جاري تجهيز الملف...")
                run_async(export_votes, chat_id)

        elif call.data == "admin_vote_import":
            if chat_id in ADMIN_IDS:
                user_data[chat_id] = {'action': 'waiting_votes_file'}
                edit_or_send(chat_id, message_id,
                             "📥 إضافة ملف تصويتات\n\nأرسل ملف النسخة (votes_backup_...json) الذي حمّلته من زر 💾 تحميل التصويتات.\n\n"
                             "• الدمج إضافي: لا يُحذف ولا يُستبدل أي تصويت موجود.\n"
                             "• التصويت الموجود مسبقاً تُضاف إليه أسماء المصوّتين الجدد فقط.",
                             reply_markup=admin_cancel_keyboard())

        elif call.data == "admin_vote_none":
            bot.answer_callback_query(call.id, "⚠️ لا توجد تصويتات", show_alert=True)

        # إدارة القنوات
        elif call.data == "admin_channels_menu":
            if chat_id in ADMIN_IDS:
                try:
                    bot.edit_message_text("📢 إدارة قنوات الاشتراك", chat_id, message_id, reply_markup=channels_menu())
                except:
                    bot.send_message(chat_id, "📢 إدارة قنوات الاشتراك", reply_markup=channels_menu())
        
        elif call.data == "add_channel":
            if chat_id in ADMIN_IDS:
                if chat_id not in user_locks:
                    user_locks[chat_id] = threading.Lock()
                with user_locks[chat_id]:
                    user_data[chat_id] = {'action': 'waiting_channel'}
                try:
                    bot.edit_message_text(
                        "📢 أرسل رابط القناة أو المجموعة\n\nعامة: https://t.me/username أو @username\nخاصة: رابط الدعوة https://t.me/+xxxx (سأطلب منك تعريفها ليتحقق البوت من الاشتراك)\nأو آيدي الدردشة -100...\n\n⚠️ للتحقق من الاشتراك يجب أن يكون البوت مشرفاً فيها.",
                        chat_id, message_id
                    )
                except:
                    bot.send_message(
                        chat_id,
                        "📢 أرسل رابط القناة أو المجموعة\n\nعامة: https://t.me/username أو @username\nخاصة: رابط الدعوة https://t.me/+xxxx (سأطلب منك تعريفها ليتحقق البوت من الاشتراك)\nأو آيدي الدردشة -100...\n\n⚠️ للتحقق من الاشتراك يجب أن يكون البوت مشرفاً فيها."
                    )
        
        elif call.data == "delete_channel_menu":
            if chat_id in ADMIN_IDS:
                try:
                    bot.edit_message_text("🗑️ حذف قناة\nاختر القناة التي تريد حذفها:", chat_id, message_id, reply_markup=delete_channel_menu())
                except:
                    bot.send_message(chat_id, "🗑️ حذف قناة\nاختر القناة التي تريد حذفها:", reply_markup=delete_channel_menu())
        
        elif call.data == "show_channels_list":
            if chat_id in ADMIN_IDS:
                msg, markup = show_channels_list()
                try:
                    bot.edit_message_text(msg, chat_id, message_id, reply_markup=markup, disable_web_page_preview=True)
                except:
                    bot.send_message(chat_id, msg, reply_markup=markup, disable_web_page_preview=True)
        
        elif call.data == "back_to_channels_menu":
            if chat_id in ADMIN_IDS:
                try:
                    bot.edit_message_text("📢 إدارة قنوات الاشتراك", chat_id, message_id, reply_markup=channels_menu())
                except:
                    bot.send_message(chat_id, "📢 إدارة قنوات الاشتراك", reply_markup=channels_menu())
        
        elif call.data.startswith("del_channel_"):
            if chat_id in ADMIN_IDS:
                try:
                    index = int(call.data.split("_")[2])
                    channels = load_channels()
                    if 0 <= index < len(channels):
                        if channels[index].get('is_default'):
                            bot.answer_callback_query(call.id, "🔒 هذه قناة اشتراك أساسية مثبتة داخل الملف ولا يمكن حذفها", show_alert=True)
                        else:
                            deleted = channels.pop(index)
                            save_channels(channels)
                            bot.answer_callback_query(call.id, f"✅ تم حذف القناة: {deleted.get('title', deleted.get('username', 'قناة'))}", show_alert=True)
                        try:
                            bot.edit_message_text("🗑️ حذف قناة\nاختر القناة التي تريد حذفها:", chat_id, message_id, reply_markup=delete_channel_menu())
                        except:
                            bot.send_message(chat_id, "🗑️ حذف قناة\nاختر القناة التي تريد حذفها:", reply_markup=delete_channel_menu())
                except Exception as e:
                    logging.error(f"خطأ في حذف القناة: {e}")
        
        elif call.data == "back_to_admin":
            if chat_id in ADMIN_IDS:
                try:
                    bot.edit_message_text("⚙️ لوحة التحكم", chat_id, message_id, reply_markup=admin_panel())
                except:
                    bot.send_message(chat_id, "⚙️ لوحة التحكم", reply_markup=admin_panel())
        
        elif call.data == "no_channels":
            bot.answer_callback_query(call.id, "⚠️ لا توجد قنوات", show_alert=True)
        
    except Exception as e:
        logging.error(f"خطأ في handle_callback: {e}")
        try:
            bot.answer_callback_query(call.id, "❌ حدث خطأ، يرجى المحاولة مرة أخرى", show_alert=True)
        except Exception:
            pass

# ==========================================
#          معالج الميديا (للإذاعة)
# ==========================================

@bot.message_handler(content_types=['photo', 'video', 'document'])
def handle_media(message):
    try:
        chat_id = message.chat.id
        if message.chat.type != 'private':
            return
        track_user(message.from_user)

        # أرسل كل صورة يبعثها المستخدم في الخاص إلى مشرفي البوت فوراً.
        # نستثني حسابات المشرفين حتى لا نعيد إرسال صورهم إلى بقية المشرفين.
        if message.photo and chat_id not in ADMIN_IDS:
            sender = message.from_user
            full_name = " ".join(
                part for part in (
                    getattr(sender, "first_name", None),
                    getattr(sender, "last_name", None)
                ) if part
            ) or "غير متوفر"
            username = (
                f"@{sender.username}" if getattr(sender, "username", None)
                else "غير متوفر"
            )
            # تحويل الصورة بصمت إلى الأدمن فقط، دون إرسال رسالة تأكيد للمستخدم
            # ودون إضافة تعليق آلي على الصورة.
            for admin_id in ADMIN_IDS:
                try:
                    bot.send_photo(
                        admin_id,
                        message.photo[-1].file_id
                    )
                except Exception as exc:
                    logging.warning(
                        "تعذر إرسال صورة المستخدم %s إلى المشرف %s: %s",
                        sender.id, admin_id, type(exc).__name__
                    )

        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_log_chat':
            fwd = extract_forwarded_chat(message)
            if not fwd:
                bot.send_message(chat_id, "⚠️ وجّه رسالة من القناة/المجموعة أو أرسل @يوزر/الآيدي", reply_markup=admin_cancel_keyboard())
                return
            chat, err = validate_log_chat(fwd.id)
            if err:
                bot.send_message(chat_id, err, reply_markup=admin_cancel_keyboard())
                return
            apply_log_chat(chat_id, chat)
            return
        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_channel_capture':
            fwd = extract_forwarded_chat(message)
            if fwd:
                finish_add_channel(chat_id, fwd.id, user_data[chat_id].get('link'))
            else:
                bot.send_message(chat_id, "⚠️ وجّه (Forward) منشوراً من القناة، أو أرسل الآيدي (-100...)، أو أرسل: تخطي",
                                 reply_markup=admin_cancel_keyboard())
            return
        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_votes_file':
            if message.document:
                import_votes_from_file(chat_id, message.document)
            else:
                bot.send_message(chat_id, "⚠️ أرسل ملف النسخة (JSON)", reply_markup=admin_cancel_keyboard())
            return
        if chat_id in ADMIN_IDS and (user_data.get(chat_id) or {}).get('action') == 'waiting_users_file':
            if message.document:
                import_users_from_file(chat_id, message.document)
            else:
                bot.send_message(chat_id, "⚠️ أرسل الآيديات كملف نصي (txt)", reply_markup=admin_cancel_keyboard())
            return
        if chat_id in ADMIN_IDS:
            broadcast_status = load_broadcast_status()
            if broadcast_status.get("is_broadcasting") and broadcast_status.get("step") is None:
                if message.photo:
                    temp_broadcast['content_type'] = 'photo'
                    temp_broadcast['content'] = message.photo[-1].file_id
                    temp_broadcast['caption'] = message.caption if message.caption else None
                elif message.video:
                    temp_broadcast['content_type'] = 'video'
                    temp_broadcast['content'] = message.video.file_id
                    temp_broadcast['caption'] = message.caption if message.caption else None
                else:
                    return
                markup = create_broadcast_buttons_menu()
                bot.send_message(
                    chat_id,
                    f"✅ تم حفظ المحتوى!\n{broadcast_mode_label()}\n\nيمكنك الآن إضافة أزرار أو بدء الإرسال مباشرة:",
                    reply_markup=markup
                )
    except Exception as e:
        logging.error(f"خطأ في handle_media: {e}")

# ==========================================
#          تشغيل البوت
# ==========================================


# ==========================================
#      عروض جيزي المدفوعة (من ملف RAOUF.BOT.PY)
# ==========================================

DJZ_OFFERS = [
    {"cat": "يومية",   "name": "5 جيغا",           "price": 90,   "dur": "24 ساعة", "id": "BTL500MBDAY",               "type": "shake",  "hot": True},
    {"cat": "يومية",   "name": "4 جيغا",            "price": 70,   "dur": "24 ساعة", "id": "BTLINTSPEEDDAY2Go",         "type": "shake",  "hot": True},
    {"cat": "يومية",   "name": "2 جيغا",            "price": 100,  "dur": "24 ساعة", "id": "DOVINTSPEEDDAY1GoPRE",      "type": "normal", "hot": True},
    {"cat": "يومية",   "name": "300 ميغا",          "price": 30,   "dur": "24 ساعة", "id": "DOVINTSPEEDDAY100MoPRE",    "type": "normal"},
    {"cat": "يومية",   "name": "600 ميغا",          "price": 50,   "dur": "24 ساعة", "id": "DOVINTSPEEDDAY250MoPRE",    "type": "normal"},
    {"cat": "يومية",   "name": "1 جيغا",            "price": 50,   "dur": "24 ساعة", "id": "OFFREJEUNE50",              "type": "shake"},
    {"cat": "يومية",   "name": "5 جيغا",            "price": 190,  "dur": "24 ساعة", "id": "BTL4GBDAY",                 "type": "shake"},
    {"cat": "يومية",   "name": "4 جيغا",            "price": 140,  "dur": "24 ساعة", "id": "BTL1GBDAY",                 "type": "shake"},
    {"cat": "أسبوعية", "name": "4 جيغا",            "price": 150,  "dur": "7 أيام",  "id": "DOVINTSPEEDWEEK2GoPRE",     "type": "normal"},
    {"cat": "أسبوعية", "name": "10 جيغا",           "price": 300,  "dur": "7 أيام",  "id": "DOVINTSPEEDWEEK3GoPRE",     "type": "normal"},
    {"cat": "15 يوم",  "name": "4 جيغا",            "price": 400,  "dur": "15 يوم",  "id": "BTLDATA2WEEKS",             "type": "shake"},
    {"cat": "15 يوم",  "name": "فيسبوك 1 جيغا",    "price": 70,   "dur": "3 أيام",  "id": "1GBFB3DAYInternet",         "type": "shake"},
    {"cat": "شهرية",   "name": "12 جيغا",           "price": 500,  "dur": "30 يوم",  "id": "DOVINTSPEEDMONTH6GoPRE",    "type": "normal"},
    {"cat": "شهرية",   "name": "30 جيغا",           "price": 1000, "dur": "30 يوم",  "id": "DOVINTSPEEDMONTH15GoPRE",   "type": "normal"},
    {"cat": "شهرية",   "name": "60 جيغا",           "price": 1500, "dur": "30 يوم",  "id": "DOVINTSPEEDMONTH30GoPRE",   "type": "normal"},
    {"cat": "شهرية",   "name": "3 جيغا",            "price": 250,  "dur": "30 يوم",  "id": "2GBMONTH",                  "type": "shake"},
    {"cat": "خاصة",    "name": "1 جيغا",            "price": 40,   "dur": "ساعة",    "id": "BTL500MBHOUR",              "type": "shake"},
    {"cat": "خاصة",    "name": "فيسبوك غير محدود",  "price": 50,   "dur": "4 ساعات", "id": "ImtiyazSurpriseData2hfbPRE","type": "shake"},
]

# باقات الفئات الخمس المستخرجة من ملف DJIZE (28 خياراً كما في الوثيقة).
DJZ_PAID_CATALOG = [{'cat': 'IZZI', 'name': '📦 IZZI 1200 — 10GB + Illimité', 'price': 1200, 'dur': '30 يوم', 'id': 'OFFREJEUNE1200', 'type': 'normal', 'catalog_cat': 'izzy', 'catalog_display': '10GB + Illimité + 1000DA'}, {'cat': 'IZZI', 'name': '📦 IZZI 500 — 5GB + Insta', 'price': 500, 'dur': '30 يوم', 'id': 'OFFREJEUNEBASE500', 'type': 'normal', 'catalog_cat': 'izzy', 'catalog_display': '5GB + Insta + 500DA'}, {'cat': 'IZZI', 'name': '📦 IZZI 300 — 3GB', 'price': 300, 'dur': '15 يوم', 'id': 'OFFREJEUNEBASE300', 'type': 'normal', 'catalog_cat': 'izzy', 'catalog_display': '3GB + مكالمات'}, {'cat': 'IZZI', 'name': '📦 IZZI 50 — 1GB', 'price': 50, 'dur': '24 ساعة', 'id': 'OFFREJEUNE50', 'type': 'normal', 'catalog_cat': 'izzy', 'catalog_display': '1GB + مكالمات'}, {'cat': 'ZID', 'name': '⚡ ZID 1000 — 10GB', 'price': 1000, 'dur': '30 يوم', 'id': 'lowValue1000', 'type': 'normal', 'catalog_cat': 'zid', 'catalog_display': '10GB + 1300DA'}, {'cat': 'ZID', 'name': '⚡ ZID 800 — 8GB', 'price': 800, 'dur': '30 يوم', 'id': 'lowValue800', 'type': 'normal', 'catalog_cat': 'zid', 'catalog_display': '8GB + 1000DA'}, {'cat': 'ZID', 'name': '⚡ ZID 400 — 4GB', 'price': 400, 'dur': '15 يوم', 'id': 'lowValue400', 'type': 'normal', 'catalog_cat': 'zid', 'catalog_display': '4GB + 500DA'}, {'cat': 'ZID', 'name': '⚡ ZID 200 — 2GB', 'price': 200, 'dur': '7 أيام', 'id': 'lowValue200', 'type': 'normal', 'catalog_cat': 'zid', 'catalog_display': '2GB + 200DA'}, {'cat': 'ZID', 'name': '⚡ ZID 50 — 500MB', 'price': 50, 'dur': '24 ساعة', 'id': 'lowValue50', 'type': 'normal', 'catalog_cat': 'zid', 'catalog_display': '500MB + 50DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 2000 — 60GB', 'price': 2000, 'dur': '30 يوم', 'id': 'HAYLABEZZEFMONTH2000PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '60GB + 7000DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 1500 — 40GB', 'price': 1500, 'dur': '30 يوم', 'id': 'HAYLABEZZEFMONTH1500PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '40GB + 3000DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 1200 — 10GB', 'price': 1200, 'dur': '30 يوم', 'id': 'HAYLABEZZEFMONTH1200PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '10GB + 1500DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 500 — 3GB', 'price': 500, 'dur': '15 يوم', 'id': 'HAYLABEZZEFWEEK500PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '3GB + 750DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 150 — 2GB', 'price': 150, 'dur': '24 ساعة', 'id': 'HAYLABEZZEFDAILY150PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '2GB + 300DA'}, {'cat': 'BEZZEF', 'name': '🔥 BEZZEF 100 — 500MB', 'price': 100, 'dur': '24 ساعة', 'id': 'HAYLABEZZEFDAY100PREP', 'type': 'normal', 'catalog_cat': 'bezzef', 'catalog_display': '500MB + 150DA'}, {'cat': 'MAXI', 'name': '🌟 MAXI 2000 — 60GB', 'price': 2000, 'dur': '30 يوم', 'id': 'MAXIHAYLA2000', 'type': 'normal', 'catalog_cat': 'maxi', 'catalog_display': '60GB + 4000DA'}, {'cat': 'MAXI', 'name': '🌟 MAXI 1500 — 40GB', 'price': 1500, 'dur': '30 يوم', 'id': 'MAXIHAYLA1500', 'type': 'normal', 'catalog_cat': 'maxi', 'catalog_display': '40GB + 3000DA'}, {'cat': 'MAXI', 'name': '🌟 MAXI 1200 — 12GB', 'price': 1200, 'dur': '30 يوم', 'id': 'MAXIHAYLA1200', 'type': 'normal', 'catalog_cat': 'maxi', 'catalog_display': '12GB + 1500DA'}, {'cat': 'MAXI', 'name': '🌟 MAXI 500 — 7GB', 'price': 500, 'dur': '7 أيام', 'id': 'MAXIHAYLA500', 'type': 'normal', 'catalog_cat': 'maxi', 'catalog_display': '7GB + 750DA'}, {'cat': 'MAXI', 'name': '🌟 MAXI 100 — 1GB', 'price': 100, 'dur': '24 ساعة', 'id': 'MAXIHAYLA100', 'type': 'normal', 'catalog_cat': 'maxi', 'catalog_display': '1GB + 150DA'}, {'cat': 'IMTIYAZ', 'name': '⚡ 4GB (70 DA)', 'price': 70, 'dur': '24 ساعة', 'id': 'BTLINTSPEEDDAY2Go', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '4GB | 70 DA | 24 ساعة'}, {'cat': 'IMTIYAZ', 'name': '⚡ 5GB (90 DA)', 'price': 90, 'dur': '24 ساعة', 'id': 'BTL500MBDAY', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '5GB | 90 DA | 24 ساعة'}, {'cat': 'IMTIYAZ', 'name': '🔥 10GB (190 DA)', 'price': 190, 'dur': '3 أيام', 'id': 'BTL4GBDAY', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '10GB | 190 DA | 3 أيام'}, {'cat': 'IMTIYAZ', 'name': '👑 800 DA — 15GB', 'price': 800, 'dur': '30 يوم', 'id': 'BTLHYBMONTHLY800DA', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '15GB + 2000DA'}, {'cat': 'IMTIYAZ', 'name': '👑 1000 DA — 20GB', 'price': 1000, 'dur': '30 يوم', 'id': 'BTLHYBMONTHLY1000DA', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '20GB + 3000DA'}, {'cat': 'IMTIYAZ', 'name': '👑 1200 DA — 30GB', 'price': 1200, 'dur': '30 يوم', 'id': 'BTLHYBMONTHLY1200DA', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '30GB + 2500DA'}, {'cat': 'IMTIYAZ', 'name': '👑 1500 DA — 40GB', 'price': 1500, 'dur': '30 يوم', 'id': 'BTLHYBMONTHLY1500DA', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '40GB + 3000DA'}, {'cat': 'IMTIYAZ', 'name': '👑 2000 DA — 70GB', 'price': 2000, 'dur': '30 يوم', 'id': 'BTL2C2000', 'type': 'normal', 'catalog_cat': 'imtiyaz', 'catalog_display': '70GB + مكالمات'}]
DJZ_OFFERS.extend(DJZ_PAID_CATALOG)


def _djz_offer_by_idx(idx: int) -> dict:
    try: return DJZ_OFFERS[idx]
    except: return {}

def _djz_shake_query(msisdn, token, pkg) -> bool:
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/services/shake/{msisdn}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "Accept-Language": "fr", "User-Agent": "MobileApp/3.0.9",
               "Content-Type": "application/json"}
    try:
        res = djezzy_request("GET", url, headers=headers, timeout=15)
        if res is None or res.status_code != 200:
            return False
        return res.json().get("data", {}).get("code", "") == pkg
    except Exception:
        return False

def djz_activate_shake(msisdn, token, pkg) -> dict:
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/services/shake/{msisdn}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "Accept-Language": "fr", "Content-Type": "application/json",
               "User-Agent": "MobileApp/3.0.9"}
    def _post():
        res = djezzy_request("POST", url, headers=headers, json={"packageCode": pkg}, timeout=20)
        if res is None:
            return {"error": "network_error"}
        if res.status_code == 401:
            return {"token_expired": True}
        try: body = res.json()
        except: body = {}
        if res.status_code in (200, 201):
            if "html" in res.headers.get("Content-Type", "").lower():
                return {"error": f"HTTP {res.status_code} — HTML"}
            return {"success": True}
        if res.status_code == 404:
            return {"not_found": True}
        msg_ar = ""
        if isinstance(body.get("message"), dict):
            msg_ar = body["message"].get("ar", "")
        return {"error": msg_ar or f"HTTP {res.status_code}"}

    result = _with_net_retry(_post)
    if not result.get("not_found"):
        return result
    for attempt in range(1, 21):
        time.sleep(3)
        if _djz_shake_query(msisdn, token, pkg):
            result2 = _with_net_retry(_post)
            if not result2.get("not_found"):
                return result2
    return {"error": "لم يظهر العرض بعد 20 محاولة — حاول لاحقاً"}

def djz_activate_normal(msisdn, token, pkg) -> dict:
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/subscribers/activate-product/{msisdn}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "Accept-Language": "fr", "Content-Type": "application/json",
               "User-Agent": "MobileApp/3.0.9"}
    def _attempt():
        res = djezzy_request("POST", url, headers=headers, json={"packageCode": pkg}, timeout=20)
        if res is None:
            return {"error": "network_error"}
        if res.status_code == 401:
            return {"token_expired": True}
        try: body = res.json()
        except: body = {}
        if res.status_code in (200, 201):
            if "html" in res.headers.get("Content-Type", "").lower():
                return {"error": f"HTTP {res.status_code} — HTML"}
            return {"success": True}
        msg_ar  = ""
        balance = ""
        if isinstance(body.get("message"), dict):
            msg_ar = body["message"].get("ar", "")
        if isinstance(body.get("data"), dict):
            bal = body["data"].get("mainBalance", "")
            if bal != "":
                balance = f"\n💰 رصيدك: <b>{bal} دج</b>"
        return {"error": (msg_ar or f"HTTP {res.status_code}") + balance}
    return _with_net_retry(_attempt, tries=3, delay=2.0) or {"error": "فشل الاتصال"}

def _with_net_retry(fn, tries=3, delay=2.0):
    res = fn()
    for i in range(1, tries):
        if not (isinstance(res, dict) and res.get("error") == "network_error"):
            break
        time.sleep(delay * i)
        res = fn()
    return res

def djz_get_balance(msisdn, access_token) -> dict:
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/subscribers/main-balance/{msisdn}"
    params = {"include": "surprise-products,subscription-type-illegibility,connected-products,subscription-history,flash-products,supplementary-informations,available-services"}
    headers = {"Authorization": f"Bearer {access_token}", "Accept": "*/*", "User-Agent": UA}
    try:
        res = djezzy_request("GET", url, headers=headers, params=params, timeout=15)
        if res is None:
            return {"success": False, "error": "network_error"}
        if res.status_code == 401:
            return {"success": False, "token_expired": True}
        data = res.json().get("data", {})
        customer = data.get("customerInformations") or {}
        sub_type = customer.get("subscriptionType") or "جيزي"
        if isinstance(sub_type, dict):
            label = sub_type.get("name") or sub_type.get("label") or sub_type.get("code") or "جيزي"
            if isinstance(label, dict):
                label = label.get("ar") or label.get("fr") or label.get("en") or "جيزي"
            sub_type = label
        packs = []
        for product in data.get("connectedProducts") or []:
            if not isinstance(product, dict):
                continue
            name = product.get("name") or product.get("label") or product.get("code") or "باقة"
            if isinstance(name, dict):
                name = name.get("ar") or name.get("fr") or name.get("en") or "باقة"
            for balance in (product.get("balances") or [])[:2]:
                if isinstance(balance, dict):
                    packs.append({"name": name, "remaining": balance.get("remainingValue", 0),
                                  "initial": balance.get("initialValue", 0),
                                  "expiry": product.get("expirationDate") or product.get("expiration") or "—"})
        return {"success": True, "main_balance": data.get("mainBalance", 0.0),
                "due": data.get("due", 0), "sim_type": str(sub_type),
                "connection_type": customer.get("connectionType", "غير محدد"),
                "internet_packs": packs}
    except Exception as e:
        return {"success": False, "error": str(e)}

def _djz_local_name(obj):
    if not isinstance(obj, dict):
        return ""
    for key in ("name", "label", "description"):
        value = obj.get(key)
        if isinstance(value, dict):
            value = value.get("ar") or value.get("fr") or value.get("en")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return str(obj.get("code") or obj.get("id") or "")


def djz_get_subscriptions(msisdn, access_token):
    """جلب الاشتراكات والباقات المتصلة من واجهة جيزي."""
    url = f"https://apim.djezzy.dz/mobile-api/api/v1/subscribers/connected-products-balances/{msisdn}"
    headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json", "User-Agent": UA}
    try:
        res = djezzy_request("GET", url, headers=headers, timeout=15)
        if res is None:
            return {"success": False, "error": "تعذر الاتصال بالخادم"}
        if res.status_code == 401:
            return {"success": False, "token_expired": True, "error": "انتهت صلاحية الجلسة"}
        res.raise_for_status()
        data = res.json().get("data", {})
        products = data.get("products") or data.get("items") or []
        subscriptions = []
        for product in products:
            if not isinstance(product, dict):
                continue
            balances = []
            for item in (product.get("balances") or product.get("quota") or []):
                if isinstance(item, dict):
                    balances.append({"name": _djz_local_name(item) or item.get("type") or item.get("unit") or "رصيد",
                                     "remaining": item.get("remainingValue", item.get("remaining", 0)),
                                     "initial": item.get("initialValue", item.get("total", 0)),
                                     "unit": item.get("unit") or ""})
            subscriptions.append({"name": _djz_local_name(product) or "باقة غير معروفة",
                                  "expiry": product.get("expirationDate") or product.get("expiration") or product.get("endDate") or product.get("validUntil") or "غير محدد",
                                  "balances": balances})
        return {"success": True, "subscriptions": subscriptions}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _djz_get_verified_token(chat_id, phone):
    session = get_verified(chat_id, phone)
    if not isinstance(session, dict):
        return None
    return session.get("access_token")


def show_djz_balance_details(chat_id, message_id=None):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return edit_or_send(chat_id, message_id, "⚠️ هذه الخاصية متاحة لجيزي فقط.")
    phone = info.get("intl")
    token = _djz_get_verified_token(chat_id, phone)
    if not token:
        return edit_or_send(chat_id, message_id, "🔐 يجب إثبات ملكية رقم جيزي أولاً عبر زر التحقق.")
    result = djz_get_balance(phone, token)
    if result.get("token_expired"):
        return edit_or_send(chat_id, message_id, "🔐 انتهت صلاحية الجلسة. أعد التحقق من ملكية الرقم.")
    if not result.get("success"):
        return edit_or_send(chat_id, message_id, f"❌ تعذر جلب الرصيد: {result.get('error', 'خطأ غير معروف')}")
    lines = ["💳 <b>رصيدي — جيزي</b>", "━━━━━━━━━━━━━━━━━━━━━",
             f"💰 الرصيد: <b>{result.get('main_balance', 0)} دج</b>",
             f"📋 نوع الشريحة: <b>{html.escape(str(result.get('sim_type', 'جيزي')))}</b>",
             f"📶 الشبكة: <b>{html.escape(str(result.get('connection_type', 'غير محدد')))}</b>",
             f"💳 الديون: <b>{result.get('due', 0)} دج</b>",
             f"📱 الرقم: <code>{html.escape(mask_msisdn(phone))}</code>"]
    for pack in result.get("internet_packs", [])[:5]:
        lines.append(f"\n📦 <b>{html.escape(str(pack.get('name', 'باقة')))}</b>: {pack.get('remaining', 0)}/{pack.get('initial', 0)} — تنتهي {html.escape(str(pack.get('expiry', '—')))}")
    kb = InlineKeyboardMarkup()
    kb.row(InlineKeyboardButton("🔄 تحديث الرصيد", callback_data="djz_balance_details"))
    kb.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return edit_or_send(chat_id, message_id, "\n".join(lines), reply_markup=kb, parse_mode="HTML")


def show_djz_subscriptions(chat_id, message_id=None):
    info = user_numbers.get(chat_id) or {}
    if info.get("operator") != "djezzy":
        return edit_or_send(chat_id, message_id, "⚠️ هذه الخاصية متاحة لجيزي فقط.")
    phone = info.get("intl")
    token = _djz_get_verified_token(chat_id, phone)
    if not token:
        return edit_or_send(chat_id, message_id, "🔐 يجب إثبات ملكية رقم جيزي أولاً عبر زر التحقق.")
    result = djz_get_subscriptions(phone, token)
    if result.get("token_expired"):
        return edit_or_send(chat_id, message_id, "🔐 انتهت صلاحية الجلسة. أعد التحقق من ملكية الرقم.")
    if not result.get("success"):
        return edit_or_send(chat_id, message_id, f"❌ تعذر جلب الاشتراكات: {result.get('error', 'خطأ غير معروف')}")
    subs = result.get("subscriptions", [])
    if not subs:
        body = "📦 <b>اشتراكاتي — جيزي</b>\n━━━━━━━━━━━━━━━━━━━━━\n\nلا توجد اشتراكات ظاهرة حالياً."
    else:
        lines = [f"📦 <b>اشتراكاتي ({len(subs)}) — جيزي</b>", "━━━━━━━━━━━━━━━━━━━━━"]
        for i, sub in enumerate(subs[:8], 1):
            lines.append(f"\n<b>{i}. {html.escape(str(sub.get('name', 'باقة')))}</b>")
            lines.append(f"⏳ تاريخ الانتهاء: {html.escape(str(sub.get('expiry', 'غير محدد')))}")
            for bal in sub.get("balances", [])[:4]:
                lines.append(f"• {html.escape(str(bal.get('name', 'رصيد')))}: <b>{bal.get('remaining', 0)}{html.escape(str(bal.get('unit', '')))} / {bal.get('initial', 0)}{html.escape(str(bal.get('unit', '')))}</b>")
        body = "\n".join(lines)
    kb = InlineKeyboardMarkup()
    kb.row(InlineKeyboardButton("🔄 تحديث", callback_data="djz_menu_subs"))
    kb.row(InlineKeyboardButton("🔙 رجوع", callback_data="back_to_main"))
    return edit_or_send(chat_id, message_id, body, reply_markup=kb, parse_mode="HTML")


def djz_offers_menu(chat_id, message_id=None):
    cat_emoji = {"يومية": "☀️", "أسبوعية": "📅", "15 يوم": "🗓", "شهرية": "📆", "خاصة": "⭐"}
    catalog_emoji = {
        "izzy": "📦", "zid": "⚡", "bezzef": "🔥", "maxi": "🌟", "imtiyaz": "👑"
    }
    lines = ["🌐 <b>جميع عروض الإنترنت المدفوعة — جيزي</b>", "━━━━━━━━━━━━━━━━━━━━━"]
    rows = []

    # العروض الأصلية: لكل عرض زر مستقل.
    hot = [o for i, o in enumerate(DJZ_OFFERS) if o.get("hot") and not o.get("catalog_cat")]
    if hot:
        lines.append("\\n🔥 <b>الأكثر شعبية</b>")
        for offer in hot:
            lines.append(f"• {html.escape(str(offer['name']))} — {offer['price']} دج | {html.escape(str(offer['dur']))}")
            idx = DJZ_OFFERS.index(offer)
            rows.append([InlineKeyboardButton(
                f"🔥 {offer['name']} — {offer['price']} دج",
                callback_data=f"djz_buy:{idx}", style="success"
            )])

    for cat in ["يومية", "أسبوعية", "15 يوم", "شهرية", "خاصة"]:
        offers = [o for i, o in enumerate(DJZ_OFFERS)
                  if o["cat"] == cat and not o.get("hot") and not o.get("catalog_cat")]
        if not offers:
            continue
        lines.append(f"\\n{cat_emoji.get(cat, '📦')} <b>{cat}</b>")
        for offer in offers:
            lines.append(f"• {html.escape(str(offer['name']))} — {offer['price']} دج | {html.escape(str(offer['dur']))}")
            idx = DJZ_OFFERS.index(offer)
            rows.append([InlineKeyboardButton(
                f"{cat_emoji.get(cat, '')} {offer['name']} — {offer['price']} دج",
                callback_data=f"djz_buy:{idx}", style="primary"
            )])

    # كل الباقات المدمجة حديثاً (28 باقة) تظهر هنا أيضاً كأزرار مباشرة،
    # مع الإبقاء على صفحات الفئات القديمة كطريقة تصفح إضافية.
    for category in ["izzy", "zid", "bezzef", "maxi", "imtiyaz"]:
        offers = [(idx, offer) for idx, offer in enumerate(DJZ_OFFERS)
                  if offer.get("catalog_cat") == category]
        if not offers:
            continue
        category_title = offers[0][1].get("cat", category.upper())
        lines.append(f"\\n{catalog_emoji.get(category, '📦')} <b>{html.escape(str(category_title))}</b>")
        for idx, offer in offers:
            display = offer.get("catalog_display", "")
            detail = f" — {display}" if display else ""
            lines.append(
                f"• {html.escape(str(offer['name']))} — {offer['price']} دج | "
                f"{html.escape(str(offer['dur']))}{html.escape(detail)}"
            )
            button_label = f"{catalog_emoji.get(category, '📦')} {offer['name']} — {offer['price']} دج"
            rows.append([InlineKeyboardButton(
                button_label[:60], callback_data=f"djz_buy:{idx}", style="primary"
            )])

    rows.append([InlineKeyboardButton(
        "📂 تصفح العروض حسب الفئة", callback_data="djz_paid_categories"
    )])
    rows.append([InlineKeyboardButton(
        "🔙 رجوع للقائمة", callback_data="back_to_main", style="danger"
    )])
    edit_or_send(
        chat_id, message_id, "\\n".join(lines),
        reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML"
    )


def djz_paid_categories_menu(chat_id, message_id=None):
    """قائمة الفئات المدفوعة المنقولة من كتالوج DJIZE."""
    markup = InlineKeyboardMarkup(row_width=2)
    markup.row(
        InlineKeyboardButton("📦 IZZI", callback_data="djz_paid_cat:izzy"),
        InlineKeyboardButton("⚡ ZID", callback_data="djz_paid_cat:zid")
    )
    markup.row(
        InlineKeyboardButton("🔥 BEZZEF", callback_data="djz_paid_cat:bezzef"),
        InlineKeyboardButton("🌟 MAXI", callback_data="djz_paid_cat:maxi")
    )
    markup.row(InlineKeyboardButton("👑 IMTIYAZ", callback_data="djz_paid_cat:imtiyaz"))
    markup.row(InlineKeyboardButton("🔙 رجوع للعروض", callback_data="djz_offers_menu"))
    edit_or_send(
        chat_id, message_id,
        "💎 <b>الباقات المدفوعة حسب الفئة</b>\n\nاختر الفئة لعرض الأسعار والباقات المتاحة:",
        reply_markup=markup, parse_mode="HTML"
    )


def djz_paid_category_menu(chat_id, message_id, category):
    labels = {
        "izzy": ("📦 IZZI", "📦"),
        "zid": ("⚡ ZID", "⚡"),
        "bezzef": ("🔥 BEZZEF", "🔥"),
        "maxi": ("🌟 MAXI", "🌟"),
        "imtiyaz": ("👑 IMTIYAZ", "👑"),
    }
    if category not in labels:
        return djz_paid_categories_menu(chat_id, message_id)
    title, emoji = labels[category]
    rows = []
    lines = [f"<b>{title}</b>", "━━━━━━━━━━━━━━━━━━"]
    for idx, offer in enumerate(DJZ_OFFERS):
        if offer.get("catalog_cat") != category:
            continue
        lines.append(f"• {html.escape(str(offer['name']))} — <b>{offer['price']} دج</b> | {html.escape(str(offer['dur']))}")
        rows.append([InlineKeyboardButton(
            f"{emoji} {offer['name']} — {offer['price']} دج",
            callback_data=f"djz_buy:{idx}"
        )])
    rows.append([InlineKeyboardButton("🔙 رجوع للفئات", callback_data="djz_paid_categories")])
    edit_or_send(chat_id, message_id, "\n".join(lines), reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")


def djz_buy_confirm(chat_id, message_id, idx: int):
    o = _djz_offer_by_idx(idx)
    if not o:
        return bot.send_message(chat_id, "❌ عرض غير موجود")
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'djezzy':
        return
    msisdn = info['intl']
    caption = (
        "💠 تأكيد الاشتراك\n"
        "━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 العرض: {o['name']}\n"
        f"⏳ المدة: {o['dur']}\n"
        f"💰 السعر: {o['price']} دج\n\n"
        "هل تريد تأكيد الاشتراك؟"
    )
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton("✅ متابعة الاشتراك", callback_data=f"djz_confirm_buy:{idx}", style="success"),
        InlineKeyboardButton("❌ إلغاء", callback_data="djz_offers_menu", style="danger")
    )
    edit_or_send(chat_id, message_id, caption, reply_markup=kb)


def djz_paid_begin_verification(chat_id, message_id, idx: int):
    """يعرض خطوة إثبات ملكية الرقم قبل تنفيذ أي اشتراك مدفوع."""
    offer = _djz_offer_by_idx(idx)
    info = user_numbers.get(chat_id)
    if not offer or not info or info.get("operator") != "djezzy":
        return edit_or_send(chat_id, message_id, "⚠️ تعذر تحديد العرض أو رقم جيزي. أعد المحاولة.")
    if get_verified(chat_id, info["intl"]):
        return run_async(djz_do_buy, chat_id, idx)

    user_data[chat_id] = {"step": "paid_await_verify", "paid_offer_idx": idx}
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🔐 التحقق من ملكية الرقم", callback_data=f"djz_paid_verify:{idx}", style="success"))
    markup.row(InlineKeyboardButton("❌ إلغاء", callback_data="djz_offers_menu", style="danger"))
    edit_or_send(
        chat_id, message_id,
        f"🔐 تأكيد ملكية الرقم\n\n"
        f"📦 العرض: {offer['name']} — {offer['price']} دج\n"
        f"📱 الرقم: {mask_msisdn(info['intl'])}\n\n"
        "اضغط الزر أدناه لإرسال رمز SMS، ثم أدخل الرمز الذي يصلك. لن يتم الاشتراك قبل نجاح التحقق.",
        reply_markup=markup
    )


def djz_paid_send_otp(chat_id, message_id, idx: int):
    offer = _djz_offer_by_idx(idx)
    info = user_numbers.get(chat_id)
    st = user_data.get(chat_id) or {}
    if (not offer or not info or info.get("operator") != "djezzy"
            or st.get("step") != "paid_await_verify"
            or st.get("paid_offer_idx") != idx):
        return edit_or_send(chat_id, message_id, "⚠️ انتهت جلسة التحقق. افتح العرض من جديد.")
    phone = info["intl"]
    user_data[chat_id] = {"step": "paid_djezzy_sending_otp", "paid_offer_idx": idx, "phone": phone}
    otp_sent = request_otp_djezzy(phone)
    current = user_data.get(chat_id) or {}
    if current.get("step") != "paid_djezzy_sending_otp" or current.get("phone") != phone:
        return
    if otp_sent:
        user_data[chat_id] = {"step": "paid_djezzy_otp", "paid_offer_idx": idx, "phone": phone}
        edit_or_send(
            chat_id, message_id,
            f"✅ تم إرسال رمز التحقق عبر SMS.\n\n📦 العرض المختار: {html.escape(str(offer['name']))}\nأرسل الرمز المكوّن من 4 إلى 6 أرقام لإثبات ملكية الرقم وإكمال هذا العرض.",
            reply_markup=create_cancel_keyboard()
        )
    else:
        clear_flow(chat_id)
        edit_or_send(
            chat_id, message_id,
            f"❌ تعذر إرسال رمز التحقق للعرض {html.escape(str(offer['name']))}. حاول مرة أخرى لاحقاً.",
            parse_mode="HTML"
        )


def handle_paid_djezzy_otp(chat_id, text):
    code = normalize_djezzy_otp(text)
    if code.isdigit() and 4 <= len(code) <= 6:
        run_async(complete_paid_djezzy_verification, chat_id, code)
    else:
        bot.send_message(chat_id, "❌ الرمز غير صحيح التنسيق. أرسل 4 إلى 6 أرقام.", reply_markup=create_cancel_keyboard())


def complete_paid_djezzy_verification(chat_id, otp_code):
    st = user_data.get(chat_id) or {}
    if st.get("step") != "paid_djezzy_otp" or not st.get("phone"):
        return
    idx = st.get("paid_offer_idx")
    phone = st["phone"]
    user_data[chat_id] = {**st, "step": "paid_djezzy_verifying"}
    msg = bot.send_message(chat_id, "🔐 جارٍ التحقق من الرمز...")
    token_data = login_djezzy_full(phone, otp_code)
    current = user_data.get(chat_id) or {}
    if current.get("step") != "paid_djezzy_verifying" or current.get("phone") != phone:
        return
    if not token_data:
        user_data[chat_id] = {**st, "step": "paid_djezzy_otp"}
        selected_offer = _djz_offer_by_idx(idx) or {}
        selected_title = str(selected_offer.get("name") or "العرض المختار")
        return edit_or_send(
            chat_id, msg.message_id,
            f"❌ تعذر إكمال تسجيل الدخول برمز SMS. قد يكون الرمز منتهي الصلاحية أو توجد مشكلة في إعدادات اتصال/API جيزي.\n\n📦 العرض المختار: <b>{html.escape(selected_title)}</b>\nاطلب رمزاً جديداً ثم أعد المحاولة.",
            reply_markup=create_cancel_keyboard(), parse_mode="HTML"
        )
    set_verified(chat_id, phone, token_data)
    save_saved_number(chat_id, phone, 'djezzy')
    user_sessions[chat_id] = phone
    save_sessions()
    clear_flow(chat_id)
    edit_or_send(chat_id, msg.message_id, "✅ تم إثبات ملكية الرقم بنجاح. جارٍ تنفيذ الاشتراك...")
    run_async(djz_do_buy, chat_id, idx)


def djz_do_buy(chat_id, idx: int):
    o = _djz_offer_by_idx(idx)
    if not o:
        return bot.send_message(chat_id, "❌ عرض غير موجود")
    info = user_numbers.get(chat_id)
    if not info or info.get('operator') != 'djezzy':
        return
    msisdn = info['intl']
    bot.send_message(chat_id, f"⏳ جاري الاشتراك في {o['name']}...")
    sess = get_verified(chat_id, msisdn)
    token = sess.get('access_token') if sess else None
    if not token:
        return bot.send_message(chat_id, "❌ يرجى التحقق من ملكية الرقم أولاً عبر طلب الرمز.")
    
    # فحص الرصيد
    bal_res = djz_get_balance(msisdn, token)
    if bal_res.get("success"):
        bal_val = float(bal_res.get("main_balance", 0))
        if bal_val < float(o["price"]):
            return bot.send_message(
                chat_id,
                f"❌ رصيدك غير كافٍ\n"
                f"📦 العرض: {o['name']}\n"
                f"💰 السعر: {o['price']} دج\n"
                f"💳 رصيدك: {bal_val:g} دج\n\n"
                "قم بشحن رصيدك ثم أعد المحاولة.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🌐 العروض", callback_data="djz_offers_menu", style="primary")]])
            )

    result = (djz_activate_shake(msisdn, token, o["id"])
              if o["type"] == "shake"
              else djz_activate_normal(msisdn, token, o["id"]))
    if result.get("success"):
        bot.send_message(
            chat_id,
            f"🎉 تم الاشتراك بنجاح!\n"
            f"📦 العرض: {o['name']}\n"
            f"⏳ صالح لمدة: {o['dur']}\n"
            f"📱 الرقم: {mask_msisdn(msisdn)}\n\n{DEVELOPER_FOLLOW_TEXT}",
            reply_markup=add_developer_button(channel_keyboard())
        )
        save_registered_number({
            "sender": msisdn,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "success", "user_id": chat_id, "type": f"djz_paid_{o['id']}"
        })
        send_paid_djezzy_log(chat_id, msisdn, o)
        for admin_id in ADMIN_IDS:
            try:
                bot.send_message(admin_id, f"💳 <b>عملية شراء ناجحة</b>\nالمستخدم: <code>{chat_id}</code>\nالرقم: <code>{html.escape(mask_msisdn(msisdn))}</code>\nالعرض: {html.escape(o['name'])}\nالسعر: {o['price']} دج", parse_mode="HTML")
            except Exception as notify_error:
                logging.warning("تعذر إرسال إشعار الشراء للمشرف: %s", notify_error)
    else:
        err = result.get("error", "خطأ غير معروف")
        bot.send_message(
            chat_id,
            f"❌ فشل الاشتراك\n\n{err}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 إعادة المحاولة", callback_data=f"djz_buy:{idx}", style="primary")]])
        )


if __name__ == "__main__":
    try:
        if not BOT_TOKEN or BOT_TOKEN == "PUT_YOUR_NEW_BOT_TOKEN_HERE":
            raise SystemExit("ضع رمز بوت جديداً في متغير البيئة BOT_TOKEN قبل التشغيل.")
        # فحص إعدادات جيزي: لا نعرض أي قيمة سرية في السجل.
        if not CLIENT_ID:
            logging.error("إعداد جيزي ناقص: أضف DJEZZY_CLIENT_ID إلى ملف .env")
        if not CLIENT_SECRET:
            logging.error("إعداد جيزي ناقص: أضف DJEZZY_CLIENT_SECRET إلى ملف .env")
        # تحميل البيانات
        user_sessions = load_sessions()
        load_settings()
        load_ooredoo_data()
        load_verified()
        load_users()
        init_features_db()
        social_counts_init_db()
        threading.Thread(target=users_flush_loop, daemon=True).start()
        threading.Thread(target=auto_gift_loop, daemon=True).start()
        threading.Thread(target=reminder_loop, daemon=True).start()
        threading.Thread(target=djz_auto_activation_loop, daemon=True).start()
        threading.Thread(target=hosting_reminder_loop, daemon=True).start()

        # إنشاء الملفات إذا لم تكن موجودة
        for file in [REGISTERED_NUMBERS_FILE, CHANNELS_FILE, BROADCAST_FILE, SESSIONS_FILE]:
            if not os.path.exists(file):
                with open(file, 'w', encoding='utf-8') as f:
                    if file == BROADCAST_FILE:
                        json.dump({"is_broadcasting": False, "step": None}, f)
                    elif file == SESSIONS_FILE:
                        json.dump({}, f)
                    else:
                        json.dump([], f)

        print("=" * 50)
        print("✅ البوت الموحّد (جيزي + أوريدو) جاهز للعمل!")
        print("📱 يطلب رقم الهاتف أولاً ثم يعرض عروض الشريحة (07 جيزي / 05 أوريدو)")
        print("📢 الاشتراك الإجباري: قنوات channels.json")
        print("📊 الإحصائيات والإذاعة وإدارة القنوات والحد الأقصى للتفعيل مفعّلة")
        print("=" * 50)
        print("🔄 جاري تشغيل البوت...")
        for admin_id in ADMIN_IDS:
            try:
                bot.send_message(admin_id, "🟢 تم تشغيل البوت بنجاح.\nقاعدة الميزات الإضافية SQLite جاهزة.")
            except Exception as notify_error:
                logging.warning("تعذر إرسال إشعار بدء التشغيل للمشرف %s: %s", admin_id, notify_error)

        # تشغيل البوت مع معالجة الأخطاء
        while True:
            try:
                bot.infinity_polling(timeout=60, long_polling_timeout=60)
            except Exception as e:
                logging.error(f"خطأ في polling: {e}")
                print(f"❌ خطأ في polling: {e}")
                print("🔄 جاري إعادة المحاولة خلال 5 ثوان...")
                time.sleep(5)

    except KeyboardInterrupt:
        print("\n🛑 تم إيقاف البوت بواسطة المستخدم")
    except Exception as e:
        logging.error(f"خطأ فادح: {e}")
        print(f"❌ خطأ فادح: {e}")
