#!/bin/bash
# ==============================================================================
# bulk_copy_quizzes.sh — اجرای دسته‌ای کپی آزمون‌ها (Quiz) بین درس‌های مودل
# استفاده: bash bulk_copy_quizzes.sh
# ==============================================================================
set -u

MOODLE_CONTAINER="${MOODLE_CONTAINER:-moodle_fpm}"
MOODLE_PATH="/var/www/html"
SCRIPT="copy_all_quizzes.php"
LOG_DIR="${LOG_DIR:-./logs}"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/copy_quiz_log_$(date +%Y%m%d_%H%M%S).txt"

echo "=== شروع فرآیند کپی آزمون‌ها در تاریخ $(date) ===" | tee -a "$LOG"
echo "کانتینر مودل: $MOODLE_CONTAINER" | tee -a "$LOG"
echo "فایل لاگ: $LOG" | tee -a "$LOG"

# بررسی اجرای کانتینر
if ! docker ps --format '{{.Names}}' | grep -q "^${MOODLE_CONTAINER}$"; then
    echo "❌ خطا: کانتینر '${MOODLE_CONTAINER}' در حال اجرا نیست." | tee -a "$LOG"
    exit 1
fi

run_copy() {
    local FROM=$1
    local TO=$2
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" | tee -a "$LOG"
    echo "▶ مبدا: from=$FROM  →  مقصد: to=$TO" | tee -a "$LOG"

    docker exec "$MOODLE_CONTAINER" bash -c \
        "if [ -f '$MOODLE_PATH/$SCRIPT' ]; then cd '$MOODLE_PATH' && php '$SCRIPT' --from=$FROM --to=$TO; else echo 'اسکریپت $SCRIPT در مسیر $MOODLE_PATH یافت نشد.'; exit 1; fi" \
        2>&1 | tee -a "$LOG"
}

# ══════════════════════════════════════════
# لیست جفت‌های مبدا → مقصد (درس به درس)
# ══════════════════════════════════════════
run_copy 4076 4090

echo "" | tee -a "$LOG"
echo "════════════════════════════════════════" | tee -a "$LOG"
echo "✅ عملیات کپی به پایان رسید. جزئیات در $LOG ثبت شد." | tee -a "$LOG"
echo "════════════════════════════════════════" | tee -a "$LOG"
