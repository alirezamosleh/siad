"""
================================================================================
روتر وب‌سرویس‌های احراز هویت، پیامک و لاگین (Authentication & OTP REST API)
================================================================================

آموزش مفاهیم پایه برای تازه‌کاران با FastAPI:
--------------------------------------------------------------------------------
۱. ساختار وب‌سرویس REST در FastAPI:
   هر تابع یک اندپوینت (Endpoint) است که با یک متد HTTP (مانند GET یا POST) مشخص می‌شود:
     - `@router.get("/path")`: برای واکشی و خواندن داده‌ها (بدون تغییر در دیتابیس).
     - `@router.post("/path")`: برای ارسال داده‌های جدید (مثل فرم لاگین یا ثبت‌نام).
   
۲. نحوه دریافت داده‌های بدنه درخواست (Request Body):
   وقتی در تعریف تابع می‌نویسید `async def api_login(req: LoginRequest):`
   فریم‌ورک FastAPI به صورت خودکار:
     الف) بدنه خام JSON ارسالی کلاینت را می‌خواند.
     ب) آن را تحویل کلاس `LoginRequest` می‌دهد تا چک کند آیا username و password ارسال شده‌اند یا خیر.
     ج) اگر معتبر بود، داده را در قالب یک شیء پایتونی تمیز به نام `req` در اختیار شما قرار می‌دهد (`req.username`).
     د) اگر نامعتبر بود، بلافاصله پاسخ خطای 422 برمی‌گرداند بدون اینکه حتی کد تابع اجرا شود.

۳. مدیریت استثناها با `HTTPException`:
   در پایتون معمولی خطاها با `raise ValueError(...)` مدیریت می‌شوند؛
   اما در FastAPI برای بازگرداندن پاسخ خطای استاندارد HTTP به کلاینت (فرانت‌اند)،
   از `raise HTTPException(status_code=401, detail="پیام خطا")` استفاده می‌کنیم.
   این کار باعث می‌شود کلاینت دقیقاً کد وضعیت HTTP متناسب را دریافت کند.
================================================================================
"""

import logging
import secrets
import urllib.parse
from urllib.parse import quote
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, status, Response

from app.config import get_settings
from app.models import (
    LoginRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    AuthResponse,
    SendOtpRequest,
    SendOtpResponse,
    VerifyOtpRequest,
)
from app.security import (
    create_sso_ticket,
    create_password_reset_token,
    verify_password_reset_token,
    is_safe_redirect_url,
    is_valid_oauth_redirect_uri,
)
from app.services.auth_service import (
    authenticate_user,
    find_user_by_identifier,
    update_user_password,
    get_user_phone,
    bridge_moodle_session,
)
from app.services.sms_service import send_otp_sms, mask_phone_number
from app.services.otp_service import create_and_store_otp, verify_otp_code
from app.services.email_service import send_password_reset_email
from app.routers.oauth import store_auth_code

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Authentication API"])


@router.post("/login", response_model=AuthResponse)
async def api_login(req: LoginRequest, response: Response):
    """
    پردازش ورود مستقیم از طریق کلمه عبور (Direct Password Authentication API).
    
    مراحل کار:
      ۱. استعلام هویت از خط لوله آبشاری سه‌لایه:
         - لایه ۱: دانشجویان در دیتابیس دانشگاهی اوراکل
         - لایه ۲: اساتید در دیتابیس دانشگاهی اوراکل
         - لایه ۳: کارمندان و مدیران در جدول mdl_user مودل
      ۲. در صورت تایید هویت، صدور بلیت رمزگذاری‌شده دیجیتال (SSO Ticket) یا کد OAuth2.
      ۳. هدایت کاربر به صفحه مقصد یا کال‌بک بازگشت.
    """
    settings = get_settings()

    # ۱. احراز هویت در دیتابیس انتخابی کاربر (دانشجو، استاد یا لوکال)
    user = await authenticate_user(req.username, req.password, user_type=req.user_type)
    if not user:
        logger.warning(f"ورود مستقیم ناموفق: مشخصات واردشده برای '{req.username}' (نوع: {req.user_type}) صحیح نیست.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نام کاربری یا رمز عبور اشتباه است."
        )

    logger.info(f"مشخصات کاربر '{req.username}' با موفقیت در خط لوله احراز هویت تایید گردید.")

    # ۲. در صورت فراخوانی از جریان پروتکل OAuth 2.0 مودل
    if req.redirect_uri or req.client_id:
        if (
            not req.client_id
            or not req.redirect_uri
            or req.client_id != settings.OAUTH_CLIENT_ID
            or not is_valid_oauth_redirect_uri(req.redirect_uri)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="مشخصات کلاینت یا آدرس کال‌بک بازگشت OAuth2 نامعتبر است."
            )

        auth_code = secrets.token_urlsafe(32)
        code_data = {
            "user_id": user["id"],
            "username": user["username"],
            "email": user.get("email") or f"{user['username']}@local",
            "firstname": user.get("firstname") or "User",
            "lastname": user.get("lastname") or user["username"],
            "client_id": req.client_id,
            "redirect_uri": req.redirect_uri,
        }
        await store_auth_code(auth_code, code_data, ttl=60)

        sep = "&" if "?" in req.redirect_uri else "?"
        callback_url = f"{req.redirect_uri}{sep}code={auth_code}"
        if req.state:
            callback_url += f"&state={quote(req.state, safe='')}"

        logger.info(f"کاربر '{req.username}' با موفقیت در جریان OAuth2 تایید شد. ریدایرکت: {callback_url}")
        return AuthResponse(
            success=True,
            message="ورود موفقیت‌آمیز بود.",
            redirect_url=callback_url
        )

    # ۳. ورود مستقیم: صدور بلیت امن SSO و بازگشت به مودل
    target_redirect = req.wantsurl if is_safe_redirect_url(req.wantsurl) else "/my/"
    ticket = create_sso_ticket(user["id"], user["username"], wantsurl=target_redirect)
    sso_redirect = f"{settings.MOODLE_URL}/auth/sadaa/sso.php?ticket={ticket}"

    return AuthResponse(
        success=True,
        message="ورود موفقیت‌آمیز بود.",
        redirect_url=sso_redirect
    )


@router.post("/otp/send", response_model=SendOtpResponse)
async def api_otp_send(req: SendOtpRequest):
    """
    ارسال ناهمگام کد تایید یکبار مصرف (OTP) به شماره همراه کاربر.
    
    مراحل کار:
      ۱. جستجوی کاربر در پایگاه داده مودل بر اساس شناسه کاربری، کد دانشجویی یا کد ملی.
      ۲. استخراج شماره همراه معتبر کاربر از فیلدهای phone2 یا phone1.
      ۳. اعمال محدودیت‌های ارسال مجدد (Cooldown / Rate Limiting).
      ۴. تولید کد تصادفی رمزنگاری‌شده و ذخیره موقت آن با مهلت اعتبار مشخص در ردیس (TTL).
      ۵. ارسال پیامک از طریق درگاه پیامک.
    """
    username = req.username.strip()
    if not username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="لطفاً نام کاربری، شماره دانشجویی یا کد ملی خود را وارد نمایید."
        )

    # ۱. جستجوی مشخصات کاربر در پایگاه داده
    user = await find_user_by_identifier(username)
    if not user:
        logger.warning(f"ارسال پیامک ناموفق: کاربر '{username}' در پایگاه داده یافت نشد.")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="کاربری با این مشخصات در سامانه یافت نشد."
        )

    # ۲. استخراج و اعتبارسنجی شماره همراه ثبت‌شده کاربر
    phone = get_user_phone(user)
    if not phone:
        logger.warning(f"ارسال پیامک ناموفق: برای کاربر '{username}' شماره تلفن همراه ثبت نشده است.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="شماره تلفن همراه معتبری برای این حساب کاربری در سامانه ثبت نشده است. لطفاً با رمز عبور وارد شوید یا با پشتیبانی تماس بگیرید."
        )

    # ۳. تولید کد تایید یکبار مصرف و ثبت در حافظه با کنترل محدودیت زمانی در ردیس
    ok, msg, code, cooldown = await create_and_store_otp(user["username"], user["id"], phone)
    if not ok:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=msg)

    # ۴. ارسال پیامک از طریق وب‌سرویس پیامکی
    sms_ok, sms_msg = await send_otp_sms(phone, code)
    if not sms_ok:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=sms_msg)

    masked = mask_phone_number(phone)

    return SendOtpResponse(
        success=True,
        message=f"کد تایید یکبار مصرف به شماره {masked} پیامک شد.",
        masked_phone=masked,
        cooldown_seconds=cooldown,
        debug_code=None
    )


@router.post("/otp/verify", response_model=AuthResponse)
async def api_otp_verify(req: VerifyOtpRequest, response: Response):
    """
    اعتبارسنجی ناهمگام کد یکبار مصرف (OTP) و صدور مجوز ورود به مودل.
    """
    settings = get_settings()
    username = req.username.strip()
    code = req.get_code()

    if not username or not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="نام کاربری و کد تایید الزامی است."
        )

    # ۱. جستجوی کاربر در پایگاه داده
    user = await find_user_by_identifier(username)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="کاربر در سامانه یافت نشد."
        )

    # ۲. تطبیق و اعتبارسنجی کد یکبار مصرف در ردیس
    valid, msg, entry = await verify_otp_code(user["username"], code)
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg
        )

    # ۳. در صورت فراخوانی از جریان OAuth2 استاندارد مودل
    if req.redirect_uri or req.client_id:
        if (
            not req.client_id
            or not req.redirect_uri
            or req.client_id != settings.OAUTH_CLIENT_ID
            or not is_valid_oauth_redirect_uri(req.redirect_uri)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="مشخصات کلاینت یا آدرس کال‌بک بازگشت OAuth2 نامعتبر است."
            )

        auth_code = secrets.token_urlsafe(32)
        code_data = {
            "user_id": user["id"],
            "username": user["username"],
            "email": user.get("email") or f"{user['username']}@local",
            "firstname": user.get("firstname") or "User",
            "lastname": user.get("lastname") or user["username"],
            "client_id": req.client_id,
            "redirect_uri": req.redirect_uri,
        }
        await store_auth_code(auth_code, code_data, ttl=60)

        sep = "&" if "?" in req.redirect_uri else "?"
        callback_url = f"{req.redirect_uri}{sep}code={auth_code}"
        if req.state:
            callback_url += f"&state={quote(req.state, safe='')}"

        logger.info(f"کاربر '{username}' با کد یکبار مصرف از طریق OAuth2 وارد شد. ریدایرکت: {callback_url}")
        return AuthResponse(
            success=True,
            message="ورود با کد تایید با موفقیت انجام شد.",
            redirect_url=callback_url
        )

    # ۴. صدور بلیت دیجیتال یکپارچه SSO جهت ورود مستقیم به مودل
    target_redirect = req.wantsurl if is_safe_redirect_url(req.wantsurl) else "/my/"
    ticket = create_sso_ticket(user["id"], user["username"], wantsurl=target_redirect)
    sso_redirect = f"{settings.MOODLE_URL}/auth/sadaa/sso.php?ticket={ticket}"

    return AuthResponse(
        success=True,
        message="ورود با کد تایید با موفقیت انجام شد.",
        redirect_url=sso_redirect
    )


@router.post("/forgot-password", response_model=AuthResponse)
async def api_forgot_password(req: ForgotPasswordRequest, background_tasks: BackgroundTasks):
    """
    پردازش ناهمگام درخواست فراموشی رمز عبور.
    
    به دلایل امنیتی (جلوگیری از حملات برشماری نام کاربری / Account Enumeration):
    همواره یک پیام یکسان بازگردانده می‌شود، اما در پس‌زمینه (Background Task)،
    در صورت وجود ایمیل، توکن رمزنگاری‌شده بازیابی تولید و ارسال می‌گردد.
    """
    settings = get_settings()
    user = await find_user_by_identifier(req.identifier)

    success_msg = "در صورتی که اطلاعات واردشده در سامانه موجود باشد، لینک بازیابی رمز ارسال گردید."

    if user and user.get("email"):
        token = create_password_reset_token(user["id"], user["username"])
        reset_link = f"{settings.AUTH_SERVICE_URL}/reset-password?token={token}"

        # ارسال ایمیل در پس‌زمینه بدون مسدودکردن پاسخ شبکه
        background_tasks.add_task(
            send_password_reset_email,
            to_email=user["email"],
            username=user.get("firstname") or user["username"],
            reset_url=reset_link
        )

    return AuthResponse(success=True, message=success_msg)


@router.post("/reset-password", response_model=AuthResponse)
async def api_reset_password(req: ResetPasswordRequest):
    """
    تغییر و تنظیم رمز عبور جدید با توکن دیجیتال تاییدشده (JWT Password Reset).
    
    مراحل کار:
      ۱. اعتبارسنجی امضای دیجیتال و تاریخ انقضای توکن.
      ۲. هش‌کردن امن کلمه عبور جدید مطابق استاندارد Moodle Bcrypt ($2y$).
      ۳. بروزرسانی فیلد password کاربر در پایگاه داده.
    """
    payload = verify_password_reset_token(req.token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="لینک بازیابی رمز نامعتبر است یا منقضی شده است."
        )

    user_id = payload.get("uid")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="شناسه نامعتبر است.")

    updated = await update_user_password(int(user_id), req.new_password)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="خطا در ذخیره رمز عبور جدید. لطفاً مجدداً تلاش کنید."
        )

    return AuthResponse(
        success=True,
        message="رمز عبور با موفقیت تغییر یافت. اکنون می‌توانید وارد شوید.",
        redirect_url="/"
    )
