"""
================================================================================
سرویس احراز هویت پایگاه داده اوراکل (Oracle Database Authentication Service)
سامانه یادگیری الکترونیکی و احراز هویت هوشمند المصطفی
================================================================================

توضیحات معماری:
این سرویس به عنوان لایه ۱ و ۲ در خط لوله احراز هویت آبشاری (3-Tier Waterfall) عمل می‌کند:
  - لایه ۱: اعتبارسنجی دانشجویان در جدول SHARIFI.STU_INFO_REMOTE
  - لایه ۲: اعتبارسنجی اساتید در جدول SHARIFI.TEACHER_INFO_REMOTE

نکات کلیدی فنی:
۱. اتصال بدون وابستگی (Thin Mode):
   از درایور رسمی `oracledb` در حالت Thin استفاده شده است که ۱۰۰٪ پایتونی بوده و نیازی
   به نصب باینری‌های سنگین Oracle Instant Client روی سرور ندارد.

۲. الگوریتم رمزنگاری و رفتار توابع:
   - تابع SHARIFI.GENERAL_MYCRYPT(text): رمز عبور را با الگوریتم متقارن هگز ۳۲ کاراکتری
     رمزگذاری می‌کند. این تابع از مقدار اولیه تصادفی (Random IV/Salt) استفاده می‌نماید؛
     بنابراین اجرای آن روی یک رمز یکسان در دفعات مختلف، خروجی‌های متفاوتی تولید می‌کند.
   - تابع SHARIFI.GENERAL_MYDECRYPT(ramz): مقدار ستون RAMZ را رمزگشایی کرده و رمز اولیه را
     بازمی‌گرداند.
   - به دلیل تصادفی بودن IV در رمزنگاری، تطبیق رمز با دستور `RAMZ = GENERAL_MYCRYPT(:p)`
     امکان‌پذیر نیست؛ لذا با استفاده از ایندکس کد/نام کاربری، مقدار رمزگشایی‌شده از
     پایگاه داده استخراج و با رمز واردشده توسط کاربر مقایسه می‌گردد.

۳. تاب‌آوری در برابر قطعی (High Availability & Fail-Safe):
   تمامی متدها دارای بلوک‌های مدیریت خطای جامع هستند. در صورت عدم دسترسی موقت به
   پایگاه داده اوراکل، سرویس متوقف نشده و فرآیند احراز هویت فوراً به لایه ۳
   (کارمندان و مدیران مودل) هدایت می‌گردد.
"""

import asyncio
import logging
from typing import Optional, Dict, Any
import oracledb
from app.config import get_settings

logger = logging.getLogger(__name__)


def get_oracle_connection():
    """
    ایجاد کانکشن فعال به پایگاه داده اوراکل با استفاده از تنظیمات بارگذاری‌شده.
    جهت بیشترین پایداری، در صورت در دسترس نبودن پورت پیش‌فرض، پورت‌های متداول ۱۵۲۱ و ۱۱۵۲۱
    به صورت خودکار امتحان می‌شوند تا تغییر پورت تونل SSH مانع اتصال نشود.
    """
    settings = get_settings()
    if not settings.ORACLE_ENABLED:
        logger.info("اتصال به اوراکل بر اساس تنظیمات (ORACLE_ENABLED=False) غیرفعال است.")
        return None

    ports_to_try = [settings.ORACLE_PORT]
    for alt in [1521, 11521]:
        if alt not in ports_to_try:
            ports_to_try.append(alt)

    for port in ports_to_try:
        try:
            dsn = oracledb.makedsn(
                host=settings.ORACLE_HOST,
                port=port,
                service_name=settings.ORACLE_SERVICE_NAME,
            )
            return oracledb.connect(
                user=settings.ORACLE_USER,
                password=settings.ORACLE_PASSWORD,
                dsn=dsn,
                tcp_connect_timeout=2.0,
            )
        except Exception as e:
            logger.debug(f"تلاش اتصال به اوراکل روی پورت {port} با خطا مواجه شد: {e}")
            continue

    logger.warning("برقراری ارتباط با پایگاه داده اوراکل روی هیچ‌یک از پورت‌های ۱۵۲۱ و ۱۱۵۲۱ میسر نشد.")
    return None


def encrypt_text(value: str) -> Optional[str]:
    """
    رمزنگاری متن ورودی با استفاده از تابع اختصاصی اسکیما (GENERAL_MYCRYPT).
    
    نکته: خروجی این تابع ۳۲ کاراکتر هگز است و به دلیل استفاده از IV رندوم،
    در هر اجرا مقدار متفاوتی بازمی‌گرداند.
    """
    settings = get_settings()
    schema = settings.ORACLE_SCHEMA
    try:
        with get_oracle_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {schema}.GENERAL_MYCRYPT(:val) FROM DUAL", val=value)
                row = cur.fetchone()
                return row[0] if row else None
    except Exception as e:
        logger.error(f"خطا در رمزنگاری متن توسط اوراکل (encrypt_text): {e}")
        return None


def decrypt_text(value: str) -> Optional[str]:
    """
    رمزگشایی مقدار ستون RAMZ با استفاده از تابع اختصاصی اسکیما (GENERAL_MYDECRYPT).
    این تابع متن رمزشده ۳۲ کاراکتری را به متن اصلی تبدیل می‌کند.
    """
    settings = get_settings()
    schema = settings.ORACLE_SCHEMA
    try:
        with get_oracle_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {schema}.GENERAL_MYDECRYPT(:val) FROM DUAL", val=value)
                row = cur.fetchone()
                return row[0] if row else None
    except Exception as e:
        logger.error(f"خطا در رمزگشایی متن توسط اوراکل (decrypt_text): {e}")
        return None


def _sync_authenticate_oracle_user(
    identifier: str,
    plain_password: str,
    user_type: str = "student",
) -> Optional[Dict[str, Any]]:
    """
    پیاده‌سازی سنکرون احراز هویت اوراکل بر اساس نوع کاربری انتخابی:
      - student (دانشجو): استعلام منحصراً از جدول دانشجویان (SHARIFI.STU_INFO_REMOTE)
      - teacher (استاد): استعلام منحصراً از جدول اساتید (SHARIFI.TEACHER_INFO_REMOTE)
    این تابع در یک Thread جداگانه توسط asyncio.to_thread اجرا می‌شود تا رویدادهای AsyncIO قفل نشوند.
    """
    settings = get_settings()
    if not settings.ORACLE_ENABLED:
        return None

    identifier = identifier.strip()
    if not identifier or not plain_password:
        return None

    schema = settings.ORACLE_SCHEMA
    clean_type = (user_type or "student").strip().lower()

    try:
        conn = get_oracle_connection()
        if not conn:
            return None

        with conn:
            with conn.cursor() as cur:
                # -------------------------------------------------------------
                # در صورت انتخاب دانشجو: فقط جدول دانشجویان (STU_INFO_REMOTE)
                # -------------------------------------------------------------
                if clean_type in ("student", "stu", "دانشجو"):
                    query_stu = f"""
                        SELECT CODE, USERNAME, ACTIVE_IS, {schema}.GENERAL_MYDECRYPT(RAMZ) as DECRYPTED_RAMZ
                        FROM {schema}.STU_INFO_REMOTE
                        WHERE (LOWER(USERNAME) = LOWER(:u) OR CODE = :u)
                          AND RAMZ IS NOT NULL
                          AND ROWNUM = 1
                    """
                    cur.execute(query_stu, u=identifier)
                    row = cur.fetchone()
                    if row:
                        code, username, active_is, decrypted_ramz = row
                        # مقایسه ایمن رمز عبور پس از رمزگشایی ستون RAMZ
                        if decrypted_ramz and str(decrypted_ramz).strip() == plain_password.strip():
                            logger.info(f"احراز هویت اوراکل موفق: دانشجو '{identifier}' با شماره دانشجویی '{code}' تایید شد.")
                            return {
                                "user_type": "student",
                                "username": str(username or code),
                                "code": str(code),
                                "idnumber": str(code),
                                "firstname": "دانشجو",
                                "lastname": str(username or code),
                                "email": f"{username or code}@edu.local",
                                "active": active_is,
                            }
                    return None

                # -------------------------------------------------------------
                # در صورت انتخاب استاد: فقط جدول اساتید (TEACHER_INFO_REMOTE)
                # -------------------------------------------------------------
                elif clean_type in ("teacher", "teach", "استاد"):
                    query_teach = f"""
                        SELECT TEACHCODE, USERNAME, ACTIVE_IS, {schema}.GENERAL_MYDECRYPT(RAMZ) as DECRYPTED_RAMZ
                        FROM {schema}.TEACHER_INFO_REMOTE
                        WHERE (LOWER(USERNAME) = LOWER(:u) OR TEACHCODE = :u)
                          AND RAMZ IS NOT NULL
                          AND ROWNUM = 1
                    """
                    cur.execute(query_teach, u=identifier)
                    row = cur.fetchone()
                    if row:
                        teachcode, username, active_is, decrypted_ramz = row
                        # مقایسه ایمن رمز عبور استاد پس از رمزگشایی
                        if decrypted_ramz and str(decrypted_ramz).strip() == plain_password.strip():
                            logger.info(f"احراز هویت اوراکل موفق: استاد '{identifier}' با کد استادی '{teachcode}' تایید شد.")
                            return {
                                "user_type": "teacher",
                                "username": str(username or teachcode),
                                "code": str(teachcode),
                                "idnumber": str(teachcode),
                                "firstname": "استاد",
                                "lastname": str(username or teachcode),
                                "email": f"{username or teachcode}@edu.local",
                                "active": active_is,
                            }
                    return None

        logger.debug(f"کاربر '{identifier}' با نقش '{clean_type}' در اوراکل یافت نشد یا کلمه عبور نادرست بود.")
        return None

    except Exception as e:
        logger.warning(f"عدم برقراری ارتباط با پایگاه داده اوراکل ({clean_type}): {e}")
        return None


async def authenticate_oracle_user(
    identifier: str,
    plain_password: str,
    user_type: str = "student",
) -> Optional[Dict[str, Any]]:
    """
    احراز هویت دانشجویان یا اساتید در پایگاه داده دانشگاهی اوراکل بر اساس نوع انتخاب‌شده
    به صورت کاملاً غیرمسدودکننده (Non-blocking).
    """
    return await asyncio.to_thread(_sync_authenticate_oracle_user, identifier, plain_password, user_type)

