#!/bin/bash
set -e

# Ensure moodledata directory exists and has proper permissions
mkdir -p /var/moodledata
chown -R www-data:www-data /var/moodledata
chmod 777 /var/moodledata

if [ "$1" = "cron" ]; then
    echo "=== Starting Moodle Cron Daemon (Official PHP-FPM image) ==="
    # Wait for database and moodle to be reachable
    sleep 10
    while true; do
        echo "=== [$(date '+%Y-%m-%d %H:%M:%S')] Running Moodle Cron ==="
        su -s /bin/bash www-data -c "php /var/www/html/admin/cli/cron.php" || true
        sleep 60
    done
fi

# Automatically ensure Moodle Universal Cache (MUC) uses Redis instead of File cache
if [ -f /usr/local/bin/configure_redis_cache.php ]; then
    (
        for attempt in $(seq 1 30); do
            if su -s /bin/bash www-data -c "php /usr/local/bin/configure_redis_cache.php"; then
                break
            fi
            echo "=== [Redis MUC] Waiting for MariaDB/Redis readiness (attempt ${attempt}/30)... ==="
            sleep 2
        done
    ) &
fi

exec "$@"
