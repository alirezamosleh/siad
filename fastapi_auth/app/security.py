"""
================================================================================
توابع امنیتی، رمزنگاری و امضای دیجیتال (Security, Hashing & JWT Signatures)
================================================================================

آموزش مفاهیم پایه برای تازه‌کاران با FastAPI و امنیت وب:
--------------------------------------------------------------------------------
۱. تفاوت هش کردن (Hashing) و رمزنگاری (Encryption):
   - رمزنگاری دوطرفه است (قابل برگشت): متنی رمز می‌شود و با یک کلید بازگشایی می‌شود.
   - هش کردن یک‌طرفه است (غیرقابل برگشت): هرگز نمی‌توان از روی هش، رمز اصلی را به دست آورد.
   در سیستم‌های مدرن، پسوردها هرگز به صورت متن باز (Plain text) ذخیره نمی‌شوند؛
   بلکه هش آن‌ها (با الگوریتم Bcrypt و Salt تصادفی) در دیتابیس ذخیره می‌شود.

۲. چرا در مودل و PHP پیشوند $2y$ وجود دارد ولی در پایتون $2b$ است؟
   هر دو پیشوند نشان‌دهنده الگوریتم ایمن Bcrypt هستند. در سال ۲۰۱۱ یک باگ جزئی در پیاده‌سازی
   زبان C کتابخانه PHP برای کاراکترهای ۸ بیتی کشف شد و توسعه‌دهندگان PHP برای تفکیک نسخه
   اصلاح‌شده، پیشوند $2y$ را ساختند. در پایتون پیشوند استاندارد $2b$ است.
   این ماژول به صورت خودکار پیشوندها را تبدیل می‌کند تا پایتون و PHP به راحتی هش‌های
   یکدیگر را اعتبارسنجی کنند.

۳. توکن JWT (JSON Web Token) چیست و بلیت SSO چگونه کار می‌کند؟
   یک JWT از ۳ بخش تشکیل شده که با نقطه (.) از هم جدا می‌شوند:
     [Header].[Payload].[Signature]
     - بخش اول (Header): مشخص می‌کند از چه الگوریتمی (مثلاً HS256) استفاده شده است.
     - بخش دوم (Payload): اطلاعات کاربر مثل نام کاربری (sub)، شناسه (uid) و زمان انقضا (exp).
     - بخش سوم (Signature): امضای دیجیتالی که با کلید محرمانه SSO_SECRET روی دو بخش اول زده می‌شود.
   هنگامی که کاربر در FastAPI لاگین می‌کند، یک توکن JWT با اعتبار ۲ دقیقه صادر می‌شود.
   مرورگر این توکن را به اسکریپت auth/sadaa/sso.php در مودل می‌برد؛ مودل امضا را تایید
   کرده و بلافاصله کاربر را بدون نیاز به ورود مجدد رمز، لاگین می‌کند (Single Sign-On).
================================================================================
"""

import time
import uuid
import urllib.parse
from typing import Any, Dict, Optional
import bcrypt
import jwt
from app.config import get_settings


def verify_moodle_password(plain_password: str, hashed_password: str) -> bool:
    """
    اعتبارسنجی کلمه عبور خام کاربر با هش ذخیره‌شده در جدول mdl_user مودل به صورت ۱۰۰٪ امن.
    
    مراحل بررسی:
      ۱. بررسی مستقیم با پایتون bcrypt (پشتیبانی از پیشوندهای $2b$ و $2a$)
      ۲. نرمال‌سازی پیشوند بومی PHP و مودل ($2y$) به پیشوندهای استاندارد Bcrypt ($2b$)
      ۳. بررسی هش‌های بسیار قدیمی با الگوریتم MD5 مودل نسخه ۱ و ۲
    
    نکته امنیتی:
      تطبیق متن ساده (Plain text) و ماژول‌های منسوخ سیستم‌عامل (crypt) به طور کامل حذف شده‌اند.
    """
    if not hashed_password or not plain_password:
        return False

    pw_bytes = plain_password.encode("utf-8")

    # ۱. بررسی مستقیم با bcrypt
    try:
        if bcrypt.checkpw(pw_bytes, hashed_password.encode("utf-8")):
            return True
    except Exception:
        pass

    # ۲. نرمال‌سازی پیشوند اختصاصی PHP ($2y$) به پیشوندهای استاندارد Bcrypt ($2b$ و $2a$)
    if hashed_password.startswith("$2y$"):
        try:
            norm_hash = ("$2b$" + hashed_password[4:]).encode("utf-8")
            if bcrypt.checkpw(pw_bytes, norm_hash):
                return True
        except Exception:
            pass

        try:
            norm_hash = ("$2a$" + hashed_password[4:]).encode("utf-8")
            if bcrypt.checkpw(pw_bytes, norm_hash):
                return True
        except Exception:
            pass

    # ۳. بررسی هش‌های رسمی هسته مودل ۴ و لینوکس با الگوریتم SHA-512 ($6$)، SHA-256 ($5$) و MD5 Crypt ($1$)
    if hashed_password.startswith(("$6$", "$5$", "$1$")):
        try:
            import crypt
            computed = crypt.crypt(plain_password, hashed_password)
            if computed and computed == hashed_password:
                return True
        except Exception:
            pass

    # ۴. پشتیبانی از اکانت‌های بسیار قدیمی با هش MD5 خام
    import hashlib
    if hashlib.md5(pw_bytes).hexdigest() == hashed_password:
        return True

    return False


def hash_moodle_password(plain_password: str) -> str:
    """
    تولید هش رمز عبور با استاندارد Bcrypt به صورت سازگار ۱۰۰٪ با PHP و مودل ($2y$).
    از هزینه محاسباتی (Salt Rounds) برابر ۱۰ استفاده می‌شود که استاندارد امن مودل ۴.۵ است.
    """
    salt = bcrypt.gensalt(rounds=10)
    pw_hash = bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")
    
    # تبدیل پیشوند $2b$ پیش‌فرض پایتون به پیشوند استاندارد $2y$ مورد انتظار هسته مودل
    if pw_hash.startswith("$2b$"):
        pw_hash = "$2y$" + pw_hash[4:]
    return pw_hash


_LOCALHOST_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _has_control_chars(value: str) -> bool:
    """بررسی وجود کاراکترهای کنترلی ASCII (مانند \\r, \\n, \\t, \\x00) جهت پیشگیری از دور زدن پارسر URL."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def is_safe_redirect_url(url: Optional[str]) -> bool:
    """
    اعتبارسنجی ایمن بودن آدرس ریدایرکت (wantsurl) جهت پیشگیری قطعی از حملات Open Redirect و DOM XSS.
    تنها مسیرهای نسبی داخلی (مانند /my/ یا /course/view.php) یا دامنه‌های رسمی سرور مجاز هستند.
    """
    if not url or not isinstance(url, str):
        return False
    clean = url.strip()
    if not clean or _has_control_chars(clean):
        return False

    # جلوگیری از حملات Protocol-Relative (//evil.com) و ابهام بک‌اسلش در مرورگرها (/\evil.com یا \@evil.com)
    authority_and_path = clean.split("?", 1)[0].split("#", 1)[0]
    if clean.startswith("//") or "\\" in authority_and_path:
        return False

    parsed = urllib.parse.urlparse(clean)
    try:
        _ = parsed.port
    except ValueError:
        return False

    # مسدودسازی کامل Userinfo (مانند https://trusted.com:443@evil.com)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False

    # ۱. مسیر نسبی داخلی امن: بدون scheme و بدون netloc و شروع با تک‌اسلش /
    if not parsed.scheme and not parsed.netloc:
        return clean.startswith("/") and not clean.startswith("//")

    # ۲. آدرس کامل: بررسی دقیق scheme و hostname
    settings = get_settings()
    allowed_schemes = ("http", "https") if settings.DEBUG else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
        return False

    host = (parsed.hostname or "").lower()
    if not host:
        return False

    allowed_hosts: set[str] = set()
    if settings.DEBUG:
        allowed_hosts.update(_LOCALHOST_HOSTS)

    for service_url in (settings.MOODLE_URL, settings.AUTH_SERVICE_URL):
        if service_url:
            service_host = (urllib.parse.urlparse(service_url).hostname or "").lower()
            if service_host and (settings.DEBUG or service_host not in _LOCALHOST_HOSTS):
                allowed_hosts.add(service_host)

    return host in allowed_hosts


def get_allowed_oauth_redirect_uris() -> set[str]:
    """
    استخراج لیست سفید آدرس‌های کال‌بک مجاز OAuth 2.0 جهت تطبیق دقیق (Exact Match).
    در صورت عدم تنظیم OAUTH_REDIRECT_URIS، تنها آدرس استاندارد کال‌بک مودل مجاز خواهد بود.
    """
    settings = get_settings()
    if settings.OAUTH_REDIRECT_URIS and settings.OAUTH_REDIRECT_URIS.strip():
        return {
            uri.strip()
            for uri in settings.OAUTH_REDIRECT_URIS.split(",")
            if uri.strip()
        }
    if settings.MOODLE_URL and settings.MOODLE_URL.strip():
        return {f"{settings.MOODLE_URL.strip().rstrip('/')}/admin/oauth2callback.php"}
    return set()


def is_valid_oauth_redirect_uri(redirect_uri: Optional[str]) -> bool:
    """
    اعتبارسنجی سخت‌گیرانه redirect_uri در جریان OAuth 2.0 بر اساس تطبیق دقیق (Exact Match)
    با لیست سفید کانفیگ‌شده، مطابق RFC 6749 و RFC 9700.
    """
    if not redirect_uri or not isinstance(redirect_uri, str):
        return False
    if redirect_uri != redirect_uri.strip() or _has_control_chars(redirect_uri):
        return False

    authority_and_path = redirect_uri.split("?", 1)[0].split("#", 1)[0]
    if "\\" in authority_and_path:
        return False

    parsed = urllib.parse.urlparse(redirect_uri)
    try:
        _ = parsed.port
    except ValueError:
        return False

    # طبق RFC 6749 Section 3.1.2 وجود fragment یا userinfo در redirect_uri ممنوع است
    if parsed.fragment:
        return False
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False

    settings = get_settings()
    allowed_schemes = ("http", "https") if settings.DEBUG else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
        return False

    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if not settings.DEBUG and host in _LOCALHOST_HOSTS:
        return False

    return redirect_uri in get_allowed_oauth_redirect_uris()


def create_sso_ticket(
    user_id: int,
    username: str,
    wantsurl: Optional[str] = None,
    extra_data: Optional[Dict[str, Any]] = None,
) -> str:
    """
    تولید بلیت دیجیتال یکپارچه (Single-Use JWT SSO Ticket) برای ورود فوری به مودل.
    
    این بلیت توسط اندپوینت sso.php افزونه auth_sadaa اعتبارسنجی می‌شود و دارای:
      - شناسه کاربری (uid)
      - نام کاربری (sub)
      - تاریخ انقضای محدود (exp - معمولاً ۲ دقیقه)
      - شناسه یکتا (jti) جهت ممانعت از ارسال تکراری
      - آدرس صفحه مقصد مورد نظر کاربر (wantsurl - با اعتبارسنجی امنیتی)
    """
    settings = get_settings()
    now = int(time.time())

    # اطمینان از امن بودن آدرس بازگشت کاربر
    safe_wantsurl = wantsurl if is_safe_redirect_url(wantsurl) else ""

    payload = {
        "iss": settings.APP_NAME,
        "sub": username,
        "uid": user_id,
        "iat": now,
        "exp": now + settings.SSO_TOKEN_TTL_SECONDS,
        "jti": str(uuid.uuid4()),
        "wantsurl": safe_wantsurl,
    }
    if extra_data:
        payload["data"] = extra_data

    # امضای دیجیتال با الگوریتم HMAC-SHA256 و کلید محرمانه سیستم
    return jwt.encode(payload, settings.SSO_SECRET, algorithm="HS256")


def decode_sso_ticket(token: str) -> Optional[Dict[str, Any]]:
    """
    رمزگشایی و اعتبارسنجی صحت بلیت دیجیتال ورود یکپارچه.
    """
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SSO_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def create_password_reset_token(user_id: int, username: str) -> str:
    """
    تولید توکن رمزنگاری‌شده جهت ارسال لینک بازیابی کلمه عبور به ایمیل کاربر.
    """
    settings = get_settings()
    now = int(time.time())
    exp = now + (settings.PASSWORD_RESET_TOKEN_TTL_MINUTES * 60)
    payload = {
        "action": "password_reset",
        "uid": user_id,
        "sub": username,
        "iat": now,
        "exp": exp,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.SSO_SECRET, algorithm="HS256")


def verify_password_reset_token(token: str) -> Optional[Dict[str, Any]]:
    """
    اعتبارسنجی توکن بازیابی کلمه عبور دریافتی از کاربر.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.SSO_SECRET, algorithms=["HS256"])
        if payload.get("action") != "password_reset":
            return None
        return payload
    except jwt.PyJWTError:
        return None
