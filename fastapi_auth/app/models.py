"""
================================================================================
مدل‌های داده، اعتبارسنجی ورودی/خروجی و اسکیمای Pydantic
================================================================================

آموزش مفاهیم پایه برای تازه‌کاران با FastAPI و Pydantic:
--------------------------------------------------------------------------------
۱. پیدنتیک (Pydantic) چیست و چه نقشی در FastAPI دارد؟
   پیدنتیک قدرتمندترین کتابخانه پایتون برای «اعتبارسنجی داده‌ها» (Data Validation)
   و «تبدیل انواع داده» (Data Parsing & Serialization) است.
   در فریم‌ورک‌های قدیمی (مانند Flask یا جنگوی خام)، اگر کاربری به جای عدد، متن می‌فرستاد
   یا یک فیلد اجباری را نمی‌فرستاد، شما باید ده‌ها خط دستور `if` می‌نوشتید تا داده را
   بررسی کنید. در FastAPI، شما فقط یک کلاس از جنس `BaseModel` می‌سازید و مشخص می‌کنید
   هر فیلد چه نوعی (str, int, bool) دارد.

۲. علامت سه‌نقطه (...) در `Field(...)` به چه معناست؟
   در پایتون، `...` (Ellipsis) به معنی «اجباری بودن این فیلد» است. یعنی اگر کاربر در بدنه
   درخواست (JSON Body) این فیلد را ارسال نکند، FastAPI به صورت خودکار با کد خطای 422
   (Unprocessable Entity) به کاربر پیام می‌دهد که این فیلد ارسال نشده است.
   در مقابل، اگر بنویسید `Field(None)` یعنی این فیلد اختیاری (Optional) است.

۳. مزایای ساختن مدل‌های Pydantic در FastAPI:
   الف) تبدیل خودکار JSON ارسالی کلاینت به اشیاء و دیکشنری پایتون با تایپ مشخص.
   ب) بررسی طول متن، رنج اعداد، و ساختار ایمیل (`min_length`, `max_length`, `gt`, `lt`).
   ج) تولید خودکار مستندات تعاملی Swagger و Redoc در آدرس‌های `/docs` و `/redoc`.
   د) جلوگیری از نشت اطلاعات حساس (با تعریف اسکیمای Response جداگانه برای خروجی).
================================================================================
"""

from typing import Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """
    اسکیمای درخواست ورود با کلمه عبور (/api/login).
    
    این مدل داده‌های ارسالی کاربر از فرم ورود وب یا فراخوانی REST API را دریافت می‌کند:
    - فیلدهای اجباری: username و password
    - فیلدهای اختیاری: wantsurl (صفحه مقصد در مودل)، و پارامترهای پروتکل OAuth2
    """
    username: str = Field(
        ...,
        description="نام کاربری، شماره دانشجویی، کد استادی یا کد ملی کاربر"
    )
    password: str = Field(
        ...,
        description="کلمه عبور خام کاربر جهت اعتبارسنجی در اوراکل یا مودل"
    )
    user_type: str = Field(
        "student",
        description="نوع ورود انتخابی کاربر: student (دانشجو)، teacher (استاد) یا local (لوکال)"
    )
    wantsurl: Optional[str] = Field(
        None,
        description="آدرس صفحه درخواستی کاربر در مودل جهت بازگشت به آن پس از ورود موفق (مثلاً /course/view.php?id=12)"
    )
    # فیلدهای اختصاصی پروتکل OAuth 2.0 (در صورتی که مودل یا کلاینت دیگری این صفحه را باز کرده باشد):
    client_id: Optional[str] = Field(
        None,
        description="شناسه کلاینت OAuth در صورت فعال بودن پروتکل OAuth 2.0"
    )
    redirect_uri: Optional[str] = Field(
        None,
        description="آدرس کال‌بک بازگشت به مودل در پروتکل OAuth 2.0"
    )
    state: Optional[str] = Field(
        None,
        description="پارامتر حفظ وضعیت و امنیت نشست مودل در پروتکل OAuth 2.0 (جلوگیری از CSRF)"
    )
    scope: Optional[str] = Field(
        None,
        description="دامنه‌های دسترسی درخواستی (مانند openid profile email)"
    )


class ForgotPasswordRequest(BaseModel):
    """
    اسکیمای درخواست بازیابی کلمه عبور (/api/forgot-password).
    کاربر شناسه خود را وارد می‌کند تا لینک بازیابی به ایمیل او ارسال شود.
    """
    identifier: str = Field(
        ...,
        description="شناسه هویتی شامل نام کاربری، شماره دانشجویی، کد ملی یا آدرس ایمیل"
    )


class ResetPasswordRequest(BaseModel):
    """
    اسکیمای تغییر رمز عبور با توکن تاییدیه (/api/reset-password).
    این مدل تضمین می‌کند رمز عبور جدید حداقل ۶ کاراکتر باشد.
    """
    token: str = Field(
        ...,
        description="توکن امضاشده JWT ارسال‌شده به ایمیل کاربر"
    )
    new_password: str = Field(
        ...,
        min_length=6,
        description="کلمه عبور جدید (حداقل ۶ کاراکتر الزامی است)"
    )


class SendOtpRequest(BaseModel):
    """
    اسکیمای درخواست ارسال کد یکبار مصرف پیامکی (/api/otp/send).
    کاربر فقط نام کاربری یا شماره دانشجویی خود را می‌فرستد؛
    سیستم خودش شماره موبایل ثبت‌شده کاربر را از دیتابیس استخراج کرده و پیامک می‌کند.
    """
    username: str = Field(
        ...,
        description="شناسه هویتی کاربر جهت استخراج شماره موبایل ثبت‌شده در سیستم"
    )


class SendOtpResponse(BaseModel):
    """
    اسکیمای پاسخ ارسال کد یکبار مصرف پیامکی (خروجی به کلاینت).
    برای حفظ حریم خصوصی، شماره تلفن کاربر ماسک شده بازگردانده می‌شود (مثلاً 0912***3326).
    """
    success: bool = Field(..., description="وضعیت موفقیت‌آمیز بودن ارسال پیامک")
    message: str = Field(..., description="پیام توضیحی جهت نمایش به کاربر در رابط کاربری")
    masked_phone: Optional[str] = Field(None, description="شماره موبایل ماسک‌شده کاربر")
    cooldown_seconds: int = Field(60, description="مدت زمان انتظار اجباری تا امکان ارسال مجدد پیامک (ثانیه)")
    debug_code: Optional[str] = Field(None, description="کد دیباگ تستی (تنها زمانی که SMS_DEBUG_MODE فعال باشد)")


class VerifyOtpRequest(BaseModel):
    """
    اسکیمای اعتبارسنجی کد یکبار مصرف پیامکی و ورود به سامانه (/api/otp/verify).
    پشتیبانی همزمان از فیلدهای code و otp_code جهت سازگاری کامل با فرمت‌های مختلف فرانت‌اند.
    """
    username: str = Field(..., description="نام کاربری متقاضی ورود")
    code: Optional[str] = Field(None, description="کد یکبار مصرف عددی")
    otp_code: Optional[str] = Field(None, description="کد یکبار مصرف ارسالی فرانت‌اند")
    wantsurl: Optional[str] = Field(None, description="آدرس صفحه مقصد درخواستی در مودل")
    client_id: Optional[str] = Field(None, description="شناسه کلاینت در جریان OAuth2")
    redirect_uri: Optional[str] = Field(None, description="آدرس کال‌بک در جریان OAuth2")
    state: Optional[str] = Field(None, description="وضعیت نشست در جریان OAuth2")

    def get_code(self) -> str:
        """استخراج امن کد پیامکی از هر کدام از فیلدهای code یا otp_code."""
        return (self.otp_code or self.code or "").strip()



class AuthResponse(BaseModel):
    """
    اسکیمای پاسخ استاندارد برای احراز هویت موفق یا ناموفق.
    در صورت موفقیت، `redirect_url` حاوی آدرس بلیت SSO به مودل یا کال‌بک OAuth2 خواهد بود.
    """
    success: bool = Field(..., description="نتیجه موفقیت یا عدم موفقیت درخواست")
    message: str = Field(..., description="پیام شفاف و توصیفی جهت نمایش در کادر آلرت فرم")
    redirect_url: Optional[str] = Field(None, description="آدرس هدایت کاربر پس از لاگین موفق")
    token: Optional[str] = Field(None, description="توکن نشست محلی کاربر (اختیاری)")
