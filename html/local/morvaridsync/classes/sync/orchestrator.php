<?php
// This file is part of Moodle - http://moodle.org/

/**
 * Sync orchestrator for Morvarid → Moodle.
 *
 * @package    local_morvaridsync
 * @copyright  2026 Sadaa
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace local_morvaridsync\sync;

defined('MOODLE_INTERNAL') || die();

use local_morvaridsync\client\morvarid_rest;

/**
 * Runs the sync pipeline with multi-tier discovery, granular filtering, and scope support.
 */
class orchestrator {

    /** @var morvarid_rest */
    protected $client;

    /** @var moodle_writer */
    protected $writer;

    /**
     * Constructor.
     */
    public function __construct(?morvarid_rest $client = null, ?moodle_writer $writer = null) {
        $this->client = $client ?? new morvarid_rest();
        $this->writer = $writer ?? new moodle_writer();
    }

    /**
     * Resolve and merge execution options.
     *
     * @param array $options
     * @return array
     */
    public function resolve_options(array $options = []): array {
        $entrymin = isset($options['entry_year_min']) && $options['entry_year_min'] !== ''
            ? (int)morvarid_rest::normalize_digits((string)$options['entry_year_min'])
            : (int)(get_config('local_morvaridsync', 'entry_year_min') ?: 0);

        $entrymax = isset($options['entry_year_max']) && $options['entry_year_max'] !== ''
            ? (int)morvarid_rest::normalize_digits((string)$options['entry_year_max'])
            : (int)(get_config('local_morvaridsync', 'entry_year_max') ?: 0);

        $filterprog = isset($options['filter_programs'])
            ? trim((string)$options['filter_programs'])
            : trim((string)get_config('local_morvaridsync', 'filter_programs'));

        $scope = !empty($options['sync_scope'])
            ? (string)$options['sync_scope']
            : (string)(get_config('local_morvaridsync', 'sync_scope') ?: 'courses_only');

        $suspendmissing = isset($options['suspend_missing_enrol'])
            ? (bool)$options['suspend_missing_enrol']
            : (bool)get_config('local_morvaridsync', 'suspend_missing_enrol');

        $term = !empty($options['term'])
            ? trim(morvarid_rest::normalize_digits((string)$options['term']))
            : trim((string)get_config('local_morvaridsync', 'activeterm'));

        return [
            'term' => $term,
            'sync_scope' => $scope,
            'entry_year_min' => $entrymin,
            'entry_year_max' => $entrymax,
            'filter_programs' => $filterprog,
            'suspend_missing_enrol' => $suspendmissing,
        ];
    }

    /**
     * Extract 4-digit Persian calendar entry year from a student code.
     * Supports 9-digit, 10-digit, and 12-digit student codes.
     *
     * @param string|null $studentcode
     * @return int|null 4-digit Persian year (e.g. 1403, 1404, 1398) or null
     */
    public static function extract_entry_year(?string $studentcode): ?int {
        if (empty($studentcode)) {
            return null;
        }
        $code = preg_replace('/\D+/', '', morvarid_rest::normalize_digits($studentcode));
        if ($code === '') {
            return null;
        }

        // 1) 4-digit prefix matching 13xx or 14xx (e.g. 140112240035, 1399...)
        if (preg_match('/^(13\d{2}|14\d{2})/', $code, $m)) {
            return (int)$m[1];
        }
        // 2) 3-digit prefix matching 4xx (e.g. 403339003 -> 1403, 404236022 -> 1404)
        if (preg_match('/^4(\d{2})/', $code, $m)) {
            return (int)('14' . $m[1]);
        }
        // 3) 3-digit prefix matching 3xx (e.g. 398... -> 1398, 399... -> 1399)
        if (preg_match('/^3(\d{2})/', $code, $m)) {
            return (int)('13' . $m[1]);
        }
        // 4) 2-digit prefix matching 8x or 9x (e.g. 9811222419 -> 1398, 99... -> 1399)
        if (preg_match('/^(8\d|9\d)/', $code, $m)) {
            return (int)('13' . $m[1]);
        }
        // 5) 2-digit prefix matching 0x or 1x or 2x (e.g. 02... -> 1402, 03... -> 1403)
        if (preg_match('/^(0\d|1\d|2\d)/', $code, $m)) {
            return (int)('14' . $m[1]);
        }

        return null;
    }

    /**
     * Check if a code matches a comma-separated filter list or range (e.g. "236, 339, 200-350").
     *
     * @param string|null $code
     * @param string|null $filterstring
     * @return bool
     */
    public static function matches_filter_codes(?string $code, ?string $filterstring): bool {
        if (empty($filterstring) || trim($filterstring) === '') {
            return true;
        }
        if (empty($code)) {
            return false;
        }

        $code = trim(morvarid_rest::normalize_digits($code));
        $parts = explode(',', $filterstring);
        foreach ($parts as $part) {
            $part = trim(morvarid_rest::normalize_digits($part));
            if ($part === '') {
                continue;
            }
            if (strpos($part, '-') !== false) {
                [$min, $max] = explode('-', $part, 2);
                $min = (int)trim($min);
                $max = (int)trim($max);
                $val = (int)$code;
                if ($val >= $min && $val <= $max) {
                    return true;
                }
            } else {
                if ($code === $part || (int)$code === (int)$part) {
                    return true;
                }
            }
        }
        return false;
    }

    /**
     * Check if a student record passes the configured filters (entry year & program).
     *
     * @param array $student
     * @param array $options
     * @return bool
     */
    public function passes_student_filters(array $student, array $options): bool {
        // 1. Entry Year Filter:
        $stdcode = (string)($student['student_code'] ?? $student['code'] ?? $student['username'] ?? '');
        $entryyear = self::extract_entry_year($stdcode);

        if ($entryyear !== null) {
            if (!empty($options['entry_year_min']) && $entryyear < $options['entry_year_min']) {
                return false;
            }
            if (!empty($options['entry_year_max']) && $entryyear > $options['entry_year_max']) {
                return false;
            }
        } else if (!empty($options['entry_year_min'])) {
            // If entry year min is strictly required and we cannot detect entry year, skip.
            return false;
        }

        // 2. Program Code Filter:
        if (!empty($options['filter_programs'])) {
            $program = (string)($student['program_code'] ?? $student['reshte'] ?? $student['c_reshte'] ?? '');
            if ($program !== '') {
                if (!self::matches_filter_codes($program, $options['filter_programs'])) {
                    return false;
                }
            } else if (strlen($stdcode) === 9 && preg_match('/^\d{3}(\d{3})\d{3}$/', $stdcode, $pm)) {
                // In 9-digit Iranian student codes (e.g. 403339003), middle 3 digits are the study code (339).
                if (!self::matches_filter_codes($pm[1], $options['filter_programs'])) {
                    return false;
                }
            }
        }

        return true;
    }

    /**
     * Check whether an offer identifier is a real Morvarid GroupCode (کد مشخصه)
     * rather than a synthetic "{course_code}-{group_no}" fallback.
     *
     * @param string|null $offerid
     * @return bool
     */
    public static function is_real_offer_id(?string $offerid): bool {
        $offerid = trim((string)$offerid);
        return $offerid !== '' && strpos($offerid, '-') === false;
    }

    /**
     * Check if a course offer record passes the configured filters.
     *
     * @param array $offer
     * @param array $options
     * @return bool
     */
    public function passes_course_filters(array $offer, array $options): bool {
        if (empty($options['filter_programs'])) {
            return true;
        }

        $candidates = [
            (string)($offer['program_code'] ?? ''),
            (string)($offer['course'] ?? ''),
            (string)($offer['course_code'] ?? ''),
            (string)($offer['reshte'] ?? ''),
            (string)($offer['depart_code'] ?? ''),
        ];

        foreach ($candidates as $cand) {
            if ($cand !== '' && self::matches_filter_codes($cand, $options['filter_programs'])) {
                return true;
            }
        }

        return false;
    }

    /**
     * Deduplicate student rows returned by WorkBookInfo2 by student_code.
     *
     * @param array $rows
     * @return array
     */
    protected function deduplicate_student_rows(array $rows): array {
        $unique = [];
        $seen = [];
        foreach ($rows as $row) {
            $stdcode = (string)($row['student_code'] ?? $row['code'] ?? $row['username'] ?? '');
            $dedupkey = $stdcode !== '' ? $stdcode : md5(json_encode($row));
            if (isset($seen[$dedupkey])) {
                continue;
            }
            $seen[$dedupkey] = true;
            $unique[] = $row;
        }
        return $unique;
    }

    /**
     * Fetch all students registered in an offered class.
     * Prioritizes querying strictly by کد مشخصه (InParam3=term, InParam4=offer_id) without LectureCode/GroupNo,
     * so students registered under equivalent LectureCodes or different curriculum charts in the same class are all included.
     *
     * @param string $term
     * @param string $offerid
     * @param string $coursecode
     * @param string $group
     * @return array
     */
    protected function fetch_offer_students(string $term, string $offerid, string $coursecode = '', string $group = ''): array {
        $rows = [];
        if (self::is_real_offer_id($offerid)) {
            $rows = $this->client->workbook_info2('', '', $term, $offerid);
        } else if ($coursecode !== '') {
            $rows = $this->client->workbook_info2($coursecode, $group !== '' ? $group : '1', $term, '');
        }

        return $this->deduplicate_student_rows($rows);
    }

    /**
     * Fetch teacher records for an offered class, prioritizing کد مشخصه (offer_id).
     *
     * @param array $offer
     * @param string $term
     * @param string $offerid
     * @param string $coursecode
     * @param string $group
     * @return array
     */
    protected function fetch_offer_teachers(array $offer, string $term, string $offerid, string $coursecode = '', string $group = ''): array {
        if (!empty($offer['_teachers']) && is_array($offer['_teachers'])) {
            return $offer['_teachers'];
        }

        $teachercode = (string)($offer['teacher_code'] ?? $offer['teach_code'] ?? $offer['username'] ?? '');
        if ($teachercode !== '' || !empty($offer['firstname'])) {
            return [$offer];
        }

        $teachers = [];
        if (self::is_real_offer_id($offerid)) {
            $teachers = $this->client->offer_teach('', '', $term, $offerid);
        }
        if (empty($teachers) && $coursecode !== '') {
            $teachers = $this->client->offer_teach($coursecode, $group !== '' ? $group : '1', $term, '');
        }

        return $teachers;
    }

    /**
     * Find existing Moodle courses belonging to the given term (by idnumber or MV-{term}-{offerid} shortname)
     * and map them to their extracted offer_id (کد مشخصه).
     *
     * @param string $term
     * @return array List of ['course' => \stdClass, 'offer_id' => string]
     */
    protected function get_existing_term_courses(string $term): array {
        global $DB;

        $prefix = (string)(get_config('local_morvaridsync', 'course_idnumber_prefix') ?: 'mv-');
        $idpat = $prefix . $term . '-%';
        $shortpat = 'MV-' . $term . '-%';

        $select = $DB->sql_like('idnumber', ':idpat', false) . ' OR ' . $DB->sql_like('shortname', ':shortpat', false);
        $courses = $DB->get_records_select('course', $select, [
            'idpat' => $idpat,
            'shortpat' => $shortpat,
        ]);

        $result = [];
        foreach ($courses as $course) {
            $offerid = '';
            $idnum = trim((string)$course->idnumber);
            $sname = trim((string)$course->shortname);

            if ($idnum !== '' && stripos($idnum, $prefix . $term . '-') === 0) {
                $offerid = substr($idnum, strlen($prefix . $term . '-'));
            } else if ($sname !== '' && stripos($sname, 'MV-' . $term . '-') === 0) {
                $offerid = substr($sname, strlen('MV-' . $term . '-'));
            }

            $offerid = trim($offerid);
            if ($offerid !== '') {
                $result[] = [
                    'course' => $course,
                    'offer_id' => $offerid,
                ];
            }
        }

        return $result;
    }

    /**
     * Check whether an existing Moodle course passes program filters using stored mapping metadata if present.
     *
     * @param string $offerid
     * @param array $options
     * @return bool
     */
    protected function existing_course_passes_filters(string $offerid, array $options): bool {
        global $DB;

        if (empty($options['filter_programs'])) {
            return true;
        }

        $rec = $DB->get_record('local_morvaridsync_map', [
            'entitytype' => mapper::TYPE_COURSE,
            'externalid' => $offerid,
        ]);
        if (!$rec || empty($rec->payload)) {
            return false;
        }

        $payload = json_decode((string)$rec->payload, true);
        if (!is_array($payload)) {
            return false;
        }

        // Only filter out if payload actually contains program/course metadata to check against.
        $hasmeta = !empty($payload['program_code']) || !empty($payload['course']) || !empty($payload['reshte']) || !empty($payload['depart_code']);
        if (!$hasmeta) {
            return true;
        }

        return $this->passes_course_filters($payload, $options);
    }

    /**
     * Execute sync pipeline.
     *
     * @param int|null $userid Who triggered (null = cron)
     * @param array $options Execution options overrides
     * @return \stdClass Log record
     */
    public function run(?int $userid = null, array $options = []): \stdClass {
        global $DB;

        $opts = $this->resolve_options($options);

        $log = (object)[
            'timestart' => time(),
            'timeend' => null,
            'status' => 'running',
            'termcode' => null,
            'createdcount' => 0,
            'updatedcount' => 0,
            'enrolledcount' => 0,
            'errorcount' => 0,
            'message' => '',
            'userid' => $userid,
        ];
        $log->id = $DB->insert_record('local_morvaridsync_log', $log);

        try {
            if (!$this->client->is_configured()) {
                throw new \moodle_exception('error_notconfigured', 'local_morvaridsync');
            }

            $term = $this->resolve_term($opts);
            $log->termcode = $term;
            $DB->update_record('local_morvaridsync_log', $log);

            $scope = $opts['sync_scope'];
            $summaryparts = [];

            // Add filter info to summary:
            $filterinfo = [];
            if (!empty($opts['entry_year_min']) || !empty($opts['entry_year_max'])) {
                $filterinfo[] = 'سال ورود: ' . ($opts['entry_year_min'] ?: 'همه') . ' تا ' . ($opts['entry_year_max'] ?: 'همه');
            }
            if (!empty($opts['filter_programs'])) {
                $filterinfo[] = 'رشته: ' . $opts['filter_programs'];
            }
            if (!empty($filterinfo)) {
                $summaryparts[] = '[' . implode(' | ', $filterinfo) . ']';
            }

            // --- Scope Branching (Separated & Isolated Operations) ---

            // 1. Suspend Only (سینک تعلیق‌ها):
            if ($scope === 'suspend_only') {
                $suspmsg = $this->sync_suspensions_only($term, $opts);
                $summaryparts[] = $suspmsg;

            // 2. Courses Only (سینک درس‌ها):
            } else if ($scope === 'courses_only') {
                $rootcatid = $this->writer->ensure_category('مروارید / ' . $term, 'mv-term-' . $term, 0);
                mapper::set(mapper::TYPE_TERM, $term, $rootcatid, $term);
                $facultymap = $this->discover_faculties($term, $rootcatid);
                $offers = $this->discover_offers($term, $facultymap, $opts);

                $coursesynced = 0;
                foreach ($offers as $offer) {
                    try {
                        $facext = (string)($offer['_faculty_ext'] ?? $offer['hoffman_code'] ?? $offer['faculty_code'] ?? '');
                        $catid = (isset($facultymap[$facext])) ? $facultymap[$facext]['categoryid'] : $rootcatid;
                        $this->writer->ensure_course($offer, $catid, $term);
                        $coursesynced++;
                    } catch (\Throwable $e) {
                        $this->writer->stats->errors++;
                        $this->writer->stats->messages[] = 'Course error: ' . $e->getMessage();
                    }
                }
                $summaryparts[] = "سینک درس‌ها: تعداد {$coursesynced} درس و دسته‌بندی ایجاد یا به‌روزرسانی شد (بدون دریافت اطلاعات کاربران).";

            // 3. Teachers Only (سینک اساتید متناسب با درس‌ها):
            } else if ($scope === 'teachers_only') {
                $rootcatid = $this->writer->ensure_category('مروارید / ' . $term, 'mv-term-' . $term, 0);
                $facultymap = $this->discover_faculties($term, $rootcatid);
                $offers = $this->discover_offers($term, $facultymap, $opts);

                $teachersynced = 0;
                $coursescount = 0;
                $processedoffers = [];
                $processedcourseids = [];

                foreach ($offers as $offer) {
                    try {
                        $facext = (string)($offer['_faculty_ext'] ?? $offer['hoffman_code'] ?? $offer['faculty_code'] ?? '');
                        $catid = (isset($facultymap[$facext])) ? $facultymap[$facext]['categoryid'] : $rootcatid;
                        $courseid = $this->writer->ensure_course($offer, $catid, $term);
                        $coursescount++;

                        $coursecode = (string)($offer['course_code'] ?? $offer['lecture'] ?? $offer['offered_course_code'] ?? '');
                        $group = (string)($offer['group_no'] ?? '');
                        $offerid = (string)($offer['offer_id'] ?? $offer['group_code'] ?? '');

                        if ($offerid !== '') {
                            $processedoffers[$offerid] = true;
                        }
                        $processedcourseids[(int)$courseid] = true;

                        $teachers = $this->fetch_offer_teachers($offer, $term, $offerid, $coursecode, $group);
                        foreach ($teachers as $teacher) {
                            $tuserid = $this->writer->ensure_user($teacher, 'teacher', $term);
                            if ($tuserid) {
                                $this->writer->enrol($courseid, $tuserid, 'editingteacher');
                                $teachersynced++;
                            }
                        }
                    } catch (\Throwable $e) {
                        $this->writer->stats->errors++;
                        $this->writer->stats->messages[] = 'Teacher sync error: ' . $e->getMessage();
                    }
                }

                // Also sync teachers by کد مشخصه for any already-created Moodle courses of this term not in $offers.
                foreach ($this->get_existing_term_courses($term) as $existing) {
                    $ecourse = $existing['course'];
                    $eofferid = $existing['offer_id'];
                    if (isset($processedcourseids[(int)$ecourse->id]) || isset($processedoffers[$eofferid])) {
                        continue;
                    }
                    if (!self::is_real_offer_id($eofferid) || !$this->existing_course_passes_filters($eofferid, $opts)) {
                        continue;
                    }
                    try {
                        $coursescount++;
                        $teachers = $this->fetch_offer_teachers([], $term, $eofferid);
                        foreach ($teachers as $teacher) {
                            $tuserid = $this->writer->ensure_user($teacher, 'teacher', $term);
                            if ($tuserid) {
                                $this->writer->enrol((int)$ecourse->id, $tuserid, 'editingteacher');
                                $teachersynced++;
                            }
                        }
                    } catch (\Throwable $e) {
                        $this->writer->stats->errors++;
                        $this->writer->stats->messages[] = "Teacher sync error ({$eofferid}): " . $e->getMessage();
                    }
                }

                $summaryparts[] = "سینک اساتید: تعداد {$teachersynced} اتصال استاد به {$coursescount} درس انجام شد (بدون دریافت دانشجویان).";

            // 4. Students Only (سینک کاربران/دانشجویان متناسب با درس‌ها بر اساس کد مشخصه):
            } else if ($scope === 'students_only' || $scope === 'enrolments_only') {
                $rootcatid = $this->writer->ensure_category('مروارید / ' . $term, 'mv-term-' . $term, 0);
                $facultymap = $this->discover_faculties($term, $rootcatid);
                $offers = $this->discover_offers($term, $facultymap, $opts);

                $studentsynced = 0;
                $coursescount = 0;
                $syncedcoursestudents = [];
                $processedoffers = [];
                $processedcourseids = [];
                $coursetargets = [];

                foreach ($offers as $offer) {
                    try {
                        $facext = (string)($offer['_faculty_ext'] ?? $offer['hoffman_code'] ?? $offer['faculty_code'] ?? '');
                        $catid = (isset($facultymap[$facext])) ? $facultymap[$facext]['categoryid'] : $rootcatid;
                        $courseid = (int)$this->writer->ensure_course($offer, $catid, $term);

                        $coursecode = (string)($offer['course_code'] ?? $offer['lecture'] ?? $offer['offered_course_code'] ?? '');
                        $group = (string)($offer['group_no'] ?? '');
                        $offerid = (string)($offer['offer_id'] ?? $offer['group_code'] ?? '');

                        if ($offerid !== '') {
                            $processedoffers[$offerid] = true;
                        }
                        $processedcourseids[$courseid] = true;

                        $coursetargets[$courseid] = [
                            'courseid' => $courseid,
                            'offer_id' => $offerid,
                            'course_code' => $coursecode,
                            'group_no' => $group,
                        ];
                    } catch (\Throwable $e) {
                        $this->writer->stats->errors++;
                        $this->writer->stats->messages[] = 'Course prepare error: ' . $e->getMessage();
                    }
                }

                // Include any already-created Moodle courses for this term (e.g. MV-14042-4056 / MV-14051-4253)
                // even if they were not returned in OfferGroup/OfferTeach discovery.
                foreach ($this->get_existing_term_courses($term) as $existing) {
                    $ecourse = $existing['course'];
                    $eofferid = $existing['offer_id'];
                    $ecourseid = (int)$ecourse->id;

                    if (isset($processedcourseids[$ecourseid]) || isset($processedoffers[$eofferid])) {
                        continue;
                    }
                    if (!self::is_real_offer_id($eofferid) || !$this->existing_course_passes_filters($eofferid, $opts)) {
                        continue;
                    }

                    $processedcourseids[$ecourseid] = true;
                    $processedoffers[$eofferid] = true;
                    $coursetargets[$ecourseid] = [
                        'courseid' => $ecourseid,
                        'offer_id' => $eofferid,
                        'course_code' => '',
                        'group_no' => '',
                    ];
                }

                $coursescount = count($coursetargets);

                // Batch-fetch WorkBookInfo2 concurrently by کد مشخصه (InParam3=term, InParam4=offer_id)
                // to avoid sequential HTTP timeouts on large terms (350+ courses).
                $realofferids = [];
                foreach ($coursetargets as $target) {
                    if (self::is_real_offer_id($target['offer_id'])) {
                        $realofferids[$target['offer_id']] = $target['offer_id'];
                    }
                }
                $batchrosters = !empty($realofferids)
                    ? $this->client->workbook_info2_batch($term, array_values($realofferids), 10)
                    : [];

                foreach ($coursetargets as $courseid => $target) {
                    $offerid = $target['offer_id'];
                    $coursecode = $target['course_code'];
                    $group = $target['group_no'];

                    try {
                        $students = null;
                        if (self::is_real_offer_id($offerid) && isset($batchrosters[$offerid])) {
                            if ($batchrosters[$offerid]['ok']) {
                                $students = $this->deduplicate_student_rows($batchrosters[$offerid]['rows']);
                            } else {
                                // Single retry if concurrent request experienced a transient hiccup.
                                $students = $this->fetch_offer_students($term, $offerid, $coursecode, $group);
                            }
                        } else {
                            $students = $this->fetch_offer_students($term, $offerid, $coursecode, $group);
                        }

                        // Only mark course as eligible for suspension check AFTER its Morvarid roster succeeded.
                        $syncedcoursestudents[$courseid] = [];

                        foreach ($students as $student) {
                            if (!$this->passes_student_filters($student, $opts)) {
                                // Student IS actively registered in Morvarid for this offer, just excluded from
                                // this filtered sync (e.g. entry_year_min=1404). Keep their existing Moodle ID
                                // in the expected roster so suspend_missing_enrolments NEVER suspends them!
                                if ($opts['suspend_missing_enrol']) {
                                    $existinguid = $this->writer->resolve_existing_user_id($student, 'student');
                                    if ($existinguid) {
                                        $syncedcoursestudents[$courseid][] = (int)$existinguid;
                                    }
                                }
                                continue;
                            }
                            $userid = $this->writer->ensure_user($student, 'student', $term);
                            if ($userid) {
                                $this->writer->enrol($courseid, $userid, 'student');
                                $syncedcoursestudents[$courseid][] = (int)$userid;
                                $studentsynced++;
                            }
                        }
                    } catch (\Throwable $e) {
                        $this->writer->stats->errors++;
                        $this->writer->stats->messages[] = "Student sync error ({$offerid}): " . $e->getMessage();
                    }
                }

                // If suspend missing enrolments is checked
                if ($opts['suspend_missing_enrol'] && !empty($syncedcoursestudents)) {
                    $suscount = $this->suspend_missing_enrolments($term, $syncedcoursestudents);
                    if ($suscount > 0) {
                        $summaryparts[] = "تعداد {$suscount} ثبت‌نام ناموجود در مروارید تعلیق شدند.";
                    }
                }

                $summaryparts[] = "سینک دانشجویان: تعداد {$studentsynced} ثبت‌نام دانشجو در {$coursescount} درس بر اساس کد مشخصه انجام شد (بدون دخالت در اساتید).";

            // Fallback:
            } else {
                $summaryparts[] = "دامنه همگام‌سازی نامعتبر است: " . s($scope);
            }

            if (!empty($this->writer->stats->messages)) {
                $summaryparts[] = implode(' | ', array_slice($this->writer->stats->messages, 0, 10));
            }

            $log->status = 'success';
            $log->message = implode(' ', $summaryparts);

        } catch (\Throwable $e) {
            $log->status = 'error';
            $log->message = $e->getMessage();
            $this->writer->stats->errors++;
        }

        $log->timeend = time();
        $log->createdcount = $this->writer->stats->created;
        $log->updatedcount = $this->writer->stats->updated;
        $log->enrolledcount = $this->writer->stats->enrolled;
        $log->errorcount = $this->writer->stats->errors;
        $DB->update_record('local_morvaridsync_log', $log);

        return $log;
    }

    /**
     * Resolve which term to sync.
     *
     * @param array $options
     * @return string
     * @throws \moodle_exception
     */
    protected function resolve_term(array $options = []): string {
        $term = $options['term'] ?? '';
        if ($term !== '') {
            return $term;
        }

        $configured = trim((string)get_config('local_morvaridsync', 'activeterm'));
        if ($configured !== '') {
            return $configured;
        }

        if (!get_config('local_morvaridsync', 'use_latest_term')) {
            throw new \moodle_exception('error_noterm', 'local_morvaridsync');
        }

        $terms = [];
        try {
            $terms = $this->client->term_list();
        } catch (\Throwable $e) {
            $this->writer->stats->messages[] = 'TermList API error: ' . $e->getMessage();
        }

        if ($terms) {
            usort($terms, static function ($a, $b) {
                $ca = (string)($a['term_code'] ?? $a['codeterm'] ?? $a['c_term'] ?? '');
                $cb = (string)($b['term_code'] ?? $b['codeterm'] ?? $b['c_term'] ?? '');
                return strcmp($cb, $ca);
            });

            $best = (string)($terms[0]['term_code'] ?? $terms[0]['codeterm'] ?? $terms[0]['c_term'] ?? '');
            if ($best !== '') {
                return $best;
            }
        }

        throw new \moodle_exception('error_noterm', 'local_morvaridsync');
    }

    /**
     * Discover faculties and build category mapping.
     *
     * @param string $term
     * @param int $rootcatid
     * @return array
     */
    protected function discover_faculties(string $term, int $rootcatid): array {
        $facultymap = [];
        $faculties = [];

        try {
            $faculties = $this->client->department_info($term);
        } catch (\Throwable $e) {
            $this->writer->stats->messages[] = 'DepratInfo error: ' . $e->getMessage();
        }

        if (!$faculties) {
            try {
                $faculties = $this->client->faculty_list();
            } catch (\Throwable $e2) {
                $this->writer->stats->messages[] = 'FacultyList fallback error: ' . $e2->getMessage();
            }
        }

        foreach ($faculties as $fac) {
            $code = (string)($fac['faculty_code'] ?? $fac['c_daneshkade'] ?? $fac['depart_code'] ?? $fac['departcode'] ?? '');
            $hoffman = (string)($fac['hoffman_code'] ?? $fac['departhafman'] ?? $fac['depart_hafman'] ?? $code);
            $name = (string)($fac['faculty_name'] ?? $fac['departname'] ?? $fac['depart_name'] ?? $fac['title'] ?? ($code !== '' ? 'دانشکده ' . $code : ''));

            if ($code === '' && $hoffman === '') {
                continue;
            }
            $ext = $hoffman !== '' ? $hoffman : $code;
            $catname = $name !== '' ? $name : ('دانشکده ' . $ext);
            $catid = $this->writer->ensure_category($catname, 'mv-fac-' . $ext, $rootcatid);
            mapper::set(mapper::TYPE_FACULTY, $ext, $catid, $term, $fac);
            $facultymap[$ext] = [
                'categoryid' => $catid,
                'faculty_code' => $code,
                'hoffman_code' => $hoffman,
                'name' => $catname,
            ];
            if ($code !== '' && $code !== $ext) {
                $facultymap[$code] = $facultymap[$ext];
            }
        }

        if (empty($facultymap)) {
            $defaultcatid = $this->writer->ensure_category('عمومی / دروس ارائه شده', 'mv-fac-general', $rootcatid);
            $facultymap['general'] = [
                'categoryid' => $defaultcatid,
                'faculty_code' => '',
                'hoffman_code' => '',
                'name' => 'عمومی / دروس ارائه شده',
            ];
        }

        return $facultymap;
    }

    /**
     * Discover offer groups for a term prioritizing real کد مشخصه (GroupCode / offer_id)
     * and apply course filters.
     * Tier 1: Stu_Lms_Rest_OfferGroup (bulk term query first, then per-program if required)
     * Tier 2: Stu_Lms_Rest_OfferTeach (enriches teacher assignments & adds any extra GroupCode offers)
     *
     * @param string $term
     * @param array $facultymap
     * @param array $options
     * @return array
     */
    protected function discover_offers(string $term, array $facultymap, array $options = []): array {
        $offersmap = [];
        $bycoursegroup = [];

        $ingestoffer = function (array $row, string $defaultfacext = '', string $defaultprog = '') use ($term, $options, &$offersmap, &$bycoursegroup): void {
            if ($defaultprog !== '' && empty($row['program_code'])) {
                $row['program_code'] = $defaultprog;
            }
            if ($defaultfacext !== '' && empty($row['_faculty_ext'])) {
                $row['_faculty_ext'] = $defaultfacext;
            }
            if (!$this->passes_course_filters($row, $options)) {
                return;
            }

            $offerid = trim((string)($row['offer_id'] ?? $row['group_code'] ?? ''));
            $coursecode = trim((string)($row['course_code'] ?? $row['lecture'] ?? $row['offered_course_code'] ?? ''));
            $group = trim((string)($row['group_no'] ?? ''));
            $coursename = trim((string)($row['course_name'] ?? $row['lect_name'] ?? $row['title'] ?? ''));

            if ($offerid === '' && $coursecode === '') {
                return;
            }
            if ($offerid === '') {
                $offerid = $coursecode . '-' . ($group !== '' ? $group : '1');
            }

            $key = "{$offerid}|{$term}";
            if (isset($offersmap[$key])) {
                // Enrich missing fields if a subsequent cross-listed row has fuller metadata.
                if (empty($offersmap[$key]['course_name']) && $coursename !== '') {
                    $offersmap[$key]['course_name'] = $coursename;
                }
                if (empty($offersmap[$key]['group_no']) && $group !== '') {
                    $offersmap[$key]['group_no'] = $group;
                }
                if (empty($offersmap[$key]['course_code']) && $coursecode !== '') {
                    $offersmap[$key]['course_code'] = $coursecode;
                }
                return;
            }

            $row['offer_id'] = $offerid;
            $row['course_code'] = $coursecode;
            $row['group_no'] = $group;
            if ($coursename !== '') {
                $row['course_name'] = $coursename;
            }

            $offersmap[$key] = $row;
            if ($coursecode !== '') {
                $cgkey = $coursecode . '|' . ($group !== '' ? $group : '1');
                $bycoursegroup[$cgkey][] = $key;
            }
        };

        // --- Tier 1: Stu_Lms_Rest_OfferGroup (authoritative source of GroupCode / کد مشخصه) ---
        $bulkoffers = [];
        try {
            $bulkoffers = $this->client->offer_group('', $term);
        } catch (\Throwable $e) {
            $bulkoffers = [];
        }

        if (!empty($bulkoffers)) {
            foreach ($bulkoffers as $row) {
                $facext = (string)($row['hoffman_code'] ?? $row['faculty_code'] ?? '');
                $ingestoffer($row, $facext);
            }
        } else {
            $allprograms = [];
            $facrequests = [];
            $facextbyhoffman = [];
            foreach ($facultymap as $ext => $fac) {
                $hoffman = $fac['hoffman_code'] !== '' ? $fac['hoffman_code'] : $ext;
                if ($hoffman !== '' && $hoffman !== 'general' && !isset($facrequests[$hoffman])) {
                    $facrequests[$hoffman] = [
                        'method' => 'Stu_Lms_Rest_CourseInfo',
                        'params' => [$hoffman],
                        'omit_empty' => true,
                    ];
                    $facextbyhoffman[$hoffman] = $ext;
                }
            }

            if (!empty($facrequests)) {
                $facresults = $this->client->call_batch($facrequests, 10);
                foreach ($facresults as $hoffman => $res) {
                    if ($res['ok'] && !empty($res['rows'])) {
                        $ext = $facextbyhoffman[$hoffman] ?? (string)$hoffman;
                        foreach ($res['rows'] as $p) {
                            $p['_faculty_ext'] = $ext;
                            $allprograms[] = $p;
                        }
                    }
                }
            }

            if (empty($allprograms)) {
                try {
                    $studylist = $this->client->course_study_list();
                    foreach ($studylist as $p) {
                        $p['_faculty_ext'] = (string)($p['hoffman_code'] ?? 'general');
                        $allprograms[] = $p;
                    }
                } catch (\Throwable $e) {}
            }

            $progrequests = [];
            $progmeta = [];
            foreach ($allprograms as $idx => $program) {
                $programcode = trim((string)($program['program_code'] ?? ''));
                if ($programcode === '') {
                    continue;
                }
                if (!empty($options['filter_programs']) && !self::matches_filter_codes($programcode, $options['filter_programs'])) {
                    continue;
                }
                $facext = (string)($program['_faculty_ext'] ?? 'general');
                $fac = $facultymap[$facext] ?? reset($facultymap);
                $facultycode = (string)($fac['faculty_code'] ?? '');

                $params = [$programcode, $term];
                if ($facultycode !== '') {
                    $params = [$programcode, $term, '', '', $facultycode];
                }
                $rkey = $idx . ':' . $programcode;
                $progrequests[$rkey] = [
                    'method' => 'Stu_Lms_Rest_OfferGroup',
                    'params' => $params,
                    'omit_empty' => true,
                ];
                $progmeta[$rkey] = ['facext' => $facext, 'programcode' => $programcode];
            }

            if (!empty($progrequests)) {
                $progresults = $this->client->call_batch($progrequests, 10);
                foreach ($progresults as $rkey => $res) {
                    if ($res['ok'] && !empty($res['rows'])) {
                        $meta = $progmeta[$rkey];
                        foreach ($res['rows'] as $row) {
                            $ingestoffer($row, $meta['facext'], $meta['programcode']);
                        }
                    }
                }
            }
        }

        // --- Tier 2: Stu_Lms_Rest_OfferTeach (attach teachers & discover any remaining GroupCode offers) ---
        $hasrealoffers = false;
        foreach ($offersmap as $existingoffer) {
            if (self::is_real_offer_id((string)($existingoffer['offer_id'] ?? ''))) {
                $hasrealoffers = true;
                break;
            }
        }

        try {
            $teachoffers = $this->client->offer_teach('', '', $term, '');
            $fallbackteachrows = [];

            foreach ($teachoffers as $row) {
                $offerid = trim((string)($row['offer_id'] ?? $row['group_code'] ?? ''));
                $coursecode = trim((string)($row['course_code'] ?? $row['lecture'] ?? $row['offered_course_code'] ?? ''));
                $group = trim((string)($row['group_no'] ?? ''));
                $teachercode = trim((string)($row['teacher_code'] ?? $row['teach_code'] ?? $row['username'] ?? ''));
                $hasteacher = ($teachercode !== '' || !empty($row['firstname']));

                if (self::is_real_offer_id($offerid)) {
                    $key = "{$offerid}|{$term}";
                    if (!isset($offersmap[$key])) {
                        $ingestoffer($row);
                    }
                    if (isset($offersmap[$key]) && $hasteacher) {
                        $offersmap[$key]['_teachers'][] = $row;
                    }
                    $hasrealoffers = true;
                } else {
                    // OfferTeach row did not include GroupCode (کد مشخصه).
                    // Try matching teacher to an already-discovered OfferGroup course by course_code + group_no.
                    $cgkey = $coursecode . '|' . ($group !== '' ? $group : '1');
                    if ($coursecode !== '' && isset($bycoursegroup[$cgkey]) && count($bycoursegroup[$cgkey]) === 1) {
                        $targetkey = $bycoursegroup[$cgkey][0];
                        if ($hasteacher) {
                            $offersmap[$targetkey]['_teachers'][] = $row;
                        }
                    } else {
                        $fallbackteachrows[] = $row;
                    }
                }
            }

            // Only use synthetic "{course_code}-{group_no}" offers from OfferTeach if NO real GroupCode offers exist at all.
            if (!$hasrealoffers && empty($offersmap)) {
                foreach ($fallbackteachrows as $row) {
                    $ingestoffer($row);
                    $coursecode = trim((string)($row['course_code'] ?? $row['lecture'] ?? $row['offered_course_code'] ?? ''));
                    $group = trim((string)($row['group_no'] ?? ''));
                    $synid = $coursecode . '-' . ($group !== '' ? $group : '1');
                    $key = "{$synid}|{$term}";
                    $teachercode = trim((string)($row['teacher_code'] ?? $row['teach_code'] ?? $row['username'] ?? ''));
                    if (isset($offersmap[$key]) && ($teachercode !== '' || !empty($row['firstname']))) {
                        $offersmap[$key]['_teachers'][] = $row;
                    }
                }
            }
        } catch (\Throwable $e) {
            if (empty($offersmap)) {
                $this->writer->stats->messages[] = 'OfferTeach discovery error: ' . $e->getMessage();
            }
        }

        return array_values($offersmap);
    }

    /**
     * Direct sync of professors and students, respecting filters.
     *
     * @param string $term
     * @param array $facultymap
     * @param int $rootcatid
     * @param array $options
     * @return string Status summary
     */
    protected function direct_sync_users_and_workbooks(string $term, array $facultymap, int $rootcatid, array $options = []): string {
        $syncedteachers = 0;
        $syncedstudents = 0;

        // 1. Direct Professor Sync:
        $professors = [];
        try {
            $professors = $this->client->teacher_info($term);
        } catch (\Throwable $e) {
            try {
                $professors = $this->client->professor_list();
            } catch (\Throwable $e2) {
                $this->writer->stats->messages[] = 'Direct professor sync error: ' . $e2->getMessage();
            }
        }

        foreach ($professors as $prof) {
            try {
                $userid = $this->writer->ensure_user($prof, 'teacher', $term);
                if ($userid) {
                    $syncedteachers++;
                }
            } catch (\Throwable $e) {
                $this->writer->stats->errors++;
            }
        }

        // 2. Direct Student Sync:
        $students = [];
        try {
            $students = $this->client->student_info($term);
        } catch (\Throwable $e) {
            try {
                $students = $this->client->students_person_info();
            } catch (\Throwable $e2) {
                $this->writer->stats->messages[] = 'Direct student sync error: ' . $e2->getMessage();
            }
        }

        foreach ($students as $student) {
            if (!$this->passes_student_filters($student, $options)) {
                continue;
            }
            try {
                $stduserid = $this->writer->ensure_user($student, 'student', $term);
                if ($stduserid) {
                    $syncedstudents++;
                }
            } catch (\Throwable $e) {
                $this->writer->stats->errors++;
            }
        }

        return "همگام‌سازی مستقیم: {$syncedteachers} استاد، {$syncedstudents} دانشجو.";
    }

    /**
     * Sync one offer: course + teachers + students.
     *
     * @param array $offer
     * @param string $term
     * @param array $facultymap
     * @param int $rootcatid
     * @param array $options
     * @param array $syncedstudents Course ID => array of enrolled student user IDs
     */
    protected function sync_offer(array $offer, string $term, array $facultymap, int $rootcatid, array $options, array &$syncedstudents): void {
        $facext = (string)($offer['_faculty_ext'] ?? $offer['hoffman_code'] ?? $offer['faculty_code'] ?? $offer['daneshkadeh'] ?? '');
        $categoryid = $rootcatid;
        if ($facext !== '' && isset($facultymap[$facext])) {
            $categoryid = $facultymap[$facext]['categoryid'];
        } else if (!empty($facultymap)) {
            $categoryid = reset($facultymap)['categoryid'];
        }

        $courseid = $this->writer->ensure_course($offer, $categoryid, $term);
        if (!isset($syncedstudents[$courseid])) {
            $syncedstudents[$courseid] = [];
        }

        $coursecode = (string)($offer['course_code'] ?? $offer['lecture'] ?? $offer['offered_course_code'] ?? '');
        $group = (string)($offer['group_no'] ?? '');
        $offerid = (string)($offer['offer_id'] ?? $offer['group_code'] ?? '');

        // Teacher: sync by کد مشخصه (offer_id) or embedded OfferTeach metadata.
        try {
            $teachers = $this->fetch_offer_teachers($offer, $term, $offerid, $coursecode, $group);
            foreach ($teachers as $teacher) {
                $userid = $this->writer->ensure_user($teacher, 'teacher', $term);
                if ($userid) {
                    $this->writer->enrol($courseid, $userid, 'editingteacher');
                }
            }
        } catch (\Throwable $e) {
            $this->writer->stats->messages[] = "OfferTeach {$offerid}: " . $e->getMessage();
        }

        // Students: Call WorkBookInfo2 strictly by کد مشخصه (offer_id) when available.
        try {
            $students = $this->fetch_offer_students($term, $offerid, $coursecode, $group);
            foreach ($students as $student) {
                if (!$this->passes_student_filters($student, $options)) {
                    continue;
                }
                $userid = $this->writer->ensure_user($student, 'student', $term);
                if ($userid) {
                    $this->writer->enrol($courseid, $userid, 'student');
                    $syncedstudents[$courseid][] = (int)$userid;
                }
            }
        } catch (\Throwable $e) {
            $this->writer->stats->messages[] = "WorkBookInfo2 {$offerid}: " . $e->getMessage();
        }
    }

    /**
     * Suspend enrolments in Moodle that were not present in Morvarid active roster during sync.
     *
     * @param string $term
     * @param array $syncedcoursestudents Course ID => array of active student user IDs
     * @return int Number of suspended enrolments
     */
    protected function suspend_missing_enrolments(string $term, array $syncedcoursestudents): int {
        global $DB;

        $suspendedcount = 0;
        foreach ($syncedcoursestudents as $courseid => $expecteduserids) {
            $expectedmap = array_fill_keys($expecteduserids, true);
            $currentactiveids = $this->writer->get_active_enrolled_user_ids($courseid);

            foreach ($currentactiveids as $curid) {
                // If user is enrolled as student and NOT in expected roster, suspend them!
                if (!isset($expectedmap[$curid])) {
                    if ($this->writer->suspend_enrol($courseid, $curid)) {
                        $suspendedcount++;
                    }
                }
            }
        }

        return $suspendedcount;
    }

    /**
     * Dedicated execution for scope 'suspend_only'.
     * Inspects all term courses in Moodle, fetches workbook info from Morvarid, and suspends missing students.
     *
     * @param string $term
     * @param array $options
     * @return string Summary message
     */
    protected function sync_suspensions_only(string $term, array $options): string {
        $existingcourses = $this->get_existing_term_courses($term);
        if (!$existingcourses) {
            return 'حالت فقط تعلیق: هیچ درسی برای ترم ' . $term . ' در مودل یافت نشد.';
        }

        $totalchecked = 0;
        $totalsuspended = 0;
        $targetcourses = [];
        $offerids = [];

        foreach ($existingcourses as $item) {
            $course = $item['course'];
            $offerid = $item['offer_id'];
            if (!self::is_real_offer_id($offerid)) {
                continue;
            }
            $totalchecked++;

            $activeinmoodle = $this->writer->get_active_enrolled_user_ids((int)$course->id);
            if (empty($activeinmoodle)) {
                continue;
            }

            $targetcourses[] = [
                'courseid' => (int)$course->id,
                'offer_id' => $offerid,
                'activeids' => $activeinmoodle,
            ];
            $offerids[$offerid] = $offerid;
        }

        if (!empty($targetcourses)) {
            $batchrosters = $this->client->workbook_info2_batch($term, array_values($offerids), 10);

            foreach ($targetcourses as $tcourse) {
                $courseid = $tcourse['courseid'];
                $offerid = $tcourse['offer_id'];
                $activeinmoodle = $tcourse['activeids'];

                $morvaridstudents = null;
                if (isset($batchrosters[$offerid]) && $batchrosters[$offerid]['ok']) {
                    $morvaridstudents = $this->deduplicate_student_rows($batchrosters[$offerid]['rows']);
                } else {
                    try {
                        $morvaridstudents = $this->fetch_offer_students($term, $offerid);
                    } catch (\Throwable $e) {
                        continue;
                    }
                }

                // Every student present in Morvarid's WorkBookInfo2 roster is active in Morvarid
                // (never suspend someone just because entry_year_min/filter_programs was filled on the form).
                $expecteduserids = [];
                foreach ($morvaridstudents as $std) {
                    $moodleid = $this->writer->resolve_existing_user_id($std, 'student');
                    if ($moodleid) {
                        $expecteduserids[$moodleid] = true;
                    }
                }

                foreach ($activeinmoodle as $curuserid) {
                    if (!isset($expecteduserids[$curuserid])) {
                        if ($this->writer->suspend_enrol($courseid, $curuserid)) {
                            $totalsuspended++;
                        }
                    }
                }
            }
        }

        return "حالت فقط تعلیق: بررسی {$totalchecked} درس برای ترم {$term} انجام شد. تعداد {$totalsuspended} ثبت‌نام تعلیق گردید.";
    }
}
