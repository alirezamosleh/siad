#!/bin/bash
# ==============================================================================
# cleanup_extra_bbb.sh — پاکسازی رکوردهای تکراری و منقضی‌شده ضبط‌های BigBlueButton
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SQL_FILE="$SCRIPT_DIR/cleanup_extra_bbb.sql"
ENV_FILE="$SCRIPT_DIR/.env"

if [ -f "$ENV_FILE" ]; then
    # بارگذاری امن متغیرهای دیتابیس از فایل .env در صورت وجود
    # shellcheck disable=SC1090
    export $(grep -E '^(DB_USER|DB_PASSWORD|DB_NAME|MARIADB_PASSWORD)=' "$ENV_FILE" | xargs)
fi

DB_USER="${DB_USER:-alirezabb}"
DB_PASS="${DB_PASSWORD:-${MARIADB_PASSWORD:-}}"
DB_NAME="${DB_NAME:-siad}"
CONTAINER_NAME="moodle_mariadb"

DOCKER_BIN="docker"
if ! docker info >/dev/null 2>&1; then
    DOCKER_BIN="sudo docker"
fi

echo "=== شروع عملیات پاکسازی در تاریخ $(date) ==="

if [ ! -f "$SQL_FILE" ]; then
    echo "❌ خطا: فایل اسکریپت SQL در مسیر $SQL_FILE یافت نشد."
    exit 1
fi

if [ -z "$DB_PASS" ]; then
    echo "❌ خطا: متغیر کلمه عبور دیتابیس (DB_PASSWORD) در فایل .env یا متغیرهای محیطی یافت نشد."
    exit 1
fi

if ! $DOCKER_BIN ps --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
    echo "❌ خطا: کانتینر دیتابیس '${CONTAINER_NAME}' در حال اجرا نیست."
    exit 1
fi

echo "در حال اجرای دستورات پاکسازی بر روی پایگاه داده $DB_NAME..."
$DOCKER_BIN exec -i "$CONTAINER_NAME" mariadb -u "$DB_USER" -p"$DB_PASS" "$DB_NAME" --skip-ssl < "$SQL_FILE"

echo "✅ پاکسازی رکوردهای اضافه و تکراری با موفقیت در تاریخ $(date) انجام شد."
