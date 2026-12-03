import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app.config import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin_teacher', 'teacher', 'student')),
    full_name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    auth_provider TEXT NOT NULL DEFAULT 'local',
    google_uid TEXT DEFAULT NULL,
    active_session_jti TEXT DEFAULT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    head_name TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS programmes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    duration_years INTEGER NOT NULL DEFAULT 4,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS academic_terms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    is_current INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    programme_id INTEGER NOT NULL REFERENCES programmes(id) ON DELETE CASCADE,
    term_id INTEGER REFERENCES academic_terms(id) ON DELETE SET NULL,
    year_number INTEGER NOT NULL DEFAULT 1,
    name TEXT NOT NULL,
    UNIQUE (programme_id, year_number, name)
);

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 60,
    UNIQUE (class_id, name)
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    programme_id INTEGER NOT NULL REFERENCES programmes(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    credits INTEGER NOT NULL DEFAULT 3
);

CREATE TABLE IF NOT EXISTS whatsapp_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section_id INTEGER NOT NULL UNIQUE REFERENCES sections(id) ON DELETE CASCADE,
    group_name TEXT NOT NULL,
    group_id TEXT NOT NULL,
    invite_link TEXT DEFAULT '',
    webhook_url TEXT DEFAULT '',
    api_mode TEXT NOT NULL DEFAULT 'demo_local' CHECK (api_mode IN ('demo_local', 'cloud_api', 'webhook')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS teacher_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    employee_id TEXT NOT NULL UNIQUE,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    designation TEXT NOT NULL DEFAULT 'Assistant Professor'
);

CREATE TABLE IF NOT EXISTS teacher_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    term_id INTEGER REFERENCES academic_terms(id) ON DELETE SET NULL,
    UNIQUE (teacher_user_id, section_id, subject_id)
);

CREATE TABLE IF NOT EXISTS student_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    roll_number TEXT NOT NULL UNIQUE,
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    programme_id INTEGER REFERENCES programmes(id) ON DELETE SET NULL,
    class_id INTEGER REFERENCES classes(id) ON DELETE SET NULL,
    section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL,
    guardian_phone TEXT DEFAULT '',
    extra_time_pct INTEGER NOT NULL DEFAULT 0,
    reduced_proctoring INTEGER NOT NULL DEFAULT 0,
    screen_reader_mode INTEGER NOT NULL DEFAULT 0,
    retention_status TEXT NOT NULL DEFAULT 'active' CHECK (retention_status IN ('active', 'archived', 'purged_pii'))
);

CREATE TABLE IF NOT EXISTS institutional_policies (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    institution_name TEXT NOT NULL DEFAULT 'Aurelia Institute of Technology',
    default_duration_minutes INTEGER NOT NULL DEFAULT 45,
    default_per_question_seconds INTEGER NOT NULL DEFAULT 0,
    default_allow_backward_nav INTEGER NOT NULL DEFAULT 1,
    default_max_attempts INTEGER NOT NULL DEFAULT 1,
    default_score_policy TEXT NOT NULL DEFAULT 'highest' CHECK (default_score_policy IN ('highest', 'latest', 'average')),
    warning_threshold INTEGER NOT NULL DEFAULT 3,
    violation_consequence TEXT NOT NULL DEFAULT 'auto_submit' CHECK (violation_consequence IN ('auto_submit', 'flag_only', 'lock_and_flag')),
    default_result_release_mode TEXT NOT NULL DEFAULT 'manual' CHECK (default_result_release_mode IN ('immediate', 'scheduled', 'manual')),
    default_show_answer_key TEXT NOT NULL DEFAULT 'after_release' CHECK (default_show_answer_key IN ('hidden', 'after_release', 'after_window_close')),
    default_show_explanations INTEGER NOT NULL DEFAULT 1,
    global_leaderboard_enabled INTEGER NOT NULL DEFAULT 1,
    allow_admin_exports INTEGER NOT NULL DEFAULT 1,
    allow_teacher_exports INTEGER NOT NULL DEFAULT 1,
    allow_student_scorecard_pdf INTEGER NOT NULL DEFAULT 1,
    retention_days INTEGER NOT NULL DEFAULT 365,
    auto_archive_after_days INTEGER NOT NULL DEFAULT 180,
    allow_accessibility_overrides INTEGER NOT NULL DEFAULT 1,
    offline_sync_enabled INTEGER NOT NULL DEFAULT 1,
    heartbeat_interval_seconds INTEGER NOT NULL DEFAULT 6,
    require_fullscreen INTEGER NOT NULL DEFAULT 1,
    block_clipboard_shortcuts INTEGER NOT NULL DEFAULT 1,
    require_seb_or_kiosk INTEGER NOT NULL DEFAULT 0,
    single_active_session INTEGER NOT NULL DEFAULT 1,
    allowed_browser_families TEXT NOT NULL DEFAULT 'Chrome,Edge,Firefox,Safari,SafeExamBrowser',
    whatsapp_cloud_phone_id TEXT DEFAULT '',
    whatsapp_cloud_token_masked TEXT DEFAULT '',
    whatsapp_auto_publish INTEGER NOT NULL DEFAULT 1,
    whatsapp_auto_results INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    teacher_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    term_id INTEGER REFERENCES academic_terms(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'closed', 'archived')),
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    per_question_seconds INTEGER NOT NULL DEFAULT 0,
    allow_backward_nav INTEGER NOT NULL DEFAULT 1,
    shuffle_questions INTEGER NOT NULL DEFAULT 1,
    shuffle_options INTEGER NOT NULL DEFAULT 1,
    max_attempts INTEGER NOT NULL DEFAULT 1,
    score_policy TEXT NOT NULL DEFAULT 'highest' CHECK (score_policy IN ('highest', 'latest', 'average')),
    warning_threshold INTEGER NOT NULL DEFAULT 3,
    violation_consequence TEXT NOT NULL DEFAULT 'auto_submit' CHECK (violation_consequence IN ('auto_submit', 'flag_only', 'lock_and_flag')),
    result_release_mode TEXT NOT NULL DEFAULT 'manual' CHECK (result_release_mode IN ('immediate', 'scheduled', 'manual')),
    result_release_at TEXT DEFAULT NULL,
    results_released INTEGER NOT NULL DEFAULT 0,
    results_released_at TEXT DEFAULT NULL,
    show_answer_key TEXT NOT NULL DEFAULT 'after_release' CHECK (show_answer_key IN ('hidden', 'after_release', 'after_window_close')),
    show_explanations INTEGER NOT NULL DEFAULT 1,
    show_leaderboard INTEGER NOT NULL DEFAULT 1,
    require_fullscreen INTEGER NOT NULL DEFAULT 1,
    block_clipboard_shortcuts INTEGER NOT NULL DEFAULT 1,
    require_seb_or_kiosk INTEGER NOT NULL DEFAULT 0,
    offline_cache_allowed INTEGER NOT NULL DEFAULT 1,
    access_code TEXT UNIQUE,
    assessment_pin TEXT UNIQUE,
    assessment_date TEXT DEFAULT '',
    start_time TEXT DEFAULT '',
    attendance_finalized INTEGER NOT NULL DEFAULT 0,
    is_open_access INTEGER NOT NULL DEFAULT 0,
    material_ids_json TEXT DEFAULT '[]',
    total_marks REAL NOT NULL DEFAULT 0,
    pass_marks REAL NOT NULL DEFAULT 40,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL,
    question_type TEXT NOT NULL CHECK (question_type IN ('mcq', 'true_false', 'multi_select', 'short_answer', 'long_answer', 'coding')),
    difficulty TEXT NOT NULL DEFAULT 'medium' CHECK (difficulty IN ('easy', 'medium', 'hard')),
    topic TEXT DEFAULT '',
    per_question_seconds INTEGER NOT NULL DEFAULT 0,
    prompt TEXT NOT NULL,
    options_json TEXT DEFAULT '[]',
    correct_answer_json TEXT DEFAULT 'null',
    explanation TEXT DEFAULT '',
    marks REAL NOT NULL DEFAULT 1.0,
    code_language TEXT DEFAULT 'python',
    starter_code TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS assessment_accommodations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    extra_time_pct INTEGER NOT NULL DEFAULT 0,
    reduced_proctoring INTEGER NOT NULL DEFAULT 0,
    screen_reader_mode INTEGER NOT NULL DEFAULT 0,
    seb_exempt INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    UNIQUE (assessment_id, student_user_id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'submitted', 'auto_submitted', 'flagged_locked', 'graded')),
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    submitted_at TEXT DEFAULT NULL,
    expires_at TEXT NOT NULL,
    last_heartbeat_at TEXT NOT NULL DEFAULT (datetime('now')),
    current_question_index INTEGER NOT NULL DEFAULT 0,
    question_order_json TEXT NOT NULL DEFAULT '[]',
    violation_count INTEGER NOT NULL DEFAULT 0,
    is_flagged INTEGER NOT NULL DEFAULT 0,
    flag_reason TEXT DEFAULT '',
    objective_score REAL NOT NULL DEFAULT 0,
    subjective_score REAL NOT NULL DEFAULT 0,
    total_score REAL NOT NULL DEFAULT 0,
    max_score REAL NOT NULL DEFAULT 0,
    percentage REAL NOT NULL DEFAULT 0,
    grading_status TEXT NOT NULL DEFAULT 'pending' CHECK (grading_status IN ('pending', 'auto_graded', 'fully_graded')),
    offline_sync_count INTEGER NOT NULL DEFAULT 0,
    connection_status TEXT NOT NULL DEFAULT 'connected' CHECK (connection_status IN ('connected', 'disconnected')),
    last_disconnect_at TEXT DEFAULT NULL,
    last_reconnect_at TEXT DEFAULT NULL,
    device_info TEXT DEFAULT '',
    retention_status TEXT NOT NULL DEFAULT 'active' CHECK (retention_status IN ('active', 'archived', 'purged_pii')),
    UNIQUE (assessment_id, student_user_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    answer_json TEXT DEFAULT 'null',
    is_correct INTEGER DEFAULT NULL,
    marks_awarded REAL DEFAULT 0,
    teacher_feedback TEXT DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS violation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'warning' CHECK (severity IN ('info', 'warning', 'final_warning', 'critical_auto_submit')),
    metadata_json TEXT DEFAULT '{}',
    review_status TEXT NOT NULL DEFAULT 'unreviewed' CHECK (review_status IN ('unreviewed', 'confirmed', 'excused')),
    review_notes TEXT DEFAULT '',
    reviewed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS teaching_materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL,
    extracted_text TEXT NOT NULL,
    word_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assessment_attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'present' CHECK (status IN ('present', 'absent')),
    marked_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    correction_reason TEXT DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (assessment_id, student_user_id)
);

CREATE TABLE IF NOT EXISTS network_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK (event_type IN ('disconnected', 'reconnected')),
    offline_seconds INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT DEFAULT '',
    action TEXT NOT NULL,
    entity_type TEXT DEFAULT '',
    entity_id TEXT DEFAULT '',
    details TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS whatsapp_dispatches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER REFERENCES assessments(id) ON DELETE SET NULL,
    whatsapp_group_id INTEGER REFERENCES whatsapp_groups(id) ON DELETE SET NULL,
    section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('exam_published_qr', 'result_released', 'manual_reminder')),
    recipient_group_name TEXT NOT NULL,
    recipient_group_code TEXT NOT NULL,
    message_text TEXT NOT NULL,
    qr_url TEXT DEFAULT '',
    qr_image_url TEXT DEFAULT '',
    payload_json TEXT DEFAULT '{}',
    delivery_status TEXT NOT NULL DEFAULT 'delivered_demo' CHECK (delivery_status IN ('delivered_demo', 'sent_cloud_api', 'sent_webhook', 'failed')),
    provider_response TEXT DEFAULT '',
    triggered_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS roster_import_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uploaded_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE SET NULL,
    roster_type TEXT NOT NULL CHECK (roster_type IN ('student', 'teacher')),
    filename TEXT NOT NULL,
    total_rows INTEGER NOT NULL DEFAULT 0,
    inserted_rows INTEGER NOT NULL DEFAULT 0,
    error_rows INTEGER NOT NULL DEFAULT 0,
    report_json TEXT DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS retention_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    executed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    archived_attempts INTEGER NOT NULL DEFAULT 0,
    purged_attempts INTEGER NOT NULL DEFAULT 0,
    retention_days_used INTEGER NOT NULL,
    auto_archive_days_used INTEGER NOT NULL,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        # Safe additive migrations for existing DB files
        user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "auth_provider" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'local'")
        if "google_uid" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN google_uid TEXT DEFAULT NULL")

        ass_cols = {r["name"] for r in conn.execute("PRAGMA table_info(assessments)").fetchall()}
        if "assessment_pin" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN assessment_pin TEXT DEFAULT NULL")
        if "assessment_date" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN assessment_date TEXT DEFAULT ''")
        if "start_time" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN start_time TEXT DEFAULT ''")
        if "attendance_finalized" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN attendance_finalized INTEGER NOT NULL DEFAULT 0")
        if "is_open_access" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN is_open_access INTEGER NOT NULL DEFAULT 0")
        if "material_ids_json" not in ass_cols:
            conn.execute("ALTER TABLE assessments ADD COLUMN material_ids_json TEXT DEFAULT '[]'")

        att_cols = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)").fetchall()}
        if "connection_status" not in att_cols:
            conn.execute("ALTER TABLE attempts ADD COLUMN connection_status TEXT NOT NULL DEFAULT 'connected'")
        if "last_disconnect_at" not in att_cols:
            conn.execute("ALTER TABLE attempts ADD COLUMN last_disconnect_at TEXT DEFAULT NULL")
        if "last_reconnect_at" not in att_cols:
            conn.execute("ALTER TABLE attempts ADD COLUMN last_reconnect_at TEXT DEFAULT NULL")

        vl_cols = {r["name"] for r in conn.execute("PRAGMA table_info(violation_logs)").fetchall()}
        if "review_status" not in vl_cols:
            conn.execute("ALTER TABLE violation_logs ADD COLUMN review_status TEXT NOT NULL DEFAULT 'unreviewed'")
        if "review_notes" not in vl_cols:
            conn.execute("ALTER TABLE violation_logs ADD COLUMN review_notes TEXT DEFAULT ''")
        if "reviewed_by_user_id" not in vl_cols:
            conn.execute("ALTER TABLE violation_logs ADD COLUMN reviewed_by_user_id INTEGER DEFAULT NULL")

        q_sql_row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='questions'").fetchone()
        if q_sql_row and "true_false" not in (q_sql_row["sql"] or ""):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("""
                CREATE TABLE questions_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
                    order_index INTEGER NOT NULL,
                    question_type TEXT NOT NULL CHECK (question_type IN ('mcq', 'true_false', 'multi_select', 'short_answer', 'long_answer', 'coding')),
                    difficulty TEXT NOT NULL DEFAULT 'medium' CHECK (difficulty IN ('easy', 'medium', 'hard')),
                    topic TEXT DEFAULT '',
                    per_question_seconds INTEGER NOT NULL DEFAULT 0,
                    prompt TEXT NOT NULL,
                    options_json TEXT DEFAULT '[]',
                    correct_answer_json TEXT DEFAULT 'null',
                    explanation TEXT DEFAULT '',
                    marks REAL NOT NULL DEFAULT 1.0,
                    code_language TEXT DEFAULT 'python',
                    starter_code TEXT DEFAULT ''
                )
            """)
            conn.execute("""
                INSERT INTO questions_new (id, assessment_id, order_index, question_type, prompt, options_json, correct_answer_json, explanation, marks, code_language, starter_code)
                SELECT id, assessment_id, order_index, question_type, prompt, options_json, correct_answer_json, explanation, marks, code_language, starter_code FROM questions
            """)
            conn.execute("DROP TABLE questions")
            conn.execute("ALTER TABLE questions_new RENAME TO questions")
            conn.execute("PRAGMA foreign_keys = ON;")

        # Ensure singleton institutional_policies row exists
        row = conn.execute("SELECT id FROM institutional_policies WHERE id = 1").fetchone()
        if not row:
            conn.execute("INSERT INTO institutional_policies (id) VALUES (1)")
