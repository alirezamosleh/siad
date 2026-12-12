"""
================================================================================
ارائه‌دهنده استاندارد احراز هویت باز و اوپن‌آی‌دی (OAuth 2.0 / OpenID Connect Provider)
================================================================================

توضیحات پروتکل:
این روتر وظیفه پیاده‌سازی پروتکل استاندارد RFC 6749 و OpenID Connect Core 1.0 را بر عهده دارد
تا مودل بتواند بدون نیاز به هیچ‌گونه پلاگین اختصاصی PHP، مستقیماً از طریق افزونه پیش‌فرض و رسمی
هسته خود (auth_oauth2) با سامانه لاگین ما ارتباط برقرار کند.

چرخه ارتباطی (OAuth 2.0 Authorization Code Flow):
  ۱. کاربر در مودل روی دکمه ورود کلیک می‌کند یا خودکار ریدایرکت می‌شود.
  ۲. مودل کاربر را به اندپوینت `/oauth/authorize` هدایت می‌نماید.
  ۳. کلاینت‌آیدی و آدرس بازگشت (redirect_uri) اعتبارسنجی می‌شوند.
  ۴. کاربر اطلاعات خود را وارد کرده و فرآیند احراز هویت سه‌لایه انجام می‌شود.
  ۵. یک کد کوتاه‌مدت یک‌بارمصرف (auth_code) صادر شده و کاربر با پارامترهای state و code به
     کال‌بک مودل بازگردانده می‌شود.
  ۶. سرور مودل به صورت پشت‌صحنه (Server-to-Server) به اندپوینت `/oauth/token` وصل شده،
     هویت کلاینت را اثبات کرده و کد را با یک توکن امنیتی (access_token) مبادله می‌کند.
  ۷. سرور مودل توکن را به اندپوینت `/oauth/userinfo` ارسال کرده، مشخصات کاربر را می‌گیرد و سشن
     رسمی مودل را برای او برقرار می‌سازد.
"""

import base64
import json
import logging
import secrets
import time
from typing import Dict, Any, Optional
from urllib.parse import quote
from fastapi import APIRouter, Request, Form, Query, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
import jwt

from app.config import get_settings
from app.redis_client import get_redis
from app.security import is_valid_oauth_redirect_uri
from app.services.auth_service import authenticate_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["OAuth 2.0 / OpenID Connect Provider"])

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


async def store_auth_code(code: str, data: Dict[str, Any], ttl: int = 60) -> None:
    """ذخیره کد یکبارمصرف احراز هویت با انقضای خودکار در ردیس."""
    redis = get_redis()
    await redis.setex(f"oauth:code:{code}", ttl, json.dumps(data))


async def pop_auth_code(code: str) -> Optional[Dict[str, Any]]:
    """استخراج و ابطال همزمان کد احراز هویت (اتمیک) جهت جلوگیری از Replay Attack."""
    redis = get_redis()
    try:
        raw = await redis.getdel(f"oauth:code:{code}")
    except Exception:
        # Fallback for Redis servers without getdel
        raw = await redis.get(f"oauth:code:{code}")
        if raw:
            await redis.delete(f"oauth:code:{code}")
    if raw:
        return json.loads(raw)
    return None


async def store_access_token(token: str, data: Dict[str, Any], ttl: int = 3600) -> None:
    """ذخیره توکن دسترسی در ردیس با انقضای مشخص."""
    redis = get_redis()
    await redis.setex(f"oauth:token:{token}", ttl, json.dumps(data))


async def get_access_token(token: str) -> Optional[Dict[str, Any]]:
    """واکشی مشخصات توکن دسترسی از ردیس."""
    redis = get_redis()
    raw = await redis.get(f"oauth:token:{token}")
    if raw:
        return json.loads(raw)
    return None


@router.get("/.well-known/openid-configuration")
async def openid_configuration():
    """
    سند کشف و پیکربندی خودکار اوپن‌آی‌دی (OpenID Connect Discovery Document).
    این اندپوینت به مودل و سایر کلاینت‌ها اجازه می‌دهد آدرس تمامی سرویس‌ها،
    الگوریتم‌های رمزنگاری و فیلدهای پشتیبانی‌شده را خودکار شناسایی کنند.
    """
    settings = get_settings()
    base_url = settings.AUTH_SERVICE_URL.rstrip("/")
    return {
        "issuer": base_url,
        "authorization_endpoint": f"{base_url}/oauth/authorize",
        "token_endpoint": f"{base_url}/oauth/token",
        "userinfo_endpoint": f"{base_url}/oauth/userinfo",
        "jwks_uri": f"{base_url}/oauth/jwks",
        "response_types_supported": ["code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["HS256"],
        "scopes_supported": ["openid", "profile", "email"],
        "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic"],
        "claims_supported": [
            "sub", "iss", "name", "given_name", "family_name",
            "preferred_username", "email", "picture"
        ]
    }


@router.get("/oauth/authorize", response_class=HTMLResponse)
async def oauth_authorize(
    request: Request,
    response_type: str = Query(..., description="حتماً باید برابر 'code' باشد"),
    client_id: str = Query(..., description="شناسه کلاینت ثبت‌شده در مودل"),
    redirect_uri: str = Query(..., description="آدرس کال‌بک بازگشت به مودل"),
    state: Optional[str] = Query(None, description="پارامتر حفظ وضعیت و امنیت نشست مودل"),
    scope: str = Query("openid profile email", description="دامنه‌های دسترسی درخواستی"),
    error: Optional[str] = Query(None),
):
    """
    اندپوینت نمایش صفحه لاگین استاندارد OAuth 2.0 (مرورگر کاربر).
    این متد قالب HTML ورود را بارگذاری کرده و متغیرهای لازم را به فرم تزریق می‌کند.
    """
    settings = get_settings()

    if response_type != "code":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="تنها نوع پاسخ response_type='code' پشتیبانی می‌شود."
        )

    # اعتبارسنجی امنیتی شناسه کلاینت
    if client_id != settings.OAUTH_CLIENT_ID:
        logger.warning(f"درخواست غیرمجاز OAuth2: client_id='{client_id}' منطبق با تنظیمات سیستم نیست.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="شناسه کلاینت درخواستی نامعتبر است (client_id mismatch)."
        )

    # اعتبارسنجی امنیتی آدرس کال‌بک بازگشت با تطبیق دقیق (Exact Match) لیست سفید
    if not is_valid_oauth_redirect_uri(redirect_uri):
        logger.warning(f"درخواست غیرمجاز OAuth2: redirect_uri='{redirect_uri}' در لیست سفید مجاز قرار ندارد.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="آدرس کال‌بک بازگشت (redirect_uri) نامعتبر یا خارج از لیست سفید مجاز سرور است."
        )

    error_message = None
    if error == "invalid_credentials":
        error_message = "نام کاربری یا رمز عبور اشتباه است."

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "app_name": settings.APP_NAME,
            "moodle_url": settings.MOODLE_URL,
            "wantsurl": "",
            "usw_enabled": settings.USW_ENABLED,
            "error_message": error_message,
            "oauth_mode": True,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state or "",
            "scope": scope,
        }
    )


@router.post("/oauth/authorize")
async def oauth_authorize_post(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    user_type: str = Form("student"),
    client_id: str = Form(...),
    redirect_uri: str = Form(...),
    state: Optional[str] = Form(None),
    scope: str = Form("openid profile email"),
):
    """
    پردازش فرم ورود در حالت پروتکل OAuth 2.0 بر اساس دیتابیس انتخابی کاربر (دانشجو، استاد یا لوکال).
    """
    settings = get_settings()

    # اعتبارسنجی شناسه کلاینت و آدرس کال‌بک
    if client_id != settings.OAUTH_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="شناسه کلاینت درخواستی نامعتبر است."
        )

    if not is_valid_oauth_redirect_uri(redirect_uri):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="آدرس کال‌بک بازگشت نامعتبر است."
        )

    # ۱. احراز هویت منحصراً در دیتابیس انتخابی کاربر
    user = await authenticate_user(username, password, user_type=user_type)
    if not user:
        logger.warning(f"ورود OAuth ناموفق بود: اعتبارسنجی کاربر '{username}' با نوع '{user_type}' رد شد.")
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "app_name": settings.APP_NAME,
                "moodle_url": settings.MOODLE_URL,
                "error_message": "نام کاربری یا رمز عبور اشتباه است.",
                "usw_enabled": settings.USW_ENABLED,
                "oauth_mode": True,
                "user_type": user_type,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "state": state or "",
                "scope": scope,
            }
        )

    # ۲. تولید کد تایید یکبار مصرف و بسیار کوتاه‌مدت (۶۰ ثانیه اعتبار) در ردیس
    auth_code = secrets.token_urlsafe(32)
    code_data = {
        "user_id": user["id"],
        "username": user["username"],
        "email": user.get("email") or f"{user['username']}@local",
        "firstname": user.get("firstname") or "User",
        "lastname": user.get("lastname") or user["username"],
        "client_id": client_id,
        "redirect_uri": redirect_uri,
    }
    await store_auth_code(auth_code, code_data, ttl=60)

    # ۳. بازگرداندن کاربر به کال‌بک مودل با انکود صحیح پارامتر state
    sep = "&" if "?" in redirect_uri else "?"
    callback_url = f"{redirect_uri}{sep}code={auth_code}"
    if state:
        callback_url += f"&state={quote(state, safe='')}"

    logger.info(f"کاربر '{username}' با موفقیت تایید شد. در حال ریدایرکت به مودل: {callback_url}")
    return RedirectResponse(url=callback_url, status_code=status.HTTP_302_FOUND)


@router.post("/oauth/token")
async def oauth_token(
    request: Request,
    grant_type: str = Form(...),
    code: str = Form(...),
    redirect_uri: Optional[str] = Form(None),
    client_id: Optional[str] = Form(None),
    client_secret: Optional[str] = Form(None),
):
    """
    اندپوینت مبادله توکن (Token Endpoint) با اعتبارسنجی دقیق طبق RFC 6749.
    
    الزامات امنیتی:
      ۱. اعتبارسنجی هویت کلاینت (client_id و client_secret از طریق Form یا هدر Basic Auth).
      ۲. تطابق دقیق redirect_uri ارسالی با مقدار مرحله ایجاد کد.
      ۳. استخراج و ابطال یک‌باره کد احراز هویت از ردیس.
    """
    settings = get_settings()

    if grant_type != "authorization_code":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "unsupported_grant_type", "error_description": "تنها grant_type='authorization_code' پشتیبانی می‌شود."}
        )

    # ۱. استخراج و اعتبارسنجی مشخصات کلاینت (پشتیبانی همزمان از Form Body و HTTP Basic Auth)
    req_client_id = client_id
    req_client_secret = client_secret

    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Basic "):
        try:
            b64_creds = auth_header[6:].strip()
            decoded = base64.b64decode(b64_creds).decode("utf-8")
            if ":" in decoded:
                req_client_id, req_client_secret = decoded.split(":", 1)
        except Exception:
            pass

    if req_client_id != settings.OAUTH_CLIENT_ID or req_client_secret != settings.OAUTH_CLIENT_SECRET:
        logger.warning(f"خطای احراز هویت کلاینت در /oauth/token: client_id='{req_client_id}'")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_client", "error_description": "شناسه یا کلید محرمانه کلاینت نامعتبر است."}
        )

    # ۲. استخراج و ابطال بلافاصله کد از ردیس (جهت جلوگیری از Replay Attack)
    code_data = await pop_auth_code(code)
    if not code_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_grant", "error_description": "کد احراز هویت نامعتبر است، قبلاً استفاده شده یا منقضی گردیده است."}
        )

    # ۳. تطابق دقیق redirect_uri ارسالی با مقدار زمان ثبت کد (RFC 6749 Section 4.1.3)
    if code_data.get("redirect_uri"):
        if not redirect_uri or redirect_uri != code_data["redirect_uri"]:
            logger.warning(f"تضاد redirect_uri در مبادله توکن: ارسالی='{redirect_uri}'، ثبت‌شده='{code_data['redirect_uri']}'")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": "invalid_grant", "error_description": "آدرس redirect_uri با مقدار اولیه هنگام صدور کد همخوانی ندارد."}
            )

    # ۴. صدور Access Token و ذخیره در ردیس
    access_token = secrets.token_urlsafe(32)
    now = int(time.time())
    expires_in = 3600

    token_data = {
        "user_id": code_data["user_id"],
        "username": code_data["username"],
        "email": code_data["email"],
        "firstname": code_data["firstname"],
        "lastname": code_data["lastname"],
    }
    await store_access_token(access_token, token_data, ttl=expires_in)

    # ۵. صدور شناسه دیجیتال JWT منطبق با استاندارد OpenID Connect
    id_token_payload = {
        "iss": settings.AUTH_SERVICE_URL.rstrip("/"),
        "sub": code_data["username"],
        "aud": code_data["client_id"],
        "iat": now,
        "exp": now + expires_in,
        "preferred_username": code_data["username"],
        "email": code_data["email"],
        "name": f"{code_data['firstname']} {code_data['lastname']}".strip(),
        "given_name": code_data["firstname"],
        "family_name": code_data["lastname"],
    }
    id_token = jwt.encode(id_token_payload, settings.SSO_SECRET, algorithm="HS256")

    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "id_token": id_token,
    }


@router.get("/oauth/userinfo")
async def oauth_userinfo(request: Request):
    """
    اندپوینت استعلام مشخصات کاربر (UserInfo Endpoint).
    این فراخوانی به صورت سرور به سرور توسط مودل انجام می‌شود.
    """
    auth_header = request.headers.get("Authorization") or ""
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="توکن دسترسی Bearer ارسال نشده یا نامعتبر است.")

    token = auth_header[7:].strip()
    token_data = await get_access_token(token)
    if not token_data:
        raise HTTPException(status_code=401, detail="توکن دسترسی منقضی شده یا در سیستم موجود نیست.")

    return {
        "sub": token_data["username"],
        "username": token_data["username"],
        "preferred_username": token_data["username"],
        "email": token_data["email"],
        "name": f"{token_data['firstname']} {token_data['lastname']}".strip(),
        "given_name": token_data["firstname"],
        "family_name": token_data["lastname"],
    }


@router.get("/oauth/jwks")
async def oauth_jwks():
    """
    مجموعه کلیدهای وب جیسون (JSON Web Key Set - JWKS Endpoint).
    این اندپوینت طبق سند /.well-known/openid-configuration معرفی می‌شود.
    از آنجا که امضای ID Token با الگوریتم متقارن HS256 و کلید مشترک انجام می‌گیرد،
    کلید نامتقارن RSA عمومی در این آرایه قرار ندارد، اما وجود این اندپوینت برای
    تکمیل استاندارد OIDC و جلوگیری از خطای 404 در مودل الزامی است.
    """
    return {"keys": []}
