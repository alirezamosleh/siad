<?php
// Automated CLI script to migrate Moodle Universal Cache (MUC) from File store to Redis.

define('CLI_SCRIPT', true);
define('NO_UPGRADE_CHECK', true);
define('CACHE_DISABLE_STORES', true);
define('IGNORE_COMPONENT_CACHE', true);

$moodleconfig = getenv('MOODLE_CONFIG_PATH') ?: '/var/www/html/config.php';
if (!is_readable($moodleconfig)) {
    fwrite(STDERR, "[Redis MUC] Moodle config.php not found at {$moodleconfig}\n");
    exit(1);
}

require($moodleconfig);
require_once($CFG->libdir . '/clilib.php');
require_once($CFG->dirroot . '/cache/stores/redis/lib.php');

use core_cache\config;
use core_cache\config_writer;
use core_cache\factory;
use core_cache\helper;
use core_cache\store;

[$options, $unrecognized] = cli_get_params(
    [
        'help'  => false,
        'purge' => false,
    ],
    [
        'h' => 'help',
    ]
);

if (!empty($unrecognized)) {
    cli_error('Unknown options: ' . implode(', ', $unrecognized), 2);
}

if ($options['help']) {
    echo <<<EOF
Configure Moodle Universal Cache (MUC) to use Redis instead of File cache.

Options:
-h, --help      Print out this help.
    --purge     Force purge all caches even if Redis MUC is already configured.

Example:
$ php /usr/local/bin/configure_redis_cache.php

EOF;
    exit(0);
}

if (!class_exists('Redis')) {
    cli_error('[Redis MUC] PHP Redis extension is not loaded.', 1);
}

if (empty($CFG->version)) {
    mtrace('[Redis MUC] Moodle database is not installed yet; skipping MUC configuration.');
    exit(0);
}

$host = getenv('REDIS_HOST') ?: 'redis';
$port = (int)(getenv('REDIS_PORT') ?: 6379);
$pass = getenv('REDIS_PASSWORD') ?: 'kali';
$prefix = getenv('REDIS_MUC_PREFIX') ?: 'moodle_muc_';
$server = "{$host}:{$port}";

// Verify Redis connectivity and authentication before writing MUC config.
try {
    $redis = new Redis();
    if (!$redis->connect($host, $port, 3.0)) {
        cli_error("[Redis MUC] Could not connect to Redis at {$server}.", 1);
    }
    if ($pass !== '' && !$redis->auth($pass)) {
        cli_error("[Redis MUC] Redis authentication failed at {$server}.", 1);
    }
    $redis->ping();
    $redis->close();
} catch (Throwable $e) {
    cli_error("[Redis MUC] Redis connection test failed ({$server}): " . $e->getMessage(), 1);
}

$storename = 'redis_cache';
$serializer = defined('Redis::SERIALIZER_IGBINARY') ? Redis::SERIALIZER_IGBINARY : Redis::SERIALIZER_PHP;
$serializerlabel = ($serializer === (defined('Redis::SERIALIZER_IGBINARY') ? Redis::SERIALIZER_IGBINARY : -1))
    ? 'igbinary'
    : 'php';
$desiredconfig = [
    'server'            => $server,
    'prefix'            => $prefix,
    'password'          => $pass,
    'serializer'        => $serializer,
    'compressor'        => cachestore_redis::COMPRESSOR_NONE,
    'connectiontimeout' => cachestore_redis::CONNECTION_TIMEOUT,
    'encryption'        => false,
    'cafile'            => '',
    'clustermode'       => false,
];

// Re-enable factory state after config.php bootstrap and load writer.
factory::reset();
if (!config::config_file_exists()) {
    config_writer::create_default_configuration(true);
    factory::reset();
}

$writer = config_writer::instance();
$stores = $writer->get_all_stores();

$changed = false;
$flushsessions = false;

if (!array_key_exists($storename, $stores)) {
    $writer->add_store_instance($storename, 'redis', $desiredconfig);
    mtrace("[Redis MUC] Created Redis cache store instance '{$storename}' ({$server}, prefix='{$prefix}', serializer={$serializerlabel}).");
    $changed = true;
    $flushsessions = true;
} else {
    $current = $stores[$storename]['configuration'] ?? [];
    $serializerchanged = (int)($current['serializer'] ?? Redis::SERIALIZER_PHP) !== (int)$desiredconfig['serializer'];
    $needsupdate = (
        ($current['server'] ?? '') !== $desiredconfig['server'] ||
        ($current['prefix'] ?? '') !== $desiredconfig['prefix'] ||
        ($current['password'] ?? '') !== $desiredconfig['password'] ||
        $serializerchanged ||
        (int)($current['compressor'] ?? cachestore_redis::COMPRESSOR_NONE) !== (int)$desiredconfig['compressor']
    );

    if ($needsupdate || ($stores[$storename]['plugin'] ?? '') !== 'redis') {
        $writer->edit_store_instance($storename, 'redis', $desiredconfig);
        mtrace("[Redis MUC] Updated Redis cache store instance '{$storename}' ({$server}, prefix='{$prefix}', serializer={$serializerlabel}).");
        $changed = true;
        if ($serializerchanged) {
            $flushsessions = true;
        }
    }
}

// Check current mode mappings.
$currentmappings = [
    store::MODE_APPLICATION => [],
    store::MODE_SESSION     => [],
    store::MODE_REQUEST     => [],
];
foreach ($writer->get_mode_mappings() as $mapping) {
    $mode = (int)$mapping['mode'];
    if (isset($currentmappings[$mode])) {
        $currentmappings[$mode][] = $mapping['store'];
    }
}

// NOTE: MODE_SESSION MUST be mapped to redis_cache (outside default_session)
// whenever $CFG->enable_read_only_sessions = true is enabled in Moodle.
$desiredmappings = [
    store::MODE_APPLICATION => [$storename],
    store::MODE_SESSION     => [$storename],
    store::MODE_REQUEST     => ['default_request'],
];

$defstoupdate = [];
foreach ($writer->get_definition_mappings() as $defmapping) {
    $mappedstore = $defmapping['store'] ?? '';
    if (in_array($mappedstore, ['default_application', 'default_session'], true) && !empty($defmapping['definition'])) {
        $defstoupdate[] = $defmapping['definition'];
    }
}

// Purge legacy file store while definitions are still mapped to it so orphaned files are cleaned up.
if ($currentmappings !== $desiredmappings || !empty($defstoupdate) || !empty($options['purge'])) {
    helper::purge_store('default_application', $writer);
}

if ($currentmappings !== $desiredmappings) {
    if ($currentmappings[store::MODE_SESSION] !== $desiredmappings[store::MODE_SESSION]) {
        $flushsessions = true;
    }
    $writer->set_mode_mappings($desiredmappings);
    mtrace("[Redis MUC] Updated default cache mode mappings: Application -> {$storename}, Session -> {$storename}, Request -> default_request.");
    $changed = true;
}

// Migrate any explicit per-definition mappings still pinned to default_application or default_session.
foreach ($defstoupdate as $definition) {
    $writer->set_definition_mappings($definition, [$storename]);
    mtrace("[Redis MUC] Migrated definition '{$definition}' to '{$storename}'.");
    $changed = true;
}

if ($flushsessions) {
    // Clear stale PHP sessions in REDIS_SESSION_DB that may carry legacy cachestore_session payloads
    // or a previous serializer format, preventing fatal errors under enable_read_only_sessions.
    $sessiondb = (int)(getenv('REDIS_SESSION_DB') !== false ? getenv('REDIS_SESSION_DB') : 1);
    if ($sessiondb > 0) {
        try {
            $sessredis = new Redis();
            if ($sessredis->connect($host, $port, 3.0)) {
                if ($pass === '' || $sessredis->auth($pass)) {
                    if ($sessredis->select($sessiondb)) {
                        $sessredis->flushDB();
                        mtrace("[Redis MUC] Flushed legacy PHP sessions in Redis DB {$sessiondb} after session-cache/serializer migration.");
                    }
                }
                $sessredis->close();
            }
        } catch (Throwable $e) {
            mtrace('[Redis MUC] Warning: could not flush Redis session DB: ' . $e->getMessage());
        }
    }
}

if ($changed || !empty($options['purge'])) {
    factory::reset();
    // Purge MUC stores and clean up the legacy disk cache directory ($CFG->cachedir / cachestore_file).
    purge_caches(['muc' => true, 'other' => true]);
    mtrace("[Redis MUC] Purged legacy file cache directory and refreshed MUC on Redis (serializer={$serializerlabel}).");
} else {
    mtrace("[Redis MUC] Already active on Redis ({$server}, prefix='{$prefix}', serializer={$serializerlabel}). No changes required.");
}

exit(0);
