"""
================================================================================
نقطه ورود، چرخه حیات و پیکربندی اصلی برنامه FastAPI (Application Entrypoint)
================================================================================

آموزش مفاهیم پایه برای تازه‌کاران با FastAPI:
--------------------------------------------------------------------------------
۱. وب‌سرور فست‌اِی‌پی‌آی (FastAPI) و ASGI چیست؟
   فریم‌ورک‌های سنتی پایتون مثل Flask و Django از رابط WSGI (سنکرون) استفاده می‌کردند.
   اما FastAPI یک فریم‌ورک مدرن و فوق‌العاده سریع بر پایه ASGI (Asynchronous Server Gateway Interface)
   است. سرور Uvicorn درخواست‌های HTTP را دریافت کرده و به صورت غیرمسدودکننده (Non-blocking)
   به توابع `async def` در FastAPI تحویل می‌دهد.

۲. چرخه حیات برنامه (Lifespan Context Manager) چیست؟
   در نسخه‌های قدیمی فست‌اِی‌پی‌آی، از `@app.on_event("startup")` و `@app.on_event("shutdown")`
   استفاده می‌شد که اکنون منسوخ (Deprecated) شده‌اند.
   روش استاندارد و مدرن در FastAPI، استفاده از تابع `@asynccontextmanager` به نام `lifespan` است:
     - کدهای قبل از دستور `yield`: در همان میلی‌ثانیه‌های اولِ روشن شدن سرور اجرا می‌شوند
       (مثل تست اتصال به دیتابیس MySQL و سرور Redis).
     - دستور `yield`: نشان‌دهنده زمان آماده به کار بودن سرور است (در این بازه، سرور در حال پاسخ
       به درخواست‌های کاربران است).
     - کدهای بعد از دستور `yield`: زمانی اجرا می‌شوند که شما سرور را خاموش می‌کنید (Graceful Shutdown)
       تا اتصالات باز بسته شوند و هیچ تراکنشی نصفه‌کاره نماند.

۳. روترها (APIRouter) چرا استفاده می‌شوند؟
   به جای اینکه صدها تابع و اندپوینت را در یک فایل شلوغ `main.py` بنویسیم، هر بخش را در یک فایل
   مستقل در پوشه `routers/` قرار می‌دهیم و با دستور `app.include_router(...)` آن‌ها را به برنامه
   اصلی پیوند می‌زنیم (مشابه ماژولار بودن در معماری MVC).
================================================================================
"""

import ipaddress
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db, close_db
from app.redis_client import init_redis, close_redis, get_redis
from app.routers import auth, usw, views, oauth

# پیکربندی فرمت استاندارد ثبت گزارش‌ها و لاگ‌های سیستم در کنسول
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    مدیریت چرخه حیات سرویس (FastAPI Lifespan Context Manager).
    این تابع مسئول راه‌اندازی تمیز در زمان استارت و بستن منابع در زمان توقف سرور است.
    """
    settings = get_settings()
    logger.info(f"در حال راه‌اندازی سرویس احراز هویت: {settings.APP_NAME}...")

    # ۱. ایجاد استخر اتصالات غیرهمزمان به پایگاه داده MariaDB مودل
    try:
        await init_db()
    except Exception as e:
        logger.warning(
            f"اتصال به دیتابیس در زمان راه‌اندازی اولیه میسر نشد: {e}. "
            "لطفاً متغیرهای اتصال به MariaDB در فایل .env را بررسی فرمایید."
        )

    # ۲. برقراری اتصال به سرور ردیس (جهت نگهداری کدهای یکبارمصرف و توکن‌ها)
    try:
        await init_redis()
    except Exception as e:
        logger.warning(f"اتصال به سرور ردیس در زمان شروع میسر نشد: {e}")

    # این نقطه توقف است؛ برنامه تا زمان دریافت سیگنال خاموشی در این خط به خدمت‌رسانی ادامه می‌دهد:
    yield

    # ۳. خاموش‌سازی تمیز (Graceful Shutdown) و آزاد کردن حافظه و سوکت‌ها:
    logger.info("در حال متوقف‌سازی سرویس احراز هویت و بستن اتصالات...")
    await close_db()
    await close_redis()


settings = get_settings()

# ساخت شیء اصلی برنامه FastAPI
app = FastAPI(
    title=settings.APP_NAME,
    description="سرویس ناهمگام و پرسرعت احراز هویت یکپارچه مودل، اوراکل و پنجره خدمات دولت من",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",    # آدرس مستندات خودکار و تعاملی Swagger UI
    redoc_url="/redoc",  # آدرس مستندات ساخت‌یافته ReDoc
)

# ==============================================================================
# میان‌افزار سراسری محدودیت نرخ درخواست (Rate Limiting Middleware) بر بستر Redis:
# سقف ۱۵ درخواست در دقیقه به ازای هر IP روی تمام مسیرهای حساس ورود و احراز هویت
# ==============================================================================
AUTH_POST_PATHS = {
    "/api/login",
    "/api/otp/send",
    "/api/otp/verify",
    "/api/forgot-password",
    "/api/reset-password",
    "/oauth/authorize",
}
AUTH_RATE_LIMIT = 15
AUTH_RATE_WINDOW_SECONDS = 60

_RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


def _get_client_ip(request: Request) -> str:
    """استخراج امن IP واقعی کلاینت (اعتماد به X-Real-IP فقط از سمت پروکسی داخلی/داکر)."""
    peer_ip = request.client.host if request.client else "unknown"
    try:
        addr = ipaddress.ip_address(peer_ip)
        is_trusted_proxy = addr.is_private or addr.is_loopback
    except ValueError:
        is_trusted_proxy = False

    if is_trusted_proxy:
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip.strip()
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
    return peer_ip


@app.middleware("http")
async def auth_rate_limit_middleware(request: Request, call_next):
    normalized_path = request.url.path.rstrip("/") or "/"
    if request.method == "POST" and normalized_path in AUTH_POST_PATHS:
        ip = _get_client_ip(request)
        redis_key = f"rl:ip:{ip}:{normalized_path}"
        try:
            redis = get_redis()
            count, ttl = await redis.eval(_RATE_LIMIT_LUA, 1, redis_key, AUTH_RATE_WINDOW_SECONDS)
            if int(count) > AUTH_RATE_LIMIT:
                retry_after = max(1, int(ttl))
                detail = f"تعداد تلاش‌ها بیش از حد مجاز است. لطفاً {retry_after} ثانیه دیگر مجدداً تلاش نمایید."
                logger.warning(f"Rate limit exceeded ({count}/{AUTH_RATE_LIMIT}) for IP={ip} on {normalized_path}")
                headers = {"Retry-After": str(retry_after)}
                if normalized_path == "/oauth/authorize" and "text/html" in request.headers.get("accept", ""):
                    html_body = (
                        "<!doctype html><html lang='fa' dir='rtl'><head><meta charset='utf-8'>"
                        "<title>محدودیت تعداد درخواست</title></head>"
                        "<body style='font-family:sans-serif;text-align:center;padding:3rem;background:#fdf8f5;color:#333;'>"
                        f"<h2>تعداد درخواست‌ها بیش از حد مجاز است</h2><p>{detail}</p>"
                        "<p><a href='javascript:history.back()'>بازگشت به صفحه ورود</a></p></body></html>"
                    )
                    return HTMLResponse(content=html_body, status_code=429, headers=headers)
                return JSONResponse(status_code=429, content={"detail": detail}, headers=headers)
        except Exception as e:
            logger.warning(f"خطا در بررسی Rate Limit ردیس برای {normalized_path}: {e}")

    return await call_next(request)


# میان‌افزار امنیت تبادلات بین دامنه‌ای (CORS Middleware):
# ثبت بعد از میان‌افزار Rate Limit تا پاسخ‌های 429 نیز هدرهای CORS را دریافت کنند
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://siad.hu.jz.ac.ir",
        "https://auth.hu.jz.ac.ir",
        "https://auth.siad.hu.jz.ac.ir",
        "https://sakoo.hu.jz.ac.ir",
        "http://localhost:8000",
        "http://localhost:8016",
        "http://localhost:8080",
        "http://127.0.0.1:8000",
        "http://127.0.0.1:8016",
        "http://127.0.0.1:8080",
    ],
    allow_origin_regex=r"https?://(.*\.)?hu\.jz\.ac\.ir(:[0-9]+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# تعیین مسیر پوشه فیزیکی برای ارائه فایل‌های ایستا (Static Assets: CSS, JS, تصاویر، فونت‌ها)
BASE_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/c6812e142026361.625f3256d5794.webp", include_in_schema=False)
async def serve_bg_image():
    """ارائه مستقیم تصویر پس‌زمینه کارت ورود در صورت درخواست مستقیم از ریشه وب."""
    from fastapi.responses import FileResponse
    return FileResponse(str(BASE_DIR / "static" / "c6812e142026361.625f3256d5794.webp"))


# ==============================================================================
# ثبت روترها (ماژول‌های مختلف برنامه):
# ==============================================================================
app.include_router(views.router)    # ۱. صفحات رابط کاربری HTML فارسی (Jinja2 Templates)
app.include_router(auth.router)     # ۲. وب‌سرویس‌های احراز هویت، پیامک و اعتبارسنجی OTP
app.include_router(usw.router)      # ۳. اتصال به پنجره ملی خدمات هوشمند دولت من
app.include_router(oauth.router)    # ۴. ارائه‌دهنده پروتکل جهانی OAuth 2.0 و OpenID Connect مودل
