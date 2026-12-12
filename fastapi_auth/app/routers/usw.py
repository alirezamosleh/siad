"""
================================================================================
روتر اتصال به پنجره واحد خدمات دولت من (USW - Unified State Window OAuth2)
================================================================================

توضیحات معماری و امنیت:
این ماژول اتصال به پنجره خدمات هوشمند دانشگاهی وزارت عتف و دولت من را پیاده‌سازی می‌کند:
  ۱. ایجاد پارامتر امنیتی ضد جعل درخواست (Anti-CSRF State) در ردیس با انقضای ۱۰ دقیقه‌ای.
  ۲. هدایت کاربر به صفحه ورود دولت من (/auth/usw/login) با شناسه کلاینت و State امن.
  ۳. دریافت کد تایید در اندپوینت بازگشتی (/auth/usw/callback) و ابطال آنی State در ردیس.
  ۴. تبادل غیرهمزمان (Async) کد با Access Token از سرورهای دولت من.
  ۵. استعلام اطلاعات هویتی و کد ملی کاربر از وب‌سرویس UserInfo.
  ۶. تطبیق با کد ملی ثبت‌شده در مودل یا ایجاد خودکار حساب کاربر (JIT Provisioning).
  ۷. اعتبارسنجی آدرس مقصد (Open Redirect Protection) و صدور بلیت ورود یکپارچه SSO.
"""

import json
import logging
import secrets
from typing import Optional, Dict, Any
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from app.config import get_settings
from app.redis_client import get_redis
from app.routers.oauth import store_auth_code
from app.security import create_sso_ticket, is_safe_redirect_url, is_valid_oauth_redirect_uri
from app.services.auth_service import get_or_create_usw_user
from app.services.usw_service import (
    get_usw_authorize_url,
    exchange_code_for_token,
    fetch_userinfo,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth/usw", tags=["USW OAuth2"])


async def create_usw_state(
    wantsurl: Optional[str] = None,
    oauth_mode: bool = False,
    client_id: Optional[str] = None,
    redirect_uri: Optional[str] = None,
    oauth_state: Optional[str] = None,
) -> str:
    """
    ایجاد شناسه تصادفی Nonce و ذخیره در ردیس با انقضای ۱۰ دقیقه‌ای.
    این کلید جهت پیشگیری قطعی از حملات جعل درخواست میان‌سایتی (CSRF) استفاده می‌شود.
    """
    settings = get_settings()
    valid_oauth = (
        bool(oauth_mode)
        and client_id == settings.OAUTH_CLIENT_ID
        and is_valid_oauth_redirect_uri(redirect_uri)
    )
    nonce = secrets.token_urlsafe(32)
    state_payload = {
        "wantsurl": wantsurl if is_safe_redirect_url(wantsurl) else "",
        "oauth_mode": valid_oauth,
        "client_id": client_id if valid_oauth else "",
        "redirect_uri": redirect_uri if valid_oauth else "",
        "oauth_state": oauth_state or "",
    }
    redis = get_redis()
    await redis.setex(f"usw:state:{nonce}", 600, json.dumps(state_payload))
    return nonce


async def verify_and_consume_usw_state(state: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    اعتبارسنجی صحت پارامتر State و ابطال یک‌باره آن از ردیس (Single-Use Anti-Replay).
    در صورت نامعتبر بودن یا منقضی شدن، مقدار None بازگردانده می‌شود.
    """
    if not state:
        return None
    redis = get_redis()
    key = f"usw:state:{state}"
    try:
        raw = await redis.getdel(key)
    except Exception:
        raw = await redis.get(key)
        if raw is not None:
            await redis.delete(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except Exception:
        # سازگاری با مقادیر رشته‌ای قدیمی
        return {"wantsurl": raw, "oauth_mode": False}


@router.get("/login")
async def usw_login(
    wantsurl: Optional[str] = Query(None),
    oauth_mode: bool = Query(False),
    client_id: Optional[str] = Query(None),
    redirect_uri: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
):
    """
    هدایت کاربر به صفحه لاگین پنجره واحد خدمات دولت من (USW).
    پشتیبانی کامل از هر دو حالت ورود مستقیم (Direct SSO) و استاندارد پروتکل OAuth2.
    """
    settings = get_settings()
    if not settings.USW_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ورود از طریق دولت من (USW) در حال حاضر در سامانه فعال نیست."
        )

    if oauth_mode or client_id or redirect_uri:
        if client_id != settings.OAUTH_CLIENT_ID or not is_valid_oauth_redirect_uri(redirect_uri):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="مشخصات کلاینت یا آدرس کال‌بک بازگشت OAuth2 نامعتبر است."
            )

    # در صورت وجود پارامترهای OAuth2، آن‌ها را در State امن ذخیره می‌کنیم
    usw_state = await create_usw_state(
        wantsurl=wantsurl,
        oauth_mode=oauth_mode,
        client_id=client_id,
        redirect_uri=redirect_uri,
        oauth_state=state,
    )
    auth_url = get_usw_authorize_url(usw_state)
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.get("/callback")
async def usw_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """
    اندپوینت دریافت بازگشت از دولت من (USW Callback Endpoint).
    
    مراحل:
      ۱. بررسی عدم لغو توسط کاربر
      ۲. اعتبارسنجی و ابطال پارامتر امنیتی State از ردیس
      ۳. تبادل کد با توکن دسترسی (Access Token)
      ۴. واکشی پروفایل و کد ملی کاربر
      ۵. تطبیق با کاربران مودل یا ثبت‌نام کاربر جدید
      ۶. هدایت با Authorization Code (حالت OAuth2) یا صدور بلیت امن SSO (حالت مستقیم)
    """
    settings = get_settings()

    if error:
        logger.error(f"دریافت خطا از پنجره دولت من: {error}")
        return RedirectResponse(url="/?error=usw_denied")

    if not code or not state:
        logger.warning("درخواست بازگشت از دولت من فاقد پارامتر کد یا پارامتر امنیتی وضعیت است.")
        return RedirectResponse(url="/?error=usw_token_failed")

    # ۱. اعتبارسنجی امنیتی State در برابر حملات CSRF
    state_data = await verify_and_consume_usw_state(state)
    if state_data is None:
        logger.error(f"پارامتر امنیتی state نامعتبر است یا منقضی شده: {state}")
        return RedirectResponse(url="/?error=usw_token_failed")

    # ۲. مبادله کد احراز هویت با Access Token از وب‌سرویس دولت من
    access_token = await exchange_code_for_token(code)
    if not access_token:
        logger.error("خطا در دریافت توکن دسترسی از سرور دولت من")
        return RedirectResponse(url="/?error=usw_token_failed")

    # ۳. استعلام مشخصات فردی کاربر از سرور دولت من
    userinfo = await fetch_userinfo(access_token)
    if not userinfo:
        logger.error("خطا در واکشی مشخصات کاربری از سرور دولت من")
        return RedirectResponse(url="/?error=usw_userinfo_failed")

    # ۴. تطبیق با حساب موجود در مودل یا ایجاد خودکار حساب کاربری
    user = await get_or_create_usw_user(userinfo)
    if not user:
        logger.error(f"هیچ حساب کاربری منطبقی برای مشخصات دولت من یافت نشد: {userinfo}")
        return RedirectResponse(url="/?error=usw_user_not_found")

    # ۵. بررسی مسیر بازگشت: در صورت جریان OAuth2، صدور auth_code و ریدایرکت به مودل
    if (
        state_data.get("oauth_mode")
        and state_data.get("client_id") == settings.OAUTH_CLIENT_ID
        and is_valid_oauth_redirect_uri(state_data.get("redirect_uri"))
    ):
        redirect_uri = state_data["redirect_uri"]
        client_id = state_data["client_id"]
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
        sep = "&" if "?" in redirect_uri else "?"
        callback_url = f"{redirect_uri}{sep}code={auth_code}"
        if state_data.get("oauth_state"):
            callback_url += f"&state={quote(state_data['oauth_state'], safe='')}"
        logger.info(f"کاربر '{user['username']}' از دولت من با موفقیت وارد جریان OAuth2 شد: {callback_url}")
        return RedirectResponse(url=callback_url, status_code=status.HTTP_302_FOUND)

    # ۶. حالت ورود مستقیم: بررسی ایمنی آدرس مقصد و صدور بلیت ورود یکپارچه SSO
    wantsurl = state_data.get("wantsurl")
    target_redirect = wantsurl if is_safe_redirect_url(wantsurl) else "/my/"
    ticket = create_sso_ticket(user["id"], user["username"], wantsurl=target_redirect)
    sso_url = f"{settings.MOODLE_URL}/auth/sadaa/sso.php?ticket={ticket}"
    return RedirectResponse(url=sso_url, status_code=status.HTTP_302_FOUND)
