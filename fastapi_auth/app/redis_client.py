"""
================================================================================
آموزش و مدیریت کلاینت غیرهمزمان ردیس (Async Redis Client & Connection Pool)
================================================================================

مفاهیم پایه برای برنامه‌نویسان تازه کار با FastAPI و Redis:
--------------------------------------------------------------------------------
۱. ردیس (Redis) چیست و چرا استفاده می‌شود؟
   ردیس یک پایگاه داده درون‌حافظه‌ای (In-Memory Data Store) فوق‌العاده سریع است.
   از آنجا که داده‌ها روی RAM ذخیره می‌شوند، سرعت خواندن و نوشتن آن در حد چند میکروثانیه
   است (بسیار سریع‌تر از هارد دیسک و دیتابیس‌های رابطه‌ای مثل MySQL).
   در این پروژه، ردیس ۳ وظیفه اصلی دارد:
     الف) نگهداری کدهای احراز هویت موقت OAuth2 با قابلیت انقضای خودکار (TTL).
     ب) نگهداری توکن‌های دسترسی (Access Tokens) به صورت مشترک بین تمام ورکرهای Uvicorn.
     ج) مدیریت کدهای پیامکی OTP و اعمال محدودیت زمانی ارسال مجدد (Cooldown) تا کاربر
        نتواند در هر ثانیه درخواست پیامک داده و هزینه پیامک تولید کند.

۲. چرا async / await در ارتباط با ردیس ضروری است؟
   وقتی یک وب‌سرور سنتی با دیتابیس ارتباط برقرار می‌کند، کل پردازش متوقف (Block) می‌شود
   تا پاسخ شبکه بیاید. در پایتون ناهمگام (AsyncIO) و FastAPI، دستور `await` به مفسر پایتون
   می‌گوید: «تا زمانی که پاسخ ردیس از شبکه بیاید، پردازنده را معطل نکن و به درخواست
   سایر کاربران رسیدگی کن». این ویژگی باعث می‌شود سرور شما با منابع کم، پاسخگوی
   هزاران کاربر همزمان باشد.

۳. متغیر سراسری (Singleton Pattern) چیست؟
   ما نمی‌خواهیم با هر درخواست یک اتصال جدید به ردیس باز کنیم و ببندیم (چون باز کردن
   اتصال TCP زمان‌بر است). به جای آن، یک اتصال مشترک (Pool) می‌سازیم و آن را در متغیر
   `_redis_client` نگه می‌داریم و همه بخش‌های برنامه از همان استفاده می‌کنند.
================================================================================
"""

import logging
from typing import Optional
import redis.asyncio as aioredis  # کتابخانه رسمی اتصال ناهمگام به ردیس در پایتون
from app.config import get_settings

logger = logging.getLogger(__name__)

# این متغیر به عنوان نگهدارنده کلاینت مشترک ردیس عمل می‌کند (Singleton).
# در ابتدا None است و به محض اجرای برنامه در lifespan مقداردهی می‌شود.
_redis_client: Optional[aioredis.Redis] = None


async def init_redis() -> Optional[aioredis.Redis]:
    """
    راه‌اندازی و بررسی اتصال اولیه به سرور ردیس در زمان شروع برنامه (Lifespan Startup).
    
    چرا این متد جداگانه است؟
    چون می‌خواهیم در همان لحظه استارت سرور تست کنیم که آیا سرور ردیس بالا آمده یا نه.
    اگر متصل شد پیام موفقیت می‌دهد و اگر قطع بود بدون کرش کردن سیستم لاگ هشدار می‌زند.
    """
    global _redis_client
    if _redis_client is not None:
        return _redis_client

    settings = get_settings()
    try:
        # اگر در تنظیمات کلمه عبوری برای ردیس تعریف شده باشد استفاده می‌کنیم
        password = settings.REDIS_PASSWORD if settings.REDIS_PASSWORD else None
        
        # ساخت کلاینت ناهمگام ردیس:
        # - host: نام کانتینر در داکر کامپوز (مثلاً redis) یا localhost در محیط تست
        # - port: پورت استاندارد ردیس (6379)
        # - db: شماره دیتابیس در ردیس (دیتابیس ۱ برای احراز هویت و دیتابیس ۰ برای سشن مودل)
        # - decode_responses=True: باعث می‌شود پاسخ‌ها به صورت رشته متن (str) برگردند نه بایت خام (bytes)
        # - socket_timeout=3.0: اگر سرور تا ۳ ثانیه جواب نداد، معطل نشود
        client = aioredis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            password=password,
            db=settings.REDIS_DB,
            decode_responses=True,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
        )
        # ارسال دستور PING به ردیس جهت تست زنده‌بودن سرور (باید PONG برگرداند)
        await client.ping()
        _redis_client = client
        logger.info(f"اتصال به سرور ردیس با موفقیت برقرار شد (دیتابیس شماره: {settings.REDIS_DB}).")
        return _redis_client
    except Exception as e:
        logger.warning(
            f"عدم امکان اتصال به سرور ردیس در زمان راه‌اندازی: {e}. "
            "برنامه به اجرای خود ادامه می‌دهد و در زمان ارسال درخواست مجدداً تلاش خواهد کرد."
        )
        return None


def get_redis() -> aioredis.Redis:
    """
    دریافت کلاینت فعال ردیس جهت استفاده در سرویس‌ها و روترها.
    
    این تابع سنکرون (بدون async) است و بلافاصله شیء کلاینت ردیس را برمی‌گرداند.
    در صورتی که برنامه در زمان استارت نتوانسته باشد متصل شود، در اینجا کلاینت را
    نمونه‌سازی می‌کند (Lazy Initialization).
    
    نحوه استفاده در روترها:
        redis = get_redis()
        await redis.set("my_key", "my_value", ex=60) # ذخیره به مدت ۶۰ ثانیه
        value = await redis.get("my_key")             # خواندن مقدار
    """
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        password = settings.REDIS_PASSWORD if settings.REDIS_PASSWORD else None
        _redis_client = aioredis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            password=password,
            db=settings.REDIS_DB,
            decode_responses=True,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
        )
    return _redis_client


async def close_redis() -> None:
    """
    بستن امن و بدون نشت کانکشن ردیس هنگام توقف وب‌سرور (Lifespan Shutdown).
    این کار از باز ماندن سوکت‌های نیمه‌کاره در سیستم‌عامل جلوگیری می‌کند.
    """
    global _redis_client
    if _redis_client is not None:
        try:
            await _redis_client.close()
            logger.info("اتصال به سرور ردیس با موفقیت بسته شد.")
        except Exception as e:
            logger.warning(f"خطا در زمان بستن اتصال ردیس: {e}")
        finally:
            _redis_client = None
