"""
================================================================================
ماژول مدیریت کدهای ورود یکبار مصرف (OTP - One-Time Password Service) با ردیس
سامانه یادگیری الکترونیکی و احراز هویت هوشمند المصطفی
================================================================================

این ماژول وظایف زیر را به صورت مشترک میان تمام ورکرهای Uvicorn بر عهده دارد:
  ۱. تولید کدهای عددی امن با کتابخانه رمزنگاری secrets (پیش‌فرض ۵ رقم).
  ۲. مدیریت انقضای زمانی کدها با کلیدهای TTL ردیس (پیش‌فرض ۲ دقیقه).
  ۳. اعمال محدودیت زمانی ارسال مجدد (Cooldown / Rate Limiting) بر بستر ردیس.
  ۴. کنترل تعداد تلاش‌های ناموفق (حداکثر ۳ تلاش) جهت جلوگیری از حملات Brute Force.
  ۵. پاکسازی خودکار و ابطال آنی کد پس از مصرف موفق.
"""

import json
import logging
import secrets
from typing import Dict, Any, Optional, Tuple
from app.config import get_settings
from app.redis_client import get_redis

logger = logging.getLogger(__name__)


def generate_otp_code(length: int = 5) -> str:
    """
    تولید یک کد تصادفی عددی و امن با طول مشخص (پیش‌فرض ۵ رقمی بین ۱۰۰۰۰ تا ۹۹۹۹۹).
    از secrets.randbelow استفاده می‌شود که از نظر کریپتوگرافی کاملاً امن و غیرقابل پیش‌بینی است.
    """
    return f"{secrets.randbelow(90000) + 10000}"


async def create_and_store_otp(
    username: str,
    user_id: int,
    phone: str,
) -> Tuple[bool, str, Optional[str], int]:
    """
    ایجاد و ذخیره‌سازی کد تایید یکبار مصرف برای یک کاربر در ردیس.
    
    این متد زمان ارسال قبلی را با استفاده از کلید Cooldown در ردیس چک می‌کند
    و در صورتی که هنوز مهلت ارسال مجدد فرا نرسیده باشد، درخواست را رد می‌کند.

    پارامترها:
      username: نام کاربری (شماره دانشجویی / کد ملی / نام کاربری کارمند).
      user_id: شناسه کاربر در مودل.
      phone: شماره همراه ثبت‌شده کاربر.

    خروجی:
      تاپل شامل (موفقیت: bool, پیام: str, کد_تولیدشده: Optional[str], زمان_باقیمانده_استراحت: int).
    """
    settings = get_settings()
    redis = get_redis()
    key = username.strip().lower()
    cooldown_key = f"otp:cooldown:{key}"
    data_key = f"otp:data:{key}"

    # ۱. بررسی محدودیت ارسال مکرر (Cooldown)
    cooldown_exists = await redis.get(cooldown_key)
    if cooldown_exists:
        remaining = await redis.ttl(cooldown_key)
        if remaining > 0:
            return False, f"لطفاً {remaining} ثانیه دیگر مجدداً تلاش نمایید.", None, remaining

    # ۲. تولید کد جدید ۵ رقمی و ذخیره در ردیس با انقضای خودکار
    code = generate_otp_code(5)
    ttl = settings.OTP_TTL_SECONDS
    cooldown = settings.OTP_COOLDOWN_SECONDS

    otp_data = {
        "code": code,
        "username": username,
        "user_id": user_id,
        "phone": phone,
        "attempts": 0,
    }

    # ذخیره داده‌های کد و کلید محدودیت با انقضای خودکار در ردیس
    await redis.setex(data_key, ttl, json.dumps(otp_data))
    await redis.setex(cooldown_key, cooldown, "1")

    logger.info(f"کد تایید ورود برای کاربر '{username}' (تلفن: {phone}) در ردیس با اعتبار {ttl} ثانیه ثبت گردید.")
    return True, "کد تایید با موفقیت ایجاد شد.", code, cooldown


async def verify_otp_code(
    username: str,
    submitted_code: str,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    اعتبارسنجی کد وارد شده توسط کاربر در برابر کد ثبت‌شده در ردیس.
    
    بررسی‌های امنیتی:
      ۱. وجود رکورد کد فعال برای نام کاربری در ردیس.
      ۲. شمارش تعداد تلاش‌ها (حداکثر ۳ بار مجاز است؛ تلاش چهارم باعث باطل‌شدن فوری کد می‌شود).
      ۳. تطابق دقیق کد ارسالی با مقدار ذخیره‌شده.
      ۴. حذف آنی کد از ردیس پس از ورود موفق (یکبار مصرف واقعی).

    پارامترها:
      username: نام کاربری درخواست‌دهنده.
      submitted_code: کد وارد شده در فرم ورود.

    خروجی:
      تاپل شامل (معتبر_است: bool, پیام: str, اطلاعات_کاربر: Optional[Dict]).
    """
    redis = get_redis()
    key = username.strip().lower()
    data_key = f"otp:data:{key}"

    raw_data = await redis.get(data_key)
    if not raw_data:
        return False, "کد تاییدی برای این حساب یافت نشد یا منقضی شده است. لطفاً مجدداً درخواست کد دهید.", None

    try:
        entry = json.loads(raw_data)
    except Exception:
        await redis.delete(data_key)
        return False, "خطا در پردازش اطلاعات کد تایید. لطفاً مجدداً درخواست ارسال کد نمایید.", None

    # بررسی سقف تلاش‌های ناموفق
    if entry.get("attempts", 0) >= 3:
        await redis.delete(data_key)
        return False, "به دلیل تکرار ورود کد اشتباه، این کد باطل شد. لطفاً مجدداً درخواست ارسال کد نمایید.", None

    stored_code = str(entry.get("code", "")).strip()
    cleaned_submitted = str(submitted_code).strip()

    # تطبیق کد وارد شده
    if cleaned_submitted != stored_code:
        entry["attempts"] = entry.get("attempts", 0) + 1
        ttl_remaining = await redis.ttl(data_key)

        if entry["attempts"] >= 3 or ttl_remaining <= 0:
            await redis.delete(data_key)
            return False, "کد تایید اشتباه است. مهلت ورود کد به پایان رسید. لطفاً مجدداً درخواست ارسال کد نمایید.", None

        # به‌روزرسانی تعداد تلاش‌ها با حفظ زمان باقیمانده انقضا
        await redis.setex(data_key, max(1, ttl_remaining), json.dumps(entry))
        remaining_attempts = 3 - entry["attempts"]
        return False, f"کد تایید اشتباه است. ({remaining_attempts} تلاش دیگر باقی مانده است)", None

    # اعتبارسنجی موفق: حذف آنی کد از ردیس تا غیرقابل استفاده مجدد باشد
    await redis.delete(data_key)
    logger.info(f"کد تایید کاربر '{username}' با موفقیت در ردیس اعتبارسنجی و ابطال شد.")
    return True, "کد تایید با موفقیت تایید شد.", entry
