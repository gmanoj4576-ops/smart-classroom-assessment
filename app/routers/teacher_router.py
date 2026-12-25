from email.parser import BytesParser
from email.policy import default as email_default_policy
import json
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.auth import require_role
from app.config import APP_BASE_URL
from app.database import db_session
from app.schemas import (
    AccommodationUpsert,
    AIGenerateRequest,
    AssessmentCreate,
    AttemptGradeRequest,
    AttendanceSaveRequest,
    TextMaterialCreate,
    ViolationReviewRequest,
)
from app.services.ai_question_service import generate_questions_from_material, parse_imported_questions
from app.services.export_service import build_csv_bytes, build_pdf_summary_bytes, build_xlsx_bytes
from app.services.material_parser import _extract_docx_text, extract_material_text
from app.services.mongo_service import restore_tables_from_mongodb, sync_tables_to_mongodb
from app.services.whatsapp_service import dispatch_whatsapp_event

router = APIRouter(prefix="/api/teacher", tags=["Teacher"])
teacher_only = require_role("teacher")


def _generate_unique_pin(conn) -> str:
    for _ in range(20):
        pin = f"{secrets.randbelow(900000) + 100000}"
        if not conn.execute("SELECT id FROM assessments WHERE assessment_pin = ?", (pin,)).fetchone():
            return pin
    return f"{secrets.randbelow(900000) + 100000}"


def _log_teacher_activity(conn, user: dict, action: str, entity_type: str, entity_id: str, details: str) -> None:
    conn.execute(
        """
        INSERT INTO activity_logs (actor_user_id, actor_role, action, entity_type, entity_id, details)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user["id"], user["role"], action, entity_type, str(entity_id), details),
    )


def _assert_teacher_owns_assessment(conn, teacher_id: int, assessment_id: int) -> dict:
    row = conn.execute(
        """
        SELECT a.*, sub.code AS subject_code, sub.name AS subject_name,
               sec.name AS section_name, c.name AS class_name, p.code AS programme_code
        FROM assessments a
        JOIN subjects sub ON sub.id = a.subject_id
        JOIN sections sec ON sec.id = a.section_id
        JOIN classes c ON c.id = sec.class_id
        JOIN programmes p ON p.id = c.programme_id
        WHERE a.id = ? AND a.teacher_user_id = ?
        """,
        (assessment_id, teacher_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Assessment not found or not assigned to you")
    return dict(row)


@router.get("/dashboard")
def get_teacher_dashboard(current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["users", "teacher_profiles", "teacher_assignments", "student_profiles", "assessments", "attempts", "subjects", "sections", "classes"])
    with db_session() as conn:
        assignments = conn.execute(
            "SELECT DISTINCT section_id, subject_id FROM teacher_assignments WHERE teacher_user_id = ?",
            (current_user["id"],),
        ).fetchall()
        section_ids = sorted({r["section_id"] for r in assignments})
        subject_ids = sorted({r["subject_id"] for r in assignments})
        total_students = 0
        if section_ids:
            ph = ",".join("?" * len(section_ids))
            total_students = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM student_profiles WHERE section_id IN ({ph})",
                section_ids,
            ).fetchone()["cnt"]

        assessments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.id, a.title, a.status, a.window_start, a.window_end, a.results_released,
                       sub.code AS subject_code, sec.name AS section_name, c.name AS class_name
                FROM assessments a
                JOIN subjects sub ON sub.id = a.subject_id
                JOIN sections sec ON sec.id = a.section_id
                JOIN classes c ON c.id = sec.class_id
                WHERE a.teacher_user_id = ?
                ORDER BY a.created_at DESC
                """,
                (current_user["id"],),
            ).fetchall()
        ]
        now_iso = datetime.now(timezone.utc).isoformat()
        upcoming = sum(1 for a in assessments if a["status"] == "published" and a["window_start"] > now_iso)
        active = sum(1 for a in assessments if a["status"] == "published" and a["window_start"] <= now_iso <= a["window_end"])
        completed = sum(1 for a in assessments if a["results_released"] or a["status"] in ("closed", "archived"))

        recent_results = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.id, a.title, sub.code AS subject_code, sec.name AS section_name,
                       COUNT(att.id) AS attempt_count,
                       ROUND(AVG(att.percentage), 1) AS avg_percentage,
                       MAX(att.percentage) AS max_percentage,
                       MIN(att.percentage) AS min_percentage
                FROM assessments a
                JOIN subjects sub ON sub.id = a.subject_id
                JOIN sections sec ON sec.id = a.section_id
                LEFT JOIN attempts att ON att.assessment_id = a.id AND att.status != 'in_progress'
                WHERE a.teacher_user_id = ? AND a.results_released = 1
                GROUP BY a.id
                ORDER BY a.results_released_at DESC
                LIMIT 5
                """,
                (current_user["id"],),
            ).fetchall()
        ]
        return {
            "assigned_classes_count": len(section_ids),
            "assigned_subjects_count": len(subject_ids),
            "total_students": total_students,
            "upcoming_assessments": upcoming,
            "active_assessments": active,
            "completed_assessments": completed,
            "recent_results": recent_results,
        }


@router.get("/assignments")
def get_teacher_assignments(current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["users", "teacher_assignments", "student_profiles", "academic_terms", "sections", "subjects", "classes", "programmes", "whatsapp_groups"])
    with db_session() as conn:
        assignments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ta.*, sub.code AS subject_code, sub.name AS subject_name, sub.credits,
                       sec.id AS section_id, sec.name AS section_name,
                       c.id AS class_id, c.name AS class_name, c.year_number,
                       p.id AS programme_id, p.code AS programme_code, p.name AS programme_name,
                       d.id AS department_id, d.code AS department_code, d.name AS department_name,
                       wg.group_name AS whatsapp_group_name, wg.group_id AS whatsapp_group_id,
                       wg.api_mode AS whatsapp_api_mode
                FROM teacher_assignments ta
                JOIN subjects sub ON sub.id = ta.subject_id
                JOIN sections sec ON sec.id = ta.section_id
                JOIN classes c ON c.id = sec.class_id
                JOIN programmes p ON p.id = c.programme_id
                JOIN departments d ON d.id = p.department_id
                LEFT JOIN whatsapp_groups wg ON wg.section_id = sec.id
                WHERE ta.teacher_user_id = ?
                ORDER BY p.code, c.year_number, sec.name, sub.code
                """,
                (current_user["id"],),
            ).fetchall()
        ]

        section_ids = sorted({a["section_id"] for a in assignments})
        students = []
        if section_ids:
            placeholders = ",".join("?" * len(section_ids))
            students = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT u.id AS user_id, u.full_name, u.email, u.phone, u.is_active,
                           sp.roll_number, sp.section_id, sp.extra_time_pct,
                           sp.reduced_proctoring, sp.screen_reader_mode
                    FROM student_profiles sp
                    JOIN users u ON u.id = sp.user_id
                    WHERE sp.section_id IN ({placeholders})
                    ORDER BY sp.roll_number
                    """,
                    section_ids,
                ).fetchall()
            ]
        policy = conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone()
        all_sections = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sec.id AS section_id, sec.name AS section_name, c.id AS class_id, c.name AS class_name,
                       p.code AS programme_code, c.term_id
                FROM sections sec
                JOIN classes c ON c.id = sec.class_id
                JOIN programmes p ON p.id = c.programme_id
                ORDER BY p.code, c.year_number, sec.name
                """
            ).fetchall()
        ]
        all_subjects = [
            dict(r)
            for r in conn.execute("SELECT id AS subject_id, code AS subject_code, name AS subject_name, class_id FROM subjects ORDER BY code").fetchall()
        ]
        return {
            "assignments": assignments,
            "all_sections": all_sections,
            "all_subjects": all_subjects,
            "students": students,
            "policy_defaults": dict(policy) if policy else {},
        }


@router.get("/students")
def search_assigned_students(
    q: str = Query(""),
    section_id: Optional[int] = Query(None),
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        sec_rows = conn.execute(
            "SELECT DISTINCT section_id FROM teacher_assignments WHERE teacher_user_id = ?",
            (current_user["id"],),
        ).fetchall()
        allowed_secs = [r["section_id"] for r in sec_rows]
        if not allowed_secs:
            return {"students": []}
        target_secs = [section_id] if (section_id and section_id in allowed_secs) else allowed_secs
        ph = ",".join("?" * len(target_secs))
        params = list(target_secs)
        where_extra = ""
        if q.strip():
            like = f"%{q.strip().lower()}%"
            where_extra = "AND (LOWER(u.full_name) LIKE ? OR LOWER(sp.roll_number) LIKE ? OR LOWER(u.email) LIKE ?)"
            params.extend([like, like, like])
        rows = conn.execute(
            f"""
            SELECT u.id AS user_id, u.full_name, u.email, u.phone, u.is_active,
                   sp.roll_number, sp.section_id, sec.name AS section_name, c.name AS class_name,
                   sp.extra_time_pct, sp.reduced_proctoring, sp.screen_reader_mode
            FROM student_profiles sp
            JOIN users u ON u.id = sp.user_id
            JOIN sections sec ON sec.id = sp.section_id
            JOIN classes c ON c.id = sec.class_id
            WHERE sp.section_id IN ({ph}) {where_extra}
            ORDER BY sp.roll_number
            """,
            params,
        ).fetchall()
        return {"students": [dict(r) for r in rows]}


# --- Teaching Materials & AI Question Generation ---

@router.get("/materials")
def list_materials(current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["teaching_materials"])
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT tm.*, sub.code AS subject_code, sub.name AS subject_name
            FROM teaching_materials tm
            LEFT JOIN subjects sub ON sub.id = tm.subject_id
            WHERE tm.teacher_user_id = ?
            ORDER BY tm.created_at DESC, tm.id DESC
            """,
            (current_user["id"],),
        ).fetchall()
        return {"materials": [dict(r) for r in rows]}


@router.post("/materials/text")
def create_text_material(payload: TextMaterialCreate, current_user: dict = Depends(teacher_only)):
    cleaned = " ".join(payload.content.split())
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO teaching_materials (teacher_user_id, subject_id, title, filename, file_type, extracted_text, word_count)
            VALUES (?, ?, ?, ?, 'notes', ?, ?)
            """,
            (current_user["id"], payload.subject_id, payload.title.strip(), "lecture_notes.txt", cleaned, len(cleaned.split())),
        )
        row = conn.execute("SELECT * FROM teaching_materials WHERE id = ?", (cur.lastrowid,)).fetchone()
        res = dict(row)
    sync_tables_to_mongodb(["teaching_materials"])
    return {"material": res}


@router.post("/materials/upload")
async def upload_teaching_material(request: Request, current_user: dict = Depends(teacher_only)):
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise HTTPException(status_code=400, detail="Expected multipart/form-data upload.")
    raw_body = await request.body()
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header_bytes + raw_body)
    title = ""
    subject_id = None
    filename = "material.txt"
    file_bytes = b""
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        pfile = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if name == "title":
            title = payload.decode("utf-8", errors="ignore").strip()
        elif name == "subject_id":
            try:
                subject_id = int(payload.decode("utf-8", errors="ignore").strip())
            except Exception:
                subject_id = None
        elif name == "file" or pfile:
            filename = pfile or filename
            file_bytes = payload
    if not file_bytes:
        raise HTTPException(status_code=400, detail="No material file provided.")
    try:
        ftype, extracted = extract_material_text(filename, file_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    mat_title = title or filename
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO teaching_materials (teacher_user_id, subject_id, title, filename, file_type, extracted_text, word_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (current_user["id"], subject_id, mat_title, filename, ftype, extracted, len(extracted.split())),
        )
        row = conn.execute("SELECT * FROM teaching_materials WHERE id = ?", (cur.lastrowid,)).fetchone()
        res = dict(row)
    sync_tables_to_mongodb(["teaching_materials"])
    return {"material": res}


@router.delete("/materials/{material_id}")
def delete_material(material_id: int, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        cur = conn.execute("DELETE FROM teaching_materials WHERE id = ? AND teacher_user_id = ?", (material_id, current_user["id"]))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Material not found")
    sync_tables_to_mongodb(["teaching_materials"])
    return {"ok": True}


@router.post("/ai/generate-questions")
def ai_generate_questions(payload: AIGenerateRequest, current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["teaching_materials"])
    texts = []
    if payload.material_ids:
        with db_session() as conn:
            ph = ",".join("?" * len(payload.material_ids))
            rows = conn.execute(
                f"SELECT extracted_text FROM teaching_materials WHERE id IN ({ph}) AND teacher_user_id = ?",
                [*payload.material_ids, current_user["id"]],
            ).fetchall()
            texts.extend(r["extracted_text"] for r in rows)
    if payload.raw_notes.strip():
        texts.append(payload.raw_notes.strip())

    combined = "\n".join(texts).strip()
    if len(combined) < 20:
        raise HTTPException(status_code=400, detail="Select at least one uploaded teaching material or paste lecture notes before generating AI questions.")

    try:
        result = generate_questions_from_material(
            source_text=combined,
            topic=payload.topic,
            num_questions=payload.num_questions,
            difficulty=payload.difficulty,
            question_types=payload.question_types,
            marks_per_question=payload.marks_per_question,
            per_question_seconds=payload.per_question_seconds,
            ai_provider=payload.ai_provider,
            api_key=payload.api_key,
        )
        deleted_count = 0
        if payload.material_ids:
            with db_session() as conn:
                ph = ",".join("?" * len(payload.material_ids))
                cur = conn.execute(
                    f"DELETE FROM teaching_materials WHERE id IN ({ph}) AND teacher_user_id = ?",
                    [*payload.material_ids, current_user["id"]],
                )
                deleted_count = cur.rowcount
            sync_tables_to_mongodb(["teaching_materials"])
        return {
            **result,
            "deleted_materials": deleted_count,
            "approval_required": True,
            "notice": "Draft questions generated from uploaded material (source file auto-deleted). Review & publish.",
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/import-text")
async def ai_import_questions_text(request: Request, current_user: dict = Depends(teacher_only)):
    body = await request.json()
    raw_text = str(body.get("raw_text", ""))
    marks = float(body.get("marks_per_question", 2.0) or 2.0)
    per_q_sec = int(body.get("per_question_seconds", 45) or 45)
    topic = str(body.get("topic", "") or "")
    try:
        questions = parse_imported_questions(raw_text, marks_per_question=marks, per_question_seconds=per_q_sec, topic=topic)
        return {"engine": "chatgpt_gemini_import", "questions": questions, "count": len(questions)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/import-file")
async def ai_import_questions_file(request: Request, current_user: dict = Depends(teacher_only)):
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise HTTPException(status_code=400, detail="Expected multipart/form-data upload.")
    raw_body = await request.body()
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header_bytes + raw_body)
    filename = "questions.txt"
    file_bytes = b""
    marks = 2.0
    topic = ""
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        pfile = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if name == "marks_per_question":
            try:
                marks = float(payload.decode("utf-8", errors="ignore").strip())
            except Exception:
                pass
        elif name == "topic":
            topic = payload.decode("utf-8", errors="ignore").strip()
        elif name == "file" or pfile:
            filename = pfile or filename
            file_bytes = payload
    if not file_bytes:
        raise HTTPException(status_code=400, detail="No questions file provided.")
    lower = filename.lower()
    if lower.endswith((".txt", ".json", ".md")):
        raw_text = file_bytes.decode("utf-8", errors="replace")
    elif lower.endswith(".docx"):
        try:
            raw_text = _extract_docx_text(file_bytes)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read DOCX file: {exc}")
    else:
        try:
            _, raw_text = extract_material_text(filename, file_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    try:
        questions = parse_imported_questions(raw_text, marks_per_question=marks, per_question_seconds=45, topic=topic)
        return {"engine": "chatgpt_gemini_file_import", "questions": questions, "count": len(questions)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --- Assessments CRUD & Publish ---

@router.get("/assessments")
def list_teacher_assessments(current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["assessments", "questions", "assessment_attendance", "attempts"])
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT a.*, sub.code AS subject_code, sub.name AS subject_name,
                   sec.name AS section_name, c.name AS class_name, p.code AS programme_code,
                   wg.group_name AS whatsapp_group_name,
                   (SELECT COUNT(*) FROM questions q WHERE q.assessment_id = a.id) AS question_count,
                   (SELECT COUNT(*) FROM attempts att WHERE att.assessment_id = a.id) AS attempt_count,
                   (SELECT COUNT(*) FROM attempts att WHERE att.assessment_id = a.id AND att.is_flagged = 1) AS flagged_count,
                   (SELECT COUNT(*) FROM assessment_attendance aa WHERE aa.assessment_id = a.id AND aa.status = 'present') AS present_count
            FROM assessments a
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN sections sec ON sec.id = a.section_id
            JOIN classes c ON c.id = sec.class_id
            JOIN programmes p ON p.id = c.programme_id
            LEFT JOIN whatsapp_groups wg ON wg.section_id = a.section_id
            WHERE a.teacher_user_id = ?
            ORDER BY a.created_at DESC, a.id DESC
            """,
            (current_user["id"],),
        ).fetchall()
        return {"assessments": [dict(r) for r in rows]}


@router.post("/assessments")
def create_assessment(payload: AssessmentCreate, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        assigned = conn.execute(
            """
            SELECT id FROM teacher_assignments
            WHERE teacher_user_id = ? AND section_id = ? AND subject_id = ?
            """,
            (current_user["id"], payload.section_id, payload.subject_id),
        ).fetchone()
        is_open = 1 if (payload.is_open_access or not assigned) else 0

        total_marks = sum(q.marks for q in payload.questions)
        access_code = f"EX-{secrets.token_hex(3).upper()}"
        pin = _generate_unique_pin(conn)
        cur = conn.execute(
            """
            INSERT INTO assessments (
                title, description, teacher_user_id, subject_id, section_id, term_id,
                status, window_start, window_end, duration_minutes, per_question_seconds,
                allow_backward_nav, shuffle_questions, shuffle_options, max_attempts,
                score_policy, warning_threshold, violation_consequence, result_release_mode,
                result_release_at, show_answer_key, show_explanations, show_leaderboard,
                require_fullscreen, block_clipboard_shortcuts, require_seb_or_kiosk,
                offline_cache_allowed, access_code, assessment_pin, assessment_date, start_time,
                is_open_access, material_ids_json, total_marks, pass_marks
            ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.title.strip(),
                payload.description.strip(),
                current_user["id"],
                payload.subject_id,
                payload.section_id,
                payload.term_id,
                payload.window_start,
                payload.window_end,
                payload.duration_minutes,
                payload.per_question_seconds,
                1 if payload.allow_backward_nav else 0,
                1 if payload.shuffle_questions else 0,
                1 if payload.shuffle_options else 0,
                payload.max_attempts,
                payload.score_policy,
                payload.warning_threshold,
                payload.violation_consequence,
                payload.result_release_mode,
                payload.result_release_at,
                payload.show_answer_key,
                1 if payload.show_explanations else 0,
                1 if payload.show_leaderboard else 0,
                1 if payload.require_fullscreen else 0,
                1 if payload.block_clipboard_shortcuts else 0,
                1 if payload.require_seb_or_kiosk else 0,
                1 if payload.offline_cache_allowed else 0,
                access_code,
                pin,
                payload.assessment_date,
                payload.start_time,
                is_open,
                json.dumps(payload.material_ids),
                total_marks,
                payload.pass_marks,
            ),
        )
        assessment_id = cur.lastrowid
        for idx, q in enumerate(payload.questions):
            opts = ["True", "False"] if q.question_type == "true_false" and not q.options else q.options
            conn.execute(
                """
                INSERT INTO questions (
                    assessment_id, order_index, question_type, difficulty, topic, per_question_seconds,
                    prompt, options_json, correct_answer_json, explanation, marks, code_language, starter_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment_id,
                    idx,
                    q.question_type,
                    q.difficulty,
                    q.topic.strip(),
                    q.per_question_seconds,
                    q.prompt.strip(),
                    json.dumps(opts),
                    json.dumps(q.correct_answer),
                    q.explanation.strip(),
                    q.marks,
                    q.code_language,
                    q.starter_code,
                ),
            )
        _log_teacher_activity(conn, current_user, "CREATE_ASSESSMENT", "assessment", str(assessment_id), f"Created draft '{payload.title}'")
        row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        res = dict(row)
    sync_tables_to_mongodb(["assessments", "questions", "activity_logs"])
    return res


@router.put("/assessments/{assessment_id}")
def update_draft_assessment(assessment_id: int, payload: AssessmentCreate, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        existing = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        if existing["status"] == "published":
            att_count = conn.execute("SELECT COUNT(*) AS c FROM attempts WHERE assessment_id = ?", (assessment_id,)).fetchone()["c"]
            if att_count > 0:
                raise HTTPException(status_code=400, detail="Cannot replace questions after students have started attempts.")
        total_marks = sum(q.marks for q in payload.questions)
        conn.execute(
            """
            UPDATE assessments SET
                title = ?, description = ?, window_start = ?, window_end = ?,
                duration_minutes = ?, per_question_seconds = ?, allow_backward_nav = ?,
                shuffle_questions = ?, shuffle_options = ?, max_attempts = ?, score_policy = ?,
                warning_threshold = ?, violation_consequence = ?, result_release_mode = ?,
                show_answer_key = ?, show_explanations = ?, show_leaderboard = ?,
                require_fullscreen = ?, block_clipboard_shortcuts = ?, require_seb_or_kiosk = ?,
                offline_cache_allowed = ?, assessment_date = ?, start_time = ?,
                material_ids_json = ?, total_marks = ?, pass_marks = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.title.strip(), payload.description.strip(), payload.window_start, payload.window_end,
                payload.duration_minutes, payload.per_question_seconds, 1 if payload.allow_backward_nav else 0,
                1 if payload.shuffle_questions else 0, 1 if payload.shuffle_options else 0, payload.max_attempts,
                payload.score_policy, payload.warning_threshold, payload.violation_consequence,
                payload.result_release_mode, payload.show_answer_key, 1 if payload.show_explanations else 0,
                1 if payload.show_leaderboard else 0, 1 if payload.require_fullscreen else 0,
                1 if payload.block_clipboard_shortcuts else 0, 1 if payload.require_seb_or_kiosk else 0,
                1 if payload.offline_cache_allowed else 0, payload.assessment_date, payload.start_time,
                json.dumps(payload.material_ids), total_marks, payload.pass_marks, assessment_id,
            ),
        )
        conn.execute("DELETE FROM questions WHERE assessment_id = ?", (assessment_id,))
        for idx, q in enumerate(payload.questions):
            opts = ["True", "False"] if q.question_type == "true_false" and not q.options else q.options
            conn.execute(
                """
                INSERT INTO questions (
                    assessment_id, order_index, question_type, difficulty, topic, per_question_seconds,
                    prompt, options_json, correct_answer_json, explanation, marks, code_language, starter_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment_id, idx, q.question_type, q.difficulty, q.topic.strip(), q.per_question_seconds,
                    q.prompt.strip(), json.dumps(opts), json.dumps(q.correct_answer), q.explanation.strip(),
                    q.marks, q.code_language, q.starter_code,
                ),
            )
        return dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone())


@router.delete("/assessments/{assessment_id}")
def delete_assessment(assessment_id: int, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        conn.execute("DELETE FROM assessments WHERE id = ?", (assessment_id,))
        _log_teacher_activity(conn, current_user, "DELETE_ASSESSMENT", "assessment", str(assessment_id), f"Deleted assessment #{assessment_id}")
    sync_tables_to_mongodb(["assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "whatsapp_dispatches"])
    return {"ok": True}


@router.get("/assessments/{assessment_id}")
def get_assessment_detail(assessment_id: int, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        questions = [
            {
                **dict(q),
                "options": json.loads(q["options_json"] or "[]"),
                "correct_answer": json.loads(q["correct_answer_json"] or "null"),
            }
            for q in conn.execute(
                "SELECT * FROM questions WHERE assessment_id = ? ORDER BY order_index",
                (assessment_id,),
            ).fetchall()
        ]
        accommodations = [
            dict(r)
            for r in conn.execute(
                """
                SELECT aa.*, u.full_name AS student_name, sp.roll_number
                FROM assessment_accommodations aa
                JOIN users u ON u.id = aa.student_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE aa.assessment_id = ?
                """,
                (assessment_id,),
            ).fetchall()
        ]
        dispatches = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM whatsapp_dispatches WHERE assessment_id = ? ORDER BY created_at DESC, id DESC",
                (assessment_id,),
            ).fetchall()
        ]
        return {
            "assessment": assessment,
            "questions": questions,
            "accommodations": accommodations,
            "dispatches": dispatches,
        }


@router.post("/assessments/{assessment_id}/accommodations")
def upsert_accommodation(
    assessment_id: int,
    payload: AccommodationUpsert,
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        policy = conn.execute("SELECT allow_accessibility_overrides FROM institutional_policies WHERE id = 1").fetchone()
        if policy and not policy["allow_accessibility_overrides"]:
            raise HTTPException(status_code=403, detail="Accessibility overrides are disabled by institutional policy.")
        conn.execute(
            """
            INSERT INTO assessment_accommodations (
                assessment_id, student_user_id, extra_time_pct, reduced_proctoring,
                screen_reader_mode, seb_exempt, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(assessment_id, student_user_id) DO UPDATE SET
                extra_time_pct = excluded.extra_time_pct,
                reduced_proctoring = excluded.reduced_proctoring,
                screen_reader_mode = excluded.screen_reader_mode,
                seb_exempt = excluded.seb_exempt,
                notes = excluded.notes
            """,
            (
                assessment_id,
                payload.student_user_id,
                payload.extra_time_pct,
                1 if payload.reduced_proctoring else 0,
                1 if payload.screen_reader_mode else 0,
                1 if payload.seb_exempt else 0,
                payload.notes.strip(),
            ),
        )
        return {"ok": True}


@router.post("/assessments/{assessment_id}/publish")
def publish_assessment(
    assessment_id: int,
    request: Request,
    auto_share_whatsapp: bool = Query(True),
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        access_code = assessment["access_code"] or f"EX-{secrets.token_hex(3).upper()}"
        pin = assessment.get("assessment_pin") or _generate_unique_pin(conn)
        conn.execute(
            """
            UPDATE assessments
            SET status = 'published', access_code = ?, assessment_pin = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (access_code, pin, assessment_id),
        )
        _log_teacher_activity(conn, current_user, "PUBLISH_ASSESSMENT", "assessment", str(assessment_id), f"Published '{assessment['title']}' (PIN: {pin}, Code: {access_code})")
        policy = conn.execute("SELECT whatsapp_auto_publish FROM institutional_policies WHERE id = 1").fetchone()
        should_dispatch = auto_share_whatsapp and (policy["whatsapp_auto_publish"] if policy else True)

    base_url = str(request.base_url).rstrip("/") if request else APP_BASE_URL
    dispatch = None
    if should_dispatch:
        dispatch = dispatch_whatsapp_event(assessment_id, "exam_published_qr", current_user["id"], base_url=base_url)

    with db_session() as conn:
        updated = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone())
    sync_tables_to_mongodb(["assessments", "questions", "whatsapp_dispatches"])
    return {
        "assessment": updated,
        "assessment_pin": updated["assessment_pin"],
        "join_url": f"{base_url}/?join={updated['access_code']}",
        "qr_svg_url": f"/api/assessments/{assessment_id}/qr.svg",
        "qr_png_url": f"/api/assessments/{assessment_id}/qr.png",
        "whatsapp_dispatch": dispatch,
    }


# --- Per-Assessment Attendance Management ---

@router.get("/assessments/{assessment_id}/attendance")
def get_assessment_attendance(assessment_id: int, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        roster = [
            dict(r)
            for r in conn.execute(
                """
                SELECT u.id AS student_user_id, u.full_name, u.email, u.is_active,
                       sp.roll_number,
                       COALESCE(aa.status, 'unmarked') AS attendance_status,
                       COALESCE(aa.correction_reason, '') AS correction_reason,
                       aa.updated_at AS marked_at
                FROM student_profiles sp
                JOIN users u ON u.id = sp.user_id
                LEFT JOIN assessment_attendance aa
                    ON aa.student_user_id = u.id AND aa.assessment_id = ?
                WHERE sp.section_id = ?
                ORDER BY sp.roll_number
                """,
                (assessment_id, assessment["section_id"]),
            ).fetchall()
        ]
        return {
            "assessment": assessment,
            "attendance_finalized": bool(assessment.get("attendance_finalized")),
            "roster": roster,
        }


@router.post("/assessments/{assessment_id}/attendance")
def save_assessment_attendance(
    assessment_id: int,
    payload: AttendanceSaveRequest,
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        attempts_started = conn.execute("SELECT COUNT(*) AS cnt FROM attempts WHERE assessment_id = ?", (assessment_id,)).fetchone()["cnt"]
        already_finalized = bool(assessment.get("attendance_finalized"))

        if (already_finalized or attempts_started > 0) and not payload.correction_reason.strip():
            raise HTTPException(
                status_code=400,
                detail="Attendance is already finalized or exam has begun. A correction_reason is required for authorized changes.",
            )

        for item in payload.records:
            conn.execute(
                """
                INSERT INTO assessment_attendance (assessment_id, student_user_id, status, marked_by_user_id, correction_reason, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(assessment_id, student_user_id) DO UPDATE SET
                    status = excluded.status,
                    marked_by_user_id = excluded.marked_by_user_id,
                    correction_reason = excluded.correction_reason,
                    updated_at = datetime('now')
                """,
                (assessment_id, item.student_user_id, item.status, current_user["id"], payload.correction_reason.strip()),
            )

        if payload.finalize:
            conn.execute("UPDATE assessments SET attendance_finalized = 1, updated_at = datetime('now') WHERE id = ?", (assessment_id,))

        action_name = "ATTENDANCE_CORRECTION" if (already_finalized or attempts_started > 0) else "FINALIZE_ATTENDANCE"
        present_cnt = sum(1 for r in payload.records if r.status == "present")
        absent_cnt = sum(1 for r in payload.records if r.status == "absent")
        _log_teacher_activity(
            conn,
            current_user,
            action_name,
            "assessment",
            str(assessment_id),
            f"Present: {present_cnt}, Absent: {absent_cnt}. Reason: {payload.correction_reason or 'Initial marking'}",
        )
    sync_tables_to_mongodb(["assessments", "assessment_attendance", "activity_logs"])
    return {"ok": True, "attendance_finalized": payload.finalize or already_finalized, "present": present_cnt, "absent": absent_cnt}


# --- Live Monitoring, Network Interruptions & Fair Violation Review ---

@router.get("/assessments/{assessment_id}/monitor")
def monitor_assessment(assessment_id: int, current_user: dict = Depends(teacher_only)):
    restore_tables_from_mongodb(["assessments", "assessment_attendance", "attempts", "attempt_answers", "violation_logs", "network_events", "student_profiles", "users"])
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        roster = [
            dict(r)
            for r in conn.execute(
                """
                SELECT u.id AS student_user_id, u.full_name AS student_name, u.email, sp.roll_number,
                       COALESCE(aa.status, 'unmarked') AS attendance_status
                FROM student_profiles sp
                JOIN users u ON u.id = sp.user_id
                LEFT JOIN assessment_attendance aa ON aa.student_user_id = u.id AND aa.assessment_id = ?
                WHERE sp.section_id = ?
                ORDER BY sp.roll_number
                """,
                (assessment_id, assessment["section_id"]),
            ).fetchall()
        ]
        attempts = [
            dict(r)
            for r in conn.execute(
                """
                SELECT att.*, u.full_name AS student_name, u.email, sp.roll_number
                FROM attempts att
                JOIN users u ON u.id = att.student_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE att.assessment_id = ?
                ORDER BY att.started_at DESC
                """,
                (assessment_id,),
            ).fetchall()
        ]
        violations = [
            dict(r)
            for r in conn.execute(
                """
                SELECT vl.*, u.full_name AS student_name, sp.roll_number
                FROM violation_logs vl
                JOIN users u ON u.id = vl.student_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE vl.assessment_id = ?
                ORDER BY vl.created_at DESC, vl.id DESC
                """,
                (assessment_id,),
            ).fetchall()
        ]
        network_events = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ne.*, u.full_name AS student_name, sp.roll_number
                FROM network_events ne
                JOIN users u ON u.id = ne.student_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE ne.assessment_id = ?
                ORDER BY ne.created_at DESC, ne.id DESC
                LIMIT 100
                """,
                (assessment_id,),
            ).fetchall()
        ]

        q_count = conn.execute("SELECT COUNT(*) AS c FROM questions WHERE assessment_id = ?", (assessment_id,)).fetchone()["c"]
        latest_by_student = {}
        for att in attempts:
            if att["student_user_id"] not in latest_by_student:
                latest_by_student[att["student_user_id"]] = att

        student_progress = []
        joined_count = 0
        attending_count = 0
        submitted_count = 0
        disconnected_count = 0
        present_count = 0
        absent_count = 0

        for stu in roster:
            att_status = stu["attendance_status"]
            if att_status == "present":
                present_count += 1
            elif att_status == "absent":
                absent_count += 1

            att = latest_by_student.get(stu["student_user_id"])
            if att:
                joined_count += 1
                if att["status"] == "in_progress":
                    if att.get("connection_status") == "disconnected":
                        disconnected_count += 1
                    else:
                        attending_count += 1
                else:
                    submitted_count += 1

            student_progress.append({
                **stu,
                "attempt_id": att["id"] if att else None,
                "attempt_status": att["status"] if att else "not_joined",
                "connection_status": att.get("connection_status", "connected") if att else "offline",
                "current_question": (att["current_question_index"] + 1) if att else 0,
                "total_questions": q_count,
                "violation_count": att["violation_count"] if att else 0,
                "percentage": att["percentage"] if att else None,
                "last_heartbeat_at": att["last_heartbeat_at"] if att else None,
            })

        not_joined_count = max(0, present_count - joined_count) if present_count else max(0, len(roster) - joined_count)

        # Report summary metrics (highest, lowest, avg, pass/fail)
        completed_scores = [a["percentage"] for a in attempts if a["status"] != "in_progress"]
        report_summary = {
            "appeared_count": len(completed_scores),
            "avg_percentage": round(sum(completed_scores) / len(completed_scores), 1) if completed_scores else 0,
            "highest_percentage": round(max(completed_scores), 1) if completed_scores else 0,
            "lowest_percentage": round(min(completed_scores), 1) if completed_scores else 0,
            "pass_count": sum(1 for s in completed_scores if s >= assessment["pass_marks"]),
            "fail_count": sum(1 for s in completed_scores if s < assessment["pass_marks"]),
        }

        return {
            "assessment": assessment,
            "live_counts": {
                "total_assigned": len(roster),
                "present_students": present_count,
                "absent_students": absent_count,
                "joined_students": joined_count,
                "currently_attending": attending_count,
                "submitted_students": submitted_count,
                "not_joined_students": not_joined_count,
                "disconnected_students": disconnected_count,
            },
            "student_progress": student_progress,
            "attempts": attempts,
            "violations": violations,
            "network_events": network_events,
            "report_summary": report_summary,
        }


@router.post("/assessments/{assessment_id}/violations/{violation_id}/review")
def review_violation(
    assessment_id: int,
    violation_id: int,
    payload: ViolationReviewRequest,
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        cur = conn.execute(
            """
            UPDATE violation_logs
            SET review_status = ?, review_notes = ?, reviewed_by_user_id = ?
            WHERE id = ? AND assessment_id = ?
            """,
            (payload.review_status, payload.review_notes.strip(), current_user["id"], violation_id, assessment_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Violation event not found")
        _log_teacher_activity(
            conn, current_user, "REVIEW_VIOLATION", "violation", str(violation_id),
            f"Marked {payload.review_status}: {payload.review_notes}",
        )
        return {"ok": True}


@router.get("/assessments/{assessment_id}/attempts/{attempt_id}/grade")
def get_attempt_for_grading(assessment_id: int, attempt_id: int, current_user: dict = Depends(teacher_only)):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        attempt = conn.execute(
            """
            SELECT att.*, u.full_name AS student_name, sp.roll_number
            FROM attempts att
            JOIN users u ON u.id = att.student_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            WHERE att.id = ? AND att.assessment_id = ?
            """,
            (attempt_id, assessment_id),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")
        items = [
            {
                **dict(r),
                "options": json.loads(r["options_json"] or "[]"),
                "correct_answer": json.loads(r["correct_answer_json"] or "null"),
                "student_answer": json.loads(r["answer_json"] or "null"),
            }
            for r in conn.execute(
                """
                SELECT q.id AS question_id, q.order_index, q.question_type, q.difficulty, q.prompt, q.options_json,
                       q.correct_answer_json, q.marks, q.code_language,
                       aa.answer_json, aa.is_correct, aa.marks_awarded, aa.teacher_feedback
                FROM questions q
                LEFT JOIN attempt_answers aa ON aa.question_id = q.id AND aa.attempt_id = ?
                WHERE q.assessment_id = ?
                ORDER BY q.order_index
                """,
                (attempt_id, assessment_id),
            ).fetchall()
        ]
        return {"assessment": assessment, "attempt": dict(attempt), "items": items}


@router.post("/assessments/{assessment_id}/attempts/{attempt_id}/grade")
def submit_attempt_grades(
    assessment_id: int,
    attempt_id: int,
    payload: AttemptGradeRequest,
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        attempt = conn.execute(
            "SELECT * FROM attempts WHERE id = ? AND assessment_id = ?",
            (attempt_id, assessment_id),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")

        for g in payload.grades:
            q = conn.execute("SELECT marks FROM questions WHERE id = ? AND assessment_id = ?", (g.question_id, assessment_id)).fetchone()
            if not q:
                continue
            clamped = min(float(g.marks_awarded), float(q["marks"]))
            conn.execute(
                """
                INSERT INTO attempt_answers (attempt_id, question_id, answer_json, marks_awarded, teacher_feedback)
                VALUES (?, ?, 'null', ?, ?)
                ON CONFLICT(attempt_id, question_id) DO UPDATE SET
                    marks_awarded = excluded.marks_awarded,
                    teacher_feedback = excluded.teacher_feedback,
                    updated_at = datetime('now')
                """,
                (attempt_id, g.question_id, clamped, g.teacher_feedback.strip()),
            )

        totals = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN q.question_type IN ('mcq', 'true_false', 'multi_select') THEN COALESCE(aa.marks_awarded, 0) ELSE 0 END), 0) AS obj_score,
                COALESCE(SUM(CASE WHEN q.question_type NOT IN ('mcq', 'true_false', 'multi_select') THEN COALESCE(aa.marks_awarded, 0) ELSE 0 END), 0) AS subj_score,
                COALESCE(SUM(q.marks), 0) AS max_score
            FROM questions q
            LEFT JOIN attempt_answers aa ON aa.question_id = q.id AND aa.attempt_id = ?
            WHERE q.assessment_id = ?
            """,
            (attempt_id, assessment_id),
        ).fetchone()
        obj_score = float(totals["obj_score"])
        subj_score = float(totals["subj_score"])
        total_score = obj_score + subj_score
        max_score = float(totals["max_score"]) or 1.0
        pct = round((total_score / max_score) * 100.0, 2)
        new_status = "graded" if attempt["status"] != "flagged_locked" else "flagged_locked"

        conn.execute(
            """
            UPDATE attempts
            SET objective_score = ?, subjective_score = ?, total_score = ?, max_score = ?,
                percentage = ?, grading_status = 'fully_graded', status = ?
            WHERE id = ?
            """,
            (obj_score, subj_score, total_score, max_score, pct, new_status, attempt_id),
        )
        updated = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
        return {"attempt": dict(updated)}


@router.post("/assessments/{assessment_id}/release-results")
def release_results(
    assessment_id: int,
    request: Request,
    auto_share_whatsapp: bool = Query(True),
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        conn.execute(
            """
            UPDATE assessments
            SET results_released = 1, results_released_at = datetime('now'), updated_at = datetime('now')
            WHERE id = ?
            """,
            (assessment_id,),
        )
        _log_teacher_activity(conn, current_user, "RELEASE_RESULTS", "assessment", str(assessment_id), f"Released results for '{assessment['title']}'")
        policy = conn.execute("SELECT whatsapp_auto_results FROM institutional_policies WHERE id = 1").fetchone()
        should_dispatch = auto_share_whatsapp and (policy["whatsapp_auto_results"] if policy else True)

    base_url = str(request.base_url).rstrip("/") if request else APP_BASE_URL
    dispatch = None
    if should_dispatch:
        dispatch = dispatch_whatsapp_event(assessment_id, "result_released", current_user["id"], base_url=base_url)
    sync_tables_to_mongodb(["assessments", "whatsapp_dispatches", "activity_logs"])
    return {"ok": True, "results_released": True, "whatsapp_dispatch": dispatch}


@router.get("/assessments/{assessment_id}/export")
def export_assessment_report(
    assessment_id: int,
    fmt: str = Query("csv", pattern="^(csv|xlsx|pdf)$"),
    current_user: dict = Depends(teacher_only),
):
    with db_session() as conn:
        policy = conn.execute("SELECT allow_teacher_exports FROM institutional_policies WHERE id = 1").fetchone()
        if policy and not policy["allow_teacher_exports"]:
            raise HTTPException(status_code=403, detail="Teacher report exports are disabled by institutional policy.")
        assessment = _assert_teacher_owns_assessment(conn, current_user["id"], assessment_id)
        rows_raw = conn.execute(
            """
            SELECT sp.roll_number, u.full_name, u.email, att.attempt_number, att.status,
                   att.objective_score, att.subjective_score, att.total_score, att.max_score,
                   att.percentage, att.violation_count, att.is_flagged, att.grading_status, att.submitted_at
            FROM attempts att
            JOIN users u ON u.id = att.student_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            WHERE att.assessment_id = ?
            ORDER BY att.percentage DESC, sp.roll_number
            """,
            (assessment_id,),
        ).fetchall()

    headers = [
        "Roll No", "Student Name", "Email", "Attempt #", "Status",
        "Objective", "Subjective", "Total", "Max", "Percentage",
        "Violations", "Flagged", "Grading", "Submitted At",
    ]
    data_rows = [
        [
            r["roll_number"] or "", r["full_name"], r["email"], r["attempt_number"], r["status"],
            round(r["objective_score"], 2), round(r["subjective_score"], 2), round(r["total_score"], 2),
            round(r["max_score"], 2), f"{round(r['percentage'], 1)}%",
            r["violation_count"], "YES" if r["is_flagged"] else "NO", r["grading_status"],
            r["submitted_at"] or "",
        ]
        for r in rows_raw
    ]
    safe_code = assessment["subject_code"].replace(" ", "_")
    if fmt == "csv":
        return Response(
            content=build_csv_bytes(headers, data_rows),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{safe_code}_assessment_{assessment_id}.csv"'},
        )
    if fmt == "xlsx":
        return Response(
            content=build_xlsx_bytes(f"{safe_code}_Results", headers, data_rows),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{safe_code}_assessment_{assessment_id}.xlsx"'},
        )
    lines = [
        f"{r[0]} | {r[1][:22]} | Att#{r[3]} | {r[7]}/{r[8]} ({r[9]}) | {r[4]} | Viol:{r[10]}"
        for r in data_rows
    ] or ["No student attempts recorded yet."]
    pdf_bytes = build_pdf_summary_bytes(
        f"{assessment['title']} ({assessment['subject_code']})",
        f"Section: {assessment['class_name']} - {assessment['section_name']} | Attempts: {len(data_rows)}",
        lines,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_code}_assessment_{assessment_id}.pdf"'},
    )
