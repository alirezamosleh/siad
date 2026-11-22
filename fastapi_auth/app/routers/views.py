"""
================================================================================
روتر صفحات و رابط کاربری وب (Views & HTML Rendering with Jinja2)
================================================================================

آموزش مفاهیم پایه برای تازه‌کاران با FastAPI:
--------------------------------------------------------------------------------
۱. موتور قالب‌ساز (Template Engine) Jinja2 چیست؟
   در برنامه‌های وب، ما می‌خواهیم کدهای HTML به صورت پویا (Dynamic) تولید شوند؛
   مثلاً نام سایت، پیام‌های خطا، یا آدرس بازگشت (wantsurl) درون تگ‌های HTML تزریق شوند.
   در پایتون، `Jinja2` استانداردترین موتور قالب‌ساز است که با علامت‌های:
     - `{{ variable }}`: مقدار یک متغیر پایتون را در HTML چاپ می‌کند.
     - `{% if condition %} ... {% endif %}`: شرط‌های منطقی در HTML اجرا می‌کند.
     - `{% for item in list %} ... {% endfor %}`: حلقه روی لیست‌ها اجرا می‌کند.

۲. چرا `request: Request` در متدهای قالب الزامی است؟
   در نسخه جدید Starlette و FastAPI، تابع `TemplateResponse` حتماً باید شیء `request`
   را به عنوان ورودی دریافت کند تا بتواند متغیرهای نشست (Session)، کوکی‌ها،
   هدرها و مسیرهای URL را در اختیار قالب Jinja2 قرار دهد.

۳. چرا `include_in_schema=False` را در `APIRouter` قرار دادیم؟
   مستندات خودکار `/docs` (Swagger) مخصوص وب‌سرویس‌های REST (با فرمت JSON) است.
   صفحاتی که خروجی آن‌ها فایل کامل HTML برای مرورگر کاربر است را با این پارامتر از
   صفحه Swagger مخفی می‌کنیم تا مستندات API فنی تمیز و خلوت بماند.
================================================================================
"""

from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.config import get_settings

# ساخت شیء روتر اختصاصی برای صفحات رابط کاربری:
router = APIRouter(include_in_schema=False)

# مشخص کردن دایرکتوری فیزیکی قالب‌های HTML:
BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/", response_class=HTMLResponse)
@router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    wantsurl: Optional[str] = Query(None, description="آدرس صفحه‌ای که کاربر قبل از لاگین قصد مشاهده آن را داشته است"),
    error: Optional[str] = Query(None, description="کد خطای احتمالی برگشتی از سایر سرویس‌ها"),
):
    """
    نمایش صفحه رابط کاربری ورود مدرن سامانه.
    
    پارامترهای ورودی از طریق Query String در URL دریافت می‌شوند:
    مثال: https://auth.hu.jz.ac.ir/login?wantsurl=%2Fmy%2F&error=usw_denied
    
    این تابع:
      ۱. کد خطای ارسالی در URL را به پیام فارسی روان تبدیل می‌کند.
      ۲. تنظیمات سایت را بارگذاری می‌کند.
      ۳. صفحه login.html را با داده‌های متنی پر کرده و به مرورگر تحویل می‌دهد.
    """
    settings = get_settings()
    
    # ترجمه کدهای خطای انگلیسی به پیام‌های راهنمای کاربرپسند فارسی:
    error_message = None
    if error == "usw_denied":
        error_message = "ورود از طریق دولت من توسط شما لغو شد."
    elif error == "usw_token_failed":
        error_message = "ارتباط با سرور دولت من (USW) برقرار نشد. لطفاً چند لحظه دیگر تلاش فرمایید."
    elif error == "usw_userinfo_failed":
        error_message = "خطا در استعلام اطلاعات هویتی از پنجره واحد دولت."
    elif error == "usw_user_not_found":
        error_message = "حساب کاربری منطبق با کد ملی شما در سامانه دانشگاه یافت نشد."

    # رندر کردن قالب login.html و ارسال متغیرهای لازم (context) به قالب:
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "app_name": settings.APP_NAME,
            "moodle_url": settings.MOODLE_URL,
            "wantsurl": wantsurl or "",
            "usw_enabled": settings.USW_ENABLED,
            "error_message": error_message,
        }
    )


@router.get("/forgot-password")
async def forgot_password_page():
    """در صورت باز شدن مستقیم صفحه فراموشی رمز، کاربر به صفحه اصلی هدایت می‌شود."""
    return RedirectResponse(url="/login", status_code=302)


@router.get("/reset-password")
async def reset_password_page():
    """در صورت باز شدن مستقیم صفحه تغییر رمز، کاربر به صفحه اصلی هدایت می‌شود."""
    return RedirectResponse(url="/login", status_code=302)
