<?php
defined('MOODLE_INTERNAL') || die();

$string['sessioncannotobtainlock'] = '<div dir="rtl" style="text-align: right; background-color: #fff3cd; color: #856404; border: 1px solid #ffeeba; border-right: 5px solid #e0a800; padding: 16px 20px; border-radius: 6px; margin: 15px 0; font-family: Tahoma, Vazirmatn, system-ui, sans-serif;">
<h4 style="margin: 0 0 10px 0; color: #856404; font-size: 16px; font-weight: bold;">⚠️ نشست کاربری شما هم‌اکنون در زبانه (تب) دیگری فعال است</h4>
<p style="font-size: 14px; line-height: 1.8; margin-bottom: 8px;"><strong>کاربر گرامی؛</strong> شما در حال حاضر در زبانه (تب) دیگری از مرورگر مشغول به کار یا انجام عملیاتی در سامانه هستید. به دلیل حفظ امنیت و جلوگیری از تداخل اطلاعات، تا زمانی که کار آن صفحه پایان نیابد، نمی‌توانید کار یا درخواست جدیدی انجام دهید.</p>
<p style="font-size: 13px; line-height: 1.8; margin-bottom: 0;"><strong>اقدامات پیشنهادی:</strong><br>
• لطفاً چند لحظه منتظر بمانید تا فرایند و بارگذاری صفحه در زبانه دیگر به اتمام برسد.<br>
• در صورت امکان، سایر زبانه‌های باز سامانه را ببندید و این صفحه را مجدداً تازه‌سازی (Refresh / F5) نمایید.<br>
• در صورت تداوم، می‌توانید تا زمان انقضای خودکار قفل نشست ({$a->lockexpire}) منتظر بمانید یا مرورگر خود را بسته و دوباره وارد شوید.</p>
</div>
<hr style="border: 0; border-top: 1px dashed #d6d8db; margin: 15px 0;">
<div dir="ltr" style="text-align: left; font-size: 12px; color: #6c757d; line-height: 1.6;">
<p style="margin-bottom: 5px; font-weight: bold;">Technical Details (اطلاعات فنی برای پشتیبانی):</p>
<p style="margin-bottom: 5px;">Unable to obtain lock for session id {$a->id} within {$a->acquiretimeout}.</p>
<p style="margin-bottom: 5px;">It is likely that another page ({$a->whohaslock}) is still running in another browser tab, or it did not release the lock due to an error.</p>
<p style="margin-bottom: 0;">You can wait until the session lock timeout ({$a->lockexpire}) or you can restart your browser session. If this error persists, please notify the server administrator.</p>
</div>';
