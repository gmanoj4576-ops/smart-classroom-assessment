from email.parser import BytesParser
from email.policy import default as email_default_policy
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.auth import hash_password, require_role
from app.database import db_session
from app.schemas import (
    AdminStudentCreate,
    AdminStudentUpdate,
    AdminTeacherCreate,
    AdminTeacherUpdate,
    ClassCreate,
    DepartmentCreate,
    InstitutionalPolicyUpdate,
    PasswordResetRequest,
    ProgrammeCreate,
    SectionCreate,
    SubjectCreate,
    TeacherAssignmentCreate,
    TermCreate,
    WhatsAppGroupUpsert,
)
from app.services.export_service import build_csv_bytes, build_pdf_summary_bytes, build_xlsx_bytes
from app.services.mongo_service import (
    check_mongo_health,
    restore_tables_from_mongodb,
    sync_sqlite_to_mongodb,
    sync_tables_to_mongodb,
)
from app.services.retention_service import run_retention_sweep
from app.services.roster_service import (
    generate_roster_template_csv,
    generate_roster_template_xlsx,
    process_bulk_roster_upload,
)

router = APIRouter(prefix="/api/admin", tags=["Admin Teacher"])
admin_only = require_role("admin_teacher")


def _log_activity(conn, actor: dict, action: str, entity_type: str, entity_id: str, details: str) -> None:
    conn.execute(
        """
        INSERT INTO activity_logs (actor_user_id, actor_role, action, entity_type, entity_id, details)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (actor["id"], actor["role"], action, entity_type, str(entity_id), details),
    )


@router.get("/hierarchy")
def get_hierarchy(_: dict = Depends(admin_only)):
    restore_tables_from_mongodb(["departments", "programmes", "academic_terms", "classes", "sections", "subjects", "teacher_assignments", "users"])
    with db_session() as conn:
        departments = [dict(r) for r in conn.execute("SELECT * FROM departments ORDER BY code").fetchall()]
        programmes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, d.code AS department_code, d.name AS department_name
                FROM programmes p JOIN departments d ON d.id = p.department_id
                ORDER BY p.code
                """
            ).fetchall()
        ]
        terms = [dict(r) for r in conn.execute("SELECT * FROM academic_terms ORDER BY is_current DESC, start_date DESC").fetchall()]
        classes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.*, p.code AS programme_code, p.name AS programme_name, t.code AS term_code
                FROM classes c
                JOIN programmes p ON p.id = c.programme_id
                LEFT JOIN academic_terms t ON t.id = c.term_id
                ORDER BY p.code, c.year_number
                """
            ).fetchall()
        ]
        sections = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.year_number, p.code AS programme_code,
                       wg.group_name AS whatsapp_group_name, wg.group_id AS whatsapp_group_id
                FROM sections s
                JOIN classes c ON c.id = s.class_id
                JOIN programmes p ON p.id = c.programme_id
                LEFT JOIN whatsapp_groups wg ON wg.section_id = s.id
                ORDER BY p.code, c.year_number, s.name
                """
            ).fetchall()
        ]
        subjects = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sub.*, d.code AS department_code, p.code AS programme_code, c.name AS class_name
                FROM subjects sub
                JOIN departments d ON d.id = sub.department_id
                JOIN programmes p ON p.id = sub.programme_id
                JOIN classes c ON c.id = sub.class_id
                ORDER BY sub.code
                """
            ).fetchall()
        ]
        assignments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ta.*, u.full_name AS teacher_name, tp.employee_id,
                       sub.code AS subject_code, sub.name AS subject_name,
                       sec.name AS section_name, c.name AS class_name, p.code AS programme_code
                FROM teacher_assignments ta
                JOIN users u ON u.id = ta.teacher_user_id
                LEFT JOIN teacher_profiles tp ON tp.user_id = u.id
                JOIN subjects sub ON sub.id = ta.subject_id
                JOIN sections sec ON sec.id = ta.section_id
                JOIN classes c ON c.id = sec.class_id
                JOIN programmes p ON p.id = c.programme_id
                ORDER BY p.code, c.year_number, sec.name, sub.code
                """
            ).fetchall()
        ]
        return {
            "departments": departments,
            "programmes": programmes,
            "terms": terms,
            "classes": classes,
            "sections": sections,
            "subjects": subjects,
            "assignments": assignments,
        }


@router.post("/departments")
def create_department(payload: DepartmentCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO departments (code, name, head_name) VALUES (?, ?, ?)",
                (payload.code.strip().upper(), payload.name.strip(), payload.head_name.strip()),
            )
            row = conn.execute("SELECT * FROM departments WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create department: {exc}")
    sync_tables_to_mongodb(["departments"])
    return res


@router.post("/programmes")
def create_programme(payload: ProgrammeCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO programmes (department_id, code, name, duration_years) VALUES (?, ?, ?, ?)",
                (payload.department_id, payload.code.strip().upper(), payload.name.strip(), payload.duration_years),
            )
            row = conn.execute("SELECT * FROM programmes WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create programme: {exc}")
    sync_tables_to_mongodb(["programmes"])
    return res


@router.post("/terms")
def create_term(payload: TermCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        if payload.is_current:
            conn.execute("UPDATE academic_terms SET is_current = 0")
        try:
            cur = conn.execute(
                "INSERT INTO academic_terms (code, name, start_date, end_date, is_current) VALUES (?, ?, ?, ?, ?)",
                (payload.code.strip().upper(), payload.name.strip(), payload.start_date, payload.end_date, 1 if payload.is_current else 0),
            )
            row = conn.execute("SELECT * FROM academic_terms WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create term: {exc}")
    sync_tables_to_mongodb(["academic_terms"])
    return res


@router.post("/classes")
def create_class(payload: ClassCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO classes (programme_id, term_id, year_number, name) VALUES (?, ?, ?, ?)",
                (payload.programme_id, payload.term_id, payload.year_number, payload.name.strip()),
            )
            row = conn.execute("SELECT * FROM classes WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create class: {exc}")
    sync_tables_to_mongodb(["classes"])
    return res


@router.post("/sections")
def create_section(payload: SectionCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO sections (class_id, name, capacity) VALUES (?, ?, ?)",
                (payload.class_id, payload.name.strip().upper(), payload.capacity),
            )
            row = conn.execute("SELECT * FROM sections WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create section: {exc}")
    sync_tables_to_mongodb(["sections"])
    return res


@router.post("/subjects")
def create_subject(payload: SubjectCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO subjects (department_id, programme_id, class_id, code, name, credits) VALUES (?, ?, ?, ?, ?, ?)",
                (payload.department_id, payload.programme_id, payload.class_id, payload.code.strip().upper(), payload.name.strip(), payload.credits),
            )
            row = conn.execute("SELECT * FROM subjects WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not create subject: {exc}")
    sync_tables_to_mongodb(["subjects"])
    return res


@router.post("/assignments")
def create_teacher_assignment(payload: TeacherAssignmentCreate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        teacher = conn.execute("SELECT id, role FROM users WHERE id = ? AND role = 'teacher'", (payload.teacher_user_id,)).fetchone()
        if not teacher:
            raise HTTPException(status_code=404, detail="Teacher user not found")
        try:
            cur = conn.execute(
                "INSERT INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
                (payload.teacher_user_id, payload.section_id, payload.subject_id, payload.term_id),
            )
            row = conn.execute("SELECT * FROM teacher_assignments WHERE id = ?", (cur.lastrowid,)).fetchone()
            res = dict(row)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not assign teacher: {exc}")
    sync_tables_to_mongodb(["teacher_assignments"])
    return res


@router.get("/whatsapp-groups")
def list_whatsapp_groups(_: dict = Depends(admin_only)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT wg.*, sec.name AS section_name, c.name AS class_name, p.code AS programme_code
            FROM whatsapp_groups wg
            JOIN sections sec ON sec.id = wg.section_id
            JOIN classes c ON c.id = sec.class_id
            JOIN programmes p ON p.id = c.programme_id
            ORDER BY p.code, c.year_number, sec.name
            """
        ).fetchall()
        return {"groups": [dict(r) for r in rows]}


@router.post("/whatsapp-groups")
def upsert_whatsapp_group(payload: WhatsAppGroupUpsert, _: dict = Depends(admin_only)):
    with db_session() as conn:
        sec = conn.execute("SELECT id FROM sections WHERE id = ?", (payload.section_id,)).fetchone()
        if not sec:
            raise HTTPException(status_code=404, detail="Section not found")
        conn.execute(
            """
            INSERT INTO whatsapp_groups (section_id, group_name, group_id, invite_link, webhook_url, api_mode, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(section_id) DO UPDATE SET
                group_name = excluded.group_name,
                group_id = excluded.group_id,
                invite_link = excluded.invite_link,
                webhook_url = excluded.webhook_url,
                api_mode = excluded.api_mode,
                is_active = excluded.is_active
            """,
            (
                payload.section_id,
                payload.group_name.strip(),
                payload.group_id.strip(),
                payload.invite_link.strip(),
                payload.webhook_url.strip(),
                payload.api_mode,
                1 if payload.is_active else 0,
            ),
        )
        row = conn.execute("SELECT * FROM whatsapp_groups WHERE section_id = ?", (payload.section_id,)).fetchone()
        return dict(row)


@router.get("/policies")
def get_policies(_: dict = Depends(admin_only)):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone()
        return dict(row)


@router.put("/policies")
def update_policies(payload: InstitutionalPolicyUpdate, _: dict = Depends(admin_only)):
    with db_session() as conn:
        conn.execute(
            """
            UPDATE institutional_policies SET
                institution_name = ?,
                default_duration_minutes = ?,
                default_per_question_seconds = ?,
                default_allow_backward_nav = ?,
                default_max_attempts = ?,
                default_score_policy = ?,
                warning_threshold = ?,
                violation_consequence = ?,
                default_result_release_mode = ?,
                default_show_answer_key = ?,
                default_show_explanations = ?,
                global_leaderboard_enabled = ?,
                allow_admin_exports = ?,
                allow_teacher_exports = ?,
                allow_student_scorecard_pdf = ?,
                retention_days = ?,
                auto_archive_after_days = ?,
                allow_accessibility_overrides = ?,
                offline_sync_enabled = ?,
                heartbeat_interval_seconds = ?,
                require_fullscreen = ?,
                block_clipboard_shortcuts = ?,
                require_seb_or_kiosk = ?,
                single_active_session = ?,
                allowed_browser_families = ?,
                whatsapp_cloud_phone_id = ?,
                whatsapp_cloud_token_masked = ?,
                whatsapp_auto_publish = ?,
                whatsapp_auto_results = ?,
                updated_at = datetime('now')
            WHERE id = 1
            """,
            (
                payload.institution_name.strip(),
                payload.default_duration_minutes,
                payload.default_per_question_seconds,
                1 if payload.default_allow_backward_nav else 0,
                payload.default_max_attempts,
                payload.default_score_policy,
                payload.warning_threshold,
                payload.violation_consequence,
                payload.default_result_release_mode,
                payload.default_show_answer_key,
                1 if payload.default_show_explanations else 0,
                1 if payload.global_leaderboard_enabled else 0,
                1 if payload.allow_admin_exports else 0,
                1 if payload.allow_teacher_exports else 0,
                1 if payload.allow_student_scorecard_pdf else 0,
                payload.retention_days,
                payload.auto_archive_after_days,
                1 if payload.allow_accessibility_overrides else 0,
                1 if payload.offline_sync_enabled else 0,
                payload.heartbeat_interval_seconds,
                1 if payload.require_fullscreen else 0,
                1 if payload.block_clipboard_shortcuts else 0,
                1 if payload.require_seb_or_kiosk else 0,
                1 if payload.single_active_session else 0,
                payload.allowed_browser_families.strip(),
                payload.whatsapp_cloud_phone_id.strip(),
                payload.whatsapp_cloud_token_masked.strip(),
                1 if payload.whatsapp_auto_publish else 0,
                1 if payload.whatsapp_auto_results else 0,
            ),
        )
        row = conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone()
        return dict(row)


@router.get("/roster/template")
def download_roster_template(
    roster_type: str = Query("student", pattern="^(student|teacher)$"),
    fmt: str = Query("xlsx", pattern="^(csv|xlsx)$"),
    _: dict = Depends(admin_only),
):
    if fmt == "csv":
        data = generate_roster_template_csv(roster_type)
        return Response(
            content=data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{roster_type}_roster_template.csv"'},
        )
    data = generate_roster_template_xlsx(roster_type)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{roster_type}_roster_template.xlsx"'},
    )


def _parse_multipart_roster(content_type: str, raw_body: bytes) -> tuple[str, str, bytes]:
    if "multipart/form-data" not in content_type.lower():
        raise ValueError("Expected multipart/form-data upload.")
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header_bytes + raw_body)
    if not msg.is_multipart():
        raise ValueError("Invalid multipart payload.")
    roster_type = "student"
    filename = "roster.csv"
    file_bytes = b""
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        part_filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if name == "roster_type":
            roster_type = payload.decode("utf-8", errors="ignore").strip() or "student"
        elif name == "file" or part_filename:
            filename = part_filename or filename
            file_bytes = payload
    if not file_bytes:
        raise ValueError("No roster file provided.")
    return roster_type, filename, file_bytes


@router.post("/roster/upload")
async def upload_roster(
    request: Request,
    current_user: dict = Depends(admin_only),
):
    content_type = request.headers.get("content-type", "")
    raw_body = await request.body()
    try:
        roster_type, filename, content = _parse_multipart_roster(content_type, raw_body)
        if roster_type not in ("student", "teacher"):
            raise ValueError("roster_type must be 'student' or 'teacher'")
        report = process_bulk_roster_upload(roster_type, filename, content, current_user["id"])
        return report
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/roster/logs")
def get_roster_logs(_: dict = Depends(admin_only)):
    with db_session() as conn:
        logs = conn.execute(
            """
            SELECT r.*, u.full_name AS uploaded_by_name
            FROM roster_import_logs r
            LEFT JOIN users u ON u.id = r.uploaded_by_user_id
            ORDER BY r.created_at DESC, r.id DESC
            LIMIT 25
            """
        ).fetchall()
        return {"logs": [dict(r) for r in logs]}


@router.get("/users")
def list_users(
    q: str = Query(""),
    department_id: Optional[int] = Query(None),
    section_id: Optional[int] = Query(None),
    _: dict = Depends(admin_only),
):
    restore_tables_from_mongodb(["users", "teacher_profiles", "student_profiles", "teacher_assignments"])
    search = f"%{q.strip().lower()}%"
    with db_session() as conn:
        t_clauses = ["u.role = 'teacher'"]
        t_params = []
        if q.strip():
            t_clauses.append("(LOWER(u.full_name) LIKE ? OR LOWER(u.email) LIKE ? OR LOWER(tp.employee_id) LIKE ?)")
            t_params.extend([search, search, search])
        if department_id:
            t_clauses.append("tp.department_id = ?")
            t_params.append(department_id)
        teachers = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT u.id, u.username, u.email, u.full_name, u.phone, u.is_active,
                       tp.employee_id, tp.designation, tp.department_id, d.code AS department_code
                FROM users u
                JOIN teacher_profiles tp ON tp.user_id = u.id
                LEFT JOIN departments d ON d.id = tp.department_id
                WHERE {' AND '.join(t_clauses)}
                ORDER BY tp.employee_id
                """,
                t_params,
            ).fetchall()
        ]

        s_clauses = ["u.role = 'student'"]
        s_params = []
        if q.strip():
            s_clauses.append("(LOWER(u.full_name) LIKE ? OR LOWER(u.email) LIKE ? OR LOWER(sp.roll_number) LIKE ?)")
            s_params.extend([search, search, search])
        if department_id:
            s_clauses.append("sp.department_id = ?")
            s_params.append(department_id)
        if section_id:
            s_clauses.append("sp.section_id = ?")
            s_params.append(section_id)
        students = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT u.id, u.username, u.email, u.full_name, u.phone, u.is_active,
                       sp.roll_number, sp.guardian_phone, sp.extra_time_pct, sp.reduced_proctoring,
                       sp.screen_reader_mode, sp.retention_status,
                       sp.department_id, sp.programme_id, sp.class_id, sp.section_id,
                       d.code AS department_code, p.code AS programme_code,
                       c.name AS class_name, sec.name AS section_name
                FROM users u
                JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN departments d ON d.id = sp.department_id
                LEFT JOIN programmes p ON p.id = sp.programme_id
                LEFT JOIN classes c ON c.id = sp.class_id
                LEFT JOIN sections sec ON sec.id = sp.section_id
                WHERE {' AND '.join(s_clauses)}
                ORDER BY sp.roll_number
                """,
                s_params,
            ).fetchall()
        ]
        return {"teachers": teachers, "students": students}


@router.put("/departments/{dept_id}")
def update_department(dept_id: int, payload: DepartmentCreate, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        cur = conn.execute(
            "UPDATE departments SET code = ?, name = ?, head_name = ? WHERE id = ?",
            (payload.code.strip().upper(), payload.name.strip(), payload.head_name.strip(), dept_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Department not found")
        _log_activity(conn, current_user, "UPDATE_DEPARTMENT", "department", str(dept_id), f"Updated {payload.code}")
        res = dict(conn.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone())
    sync_tables_to_mongodb(["departments", "activity_logs"])
    return res


@router.delete("/departments/{dept_id}")
def delete_department(dept_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM departments WHERE id = ?", (dept_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Department not found")
        subj_ids = [r["id"] for r in conn.execute("SELECT id FROM subjects WHERE department_id = ?", (dept_id,)).fetchall()]
        if subj_ids:
            ph = ",".join("?" * len(subj_ids))
            conn.execute(f"DELETE FROM assessments WHERE subject_id IN ({ph})", subj_ids)
            conn.execute(f"DELETE FROM teacher_assignments WHERE subject_id IN ({ph})", subj_ids)
            conn.execute(f"UPDATE teaching_materials SET subject_id = NULL WHERE subject_id IN ({ph})", subj_ids)
        conn.execute("UPDATE teacher_profiles SET department_id = NULL WHERE department_id = ?", (dept_id,))
        conn.execute("UPDATE student_profiles SET department_id = NULL WHERE department_id = ?", (dept_id,))
        conn.execute("DELETE FROM subjects WHERE department_id = ?", (dept_id,))
        conn.execute("DELETE FROM programmes WHERE department_id = ?", (dept_id,))
        conn.execute("DELETE FROM departments WHERE id = ?", (dept_id,))
        _log_activity(conn, current_user, "DELETE_DEPARTMENT", "department", str(dept_id), f"Deleted department #{dept_id}")
    sync_tables_to_mongodb(["departments", "programmes", "classes", "sections", "subjects", "teacher_assignments", "teacher_profiles", "student_profiles", "assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "teaching_materials", "activity_logs"])
    return {"ok": True}


@router.delete("/programmes/{prog_id}")
def delete_programme(prog_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM programmes WHERE id = ?", (prog_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Programme not found")
        subj_ids = [r["id"] for r in conn.execute("SELECT id FROM subjects WHERE programme_id = ?", (prog_id,)).fetchall()]
        if subj_ids:
            ph = ",".join("?" * len(subj_ids))
            conn.execute(f"DELETE FROM assessments WHERE subject_id IN ({ph})", subj_ids)
            conn.execute(f"DELETE FROM teacher_assignments WHERE subject_id IN ({ph})", subj_ids)
            conn.execute(f"UPDATE teaching_materials SET subject_id = NULL WHERE subject_id IN ({ph})", subj_ids)
        conn.execute("UPDATE student_profiles SET programme_id = NULL WHERE programme_id = ?", (prog_id,))
        conn.execute("DELETE FROM subjects WHERE programme_id = ?", (prog_id,))
        conn.execute("DELETE FROM programmes WHERE id = ?", (prog_id,))
        _log_activity(conn, current_user, "DELETE_PROGRAMME", "programme", str(prog_id), f"Deleted programme #{prog_id}")
    sync_tables_to_mongodb(["programmes", "classes", "sections", "subjects", "teacher_assignments", "student_profiles", "assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "teaching_materials", "activity_logs"])
    return {"ok": True}


@router.delete("/terms/{term_id}")
def delete_term(term_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM academic_terms WHERE id = ?", (term_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Academic term not found")
        conn.execute("UPDATE classes SET term_id = NULL WHERE term_id = ?", (term_id,))
        conn.execute("UPDATE teacher_assignments SET term_id = NULL WHERE term_id = ?", (term_id,))
        conn.execute("UPDATE assessments SET term_id = NULL WHERE term_id = ?", (term_id,))
        conn.execute("DELETE FROM academic_terms WHERE id = ?", (term_id,))
        _log_activity(conn, current_user, "DELETE_TERM", "academic_term", str(term_id), f"Deleted academic term #{term_id}")
    sync_tables_to_mongodb(["academic_terms", "classes", "teacher_assignments", "assessments", "activity_logs"])
    return {"ok": True}


@router.delete("/classes/{class_id}")
def delete_class(class_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM classes WHERE id = ?", (class_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Class not found")
        sec_ids = [r["id"] for r in conn.execute("SELECT id FROM sections WHERE class_id = ?", (class_id,)).fetchall()]
        if sec_ids:
            ph = ",".join("?" * len(sec_ids))
            conn.execute(f"DELETE FROM assessments WHERE section_id IN ({ph})", sec_ids)
            conn.execute(f"DELETE FROM teacher_assignments WHERE section_id IN ({ph})", sec_ids)
            conn.execute(f"UPDATE student_profiles SET section_id = NULL WHERE section_id IN ({ph})", sec_ids)
        conn.execute("UPDATE student_profiles SET class_id = NULL WHERE class_id = ?", (class_id,))
        conn.execute("DELETE FROM subjects WHERE class_id = ?", (class_id,))
        conn.execute("DELETE FROM classes WHERE id = ?", (class_id,))
        _log_activity(conn, current_user, "DELETE_CLASS", "class", str(class_id), f"Deleted class #{class_id}")
    sync_tables_to_mongodb(["classes", "sections", "subjects", "teacher_assignments", "student_profiles", "assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "activity_logs"])
    return {"ok": True}


@router.delete("/sections/{section_id}")
def delete_section(section_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM sections WHERE id = ?", (section_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Section not found")
        conn.execute("DELETE FROM assessments WHERE section_id = ?", (section_id,))
        conn.execute("DELETE FROM teacher_assignments WHERE section_id = ?", (section_id,))
        conn.execute("UPDATE student_profiles SET section_id = NULL WHERE section_id = ?", (section_id,))
        conn.execute("DELETE FROM sections WHERE id = ?", (section_id,))
        _log_activity(conn, current_user, "DELETE_SECTION", "section", str(section_id), f"Deleted section #{section_id}")
    sync_tables_to_mongodb(["sections", "teacher_assignments", "student_profiles", "assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "activity_logs"])
    return {"ok": True}


@router.delete("/subjects/{subj_id}")
def delete_subject(subj_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        if not conn.execute("SELECT id FROM subjects WHERE id = ?", (subj_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Subject not found")
        conn.execute("DELETE FROM assessments WHERE subject_id = ?", (subj_id,))
        conn.execute("DELETE FROM teacher_assignments WHERE subject_id = ?", (subj_id,))
        conn.execute("UPDATE teaching_materials SET subject_id = NULL WHERE subject_id = ?", (subj_id,))
        conn.execute("DELETE FROM subjects WHERE id = ?", (subj_id,))
        _log_activity(conn, current_user, "DELETE_SUBJECT", "subject", str(subj_id), f"Deleted subject #{subj_id}")
    sync_tables_to_mongodb(["subjects", "teacher_assignments", "assessments", "questions", "attempts", "attempt_answers", "assessment_attendance", "teaching_materials", "activity_logs"])
    return {"ok": True}


@router.delete("/assignments/{assign_id}")
def delete_assignment(assign_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        cur = conn.execute("DELETE FROM teacher_assignments WHERE id = ?", (assign_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Assignment not found")
        _log_activity(conn, current_user, "DELETE_ASSIGNMENT", "assignment", str(assign_id), f"Removed assignment #{assign_id}")
    sync_tables_to_mongodb(["teacher_assignments", "activity_logs"])
    return {"ok": True}


@router.post("/users/teacher")
def create_teacher_account(payload: AdminTeacherCreate, current_user: dict = Depends(admin_only)):
    emp_id = payload.employee_id.strip().upper()
    username = (payload.username or emp_id).strip().lower()
    email = payload.email.strip().lower()
    with db_session() as conn:
        if conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="Email already registered")
        if conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (username,)).fetchone():
            raise HTTPException(status_code=409, detail=f"Username '{username}' is already taken")
        if conn.execute("SELECT user_id FROM teacher_profiles WHERE UPPER(employee_id) = ?", (emp_id,)).fetchone():
            raise HTTPException(status_code=409, detail="Employee ID already registered")
        uid = conn.execute(
            "INSERT INTO users (username, email, password_hash, role, full_name, phone) VALUES (?, ?, ?, 'teacher', ?, ?)",
            (username, email, hash_password(payload.password), payload.full_name.strip(), payload.phone.strip()),
        ).lastrowid
        conn.execute(
            "INSERT INTO teacher_profiles (user_id, employee_id, department_id, designation) VALUES (?, ?, ?, ?)",
            (uid, emp_id, payload.department_id, payload.designation.strip()),
        )
        if payload.assigned_section_id and payload.assigned_subject_id:
            term = conn.execute("SELECT id FROM academic_terms WHERE is_current = 1 LIMIT 1").fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
                (uid, payload.assigned_section_id, payload.assigned_subject_id, term["id"] if term else None),
            )
        _log_activity(conn, current_user, "CREATE_TEACHER", "user", str(uid), f"Created teacher {emp_id} (username: {username})")
    sync_tables_to_mongodb(["users", "teacher_profiles", "teacher_assignments", "activity_logs"])
    return {"id": uid, "username": username, "employee_id": emp_id, "email": email}


@router.put("/users/teacher/{user_id}")
def update_teacher_account(user_id: int, payload: AdminTeacherUpdate, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        cur = conn.execute(
            "UPDATE users SET full_name = ?, email = ?, phone = ?, updated_at = datetime('now') WHERE id = ? AND role = 'teacher'",
            (payload.full_name.strip(), payload.email.strip().lower(), payload.phone.strip(), user_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Teacher not found")
        conn.execute(
            "UPDATE teacher_profiles SET department_id = ?, designation = ? WHERE user_id = ?",
            (payload.department_id, payload.designation.strip(), user_id),
        )
        _log_activity(conn, current_user, "UPDATE_TEACHER", "user", str(user_id), f"Updated teacher #{user_id}")
    sync_tables_to_mongodb(["users", "teacher_profiles", "activity_logs"])
    return {"ok": True}


@router.post("/users/student")
def create_student_account(payload: AdminStudentCreate, current_user: dict = Depends(admin_only)):
    roll = payload.roll_number.strip().upper()
    username = (payload.username or roll).strip().lower()
    email = payload.email.strip().lower()
    with db_session() as conn:
        if conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="Email already registered")
        if conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (username,)).fetchone():
            raise HTTPException(status_code=409, detail=f"Username '{username}' is already taken")
        if conn.execute("SELECT user_id FROM student_profiles WHERE UPPER(roll_number) = ?", (roll,)).fetchone():
            raise HTTPException(status_code=409, detail="Registration / Roll number already exists")
        uid = conn.execute(
            "INSERT INTO users (username, email, password_hash, role, full_name, phone) VALUES (?, ?, ?, 'student', ?, ?)",
            (username, email, hash_password(payload.password), payload.full_name.strip(), payload.phone.strip()),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO student_profiles (
                user_id, roll_number, department_id, programme_id, class_id, section_id,
                guardian_phone, extra_time_pct, reduced_proctoring, screen_reader_mode
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid, roll, payload.department_id, payload.programme_id, payload.class_id, payload.section_id,
                payload.guardian_phone.strip(), payload.extra_time_pct,
                1 if payload.reduced_proctoring else 0, 1 if payload.screen_reader_mode else 0,
            ),
        )
        _log_activity(conn, current_user, "CREATE_STUDENT", "user", str(uid), f"Added student {roll} (username: {username}) to section #{payload.section_id}")
    sync_tables_to_mongodb(["users", "student_profiles", "activity_logs"])
    return {"id": uid, "username": username, "roll_number": roll, "email": email}


@router.put("/users/student/{user_id}")
def update_student_account(user_id: int, payload: AdminStudentUpdate, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        cur = conn.execute(
            "UPDATE users SET full_name = ?, email = ?, phone = ?, updated_at = datetime('now') WHERE id = ? AND role = 'student'",
            (payload.full_name.strip(), payload.email.strip().lower(), payload.phone.strip(), user_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Student not found")
        conn.execute(
            """
            UPDATE student_profiles
            SET department_id = ?, programme_id = ?, class_id = ?, section_id = ?,
                guardian_phone = ?, extra_time_pct = ?, reduced_proctoring = ?, screen_reader_mode = ?
            WHERE user_id = ?
            """,
            (
                payload.department_id, payload.programme_id, payload.class_id, payload.section_id,
                payload.guardian_phone.strip(), payload.extra_time_pct,
                1 if payload.reduced_proctoring else 0, 1 if payload.screen_reader_mode else 0,
                user_id,
            ),
        )
        _log_activity(conn, current_user, "UPDATE_STUDENT", "user", str(user_id), f"Updated student #{user_id}")
    sync_tables_to_mongodb(["users", "student_profiles", "activity_logs"])
    return {"ok": True}


@router.post("/users/{user_id}/toggle-active")
def toggle_user_active(user_id: int, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        row = conn.execute("SELECT id, is_active, full_name, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        if row["id"] == current_user["id"]:
            raise HTTPException(status_code=400, detail="Cannot deactivate your own active admin account")
        new_state = 0 if row["is_active"] else 1
        conn.execute("UPDATE users SET is_active = ?, active_session_jti = NULL WHERE id = ?", (new_state, user_id))
        _log_activity(conn, current_user, "TOGGLE_USER_ACTIVE", "user", str(user_id), f"{'Activated' if new_state else 'Deactivated'} {row['full_name']}")
        return {"id": user_id, "is_active": bool(new_state)}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: int, payload: PasswordResetRequest, current_user: dict = Depends(admin_only)):
    with db_session() as conn:
        row = conn.execute("SELECT id, full_name FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        conn.execute(
            "UPDATE users SET password_hash = ?, active_session_jti = NULL WHERE id = ?",
            (hash_password(payload.new_password), user_id),
        )
        _log_activity(conn, current_user, "RESET_PASSWORD", "user", str(user_id), f"Reset password for {row['full_name']}")
        return {"ok": True}


@router.get("/activity-logs")
def get_activity_logs(_: dict = Depends(admin_only)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT al.*, u.full_name AS actor_name
            FROM activity_logs al
            LEFT JOIN users u ON u.id = al.actor_user_id
            ORDER BY al.created_at DESC, al.id DESC
            LIMIT 80
            """
        ).fetchall()
        return {"logs": [dict(r) for r in rows]}


@router.get("/analytics")
def get_institution_analytics(_: dict = Depends(admin_only)):
    with db_session() as conn:
        totals = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM departments) AS departments,
                (SELECT COUNT(*) FROM programmes) AS programmes,
                (SELECT COUNT(*) FROM classes) AS classes,
                (SELECT COUNT(*) FROM sections) AS sections,
                (SELECT COUNT(*) FROM subjects) AS subjects,
                (SELECT COUNT(*) FROM users WHERE role = 'teacher') AS teachers,
                (SELECT COUNT(*) FROM users WHERE role = 'student') AS students,
                (SELECT COUNT(*) FROM assessments) AS assessments,
                (SELECT COUNT(*) FROM assessments WHERE status = 'published') AS published_assessments,
                (SELECT COUNT(*) FROM attempts) AS total_attempts,
                (SELECT COUNT(*) FROM attempts WHERE is_flagged = 1) AS flagged_attempts,
                (SELECT COUNT(*) FROM violation_logs) AS total_violations,
                (SELECT COUNT(*) FROM whatsapp_dispatches) AS whatsapp_dispatches
            """
        ).fetchone()

        dept_perf = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.code AS department_code, d.name AS department_name,
                       COUNT(DISTINCT a.id) AS assessment_count,
                       COUNT(DISTINCT att.id) AS attempt_count,
                       ROUND(AVG(CASE WHEN att.status IN ('submitted','auto_submitted','graded','flagged_locked') THEN att.percentage END), 1) AS avg_percentage,
                       SUM(CASE WHEN att.is_flagged = 1 THEN 1 ELSE 0 END) AS flagged_count
                FROM departments d
                LEFT JOIN subjects sub ON sub.department_id = d.id
                LEFT JOIN assessments a ON a.subject_id = sub.id
                LEFT JOIN attempts att ON att.assessment_id = a.id
                GROUP BY d.id
                ORDER BY d.code
                """
            ).fetchall()
        ]

        assessments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.id, a.title, a.status, a.results_released, a.access_code,
                       sub.code AS subject_code, sec.name AS section_name, c.name AS class_name,
                       u.full_name AS teacher_name,
                       COUNT(att.id) AS attempt_count,
                       ROUND(AVG(CASE WHEN att.status != 'in_progress' THEN att.percentage END), 1) AS avg_percentage,
                       SUM(CASE WHEN att.is_flagged = 1 THEN 1 ELSE 0 END) AS flagged_count
                FROM assessments a
                JOIN subjects sub ON sub.id = a.subject_id
                JOIN sections sec ON sec.id = a.section_id
                JOIN classes c ON c.id = sec.class_id
                JOIN users u ON u.id = a.teacher_user_id
                LEFT JOIN attempts att ON att.assessment_id = a.id
                GROUP BY a.id
                ORDER BY a.created_at DESC
                """
            ).fetchall()
        ]

        retention_counts = conn.execute(
            """
            SELECT
                SUM(CASE WHEN retention_status = 'active' THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN retention_status = 'archived' THEN 1 ELSE 0 END) AS archived,
                SUM(CASE WHEN retention_status = 'purged_pii' THEN 1 ELSE 0 END) AS purged_pii
            FROM attempts
            """
        ).fetchone()

        return {
            "totals": dict(totals),
            "department_performance": dept_perf,
            "assessments": assessments,
            "retention": dict(retention_counts) if retention_counts else {"active": 0, "archived": 0, "purged_pii": 0},
        }


@router.get("/violations")
def get_violation_audit(_: dict = Depends(admin_only)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT vl.*, u.full_name AS student_name, sp.roll_number,
                   a.title AS assessment_title, sub.code AS subject_code,
                   att.attempt_number, att.status AS attempt_status, att.violation_count
            FROM violation_logs vl
            JOIN users u ON u.id = vl.student_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            JOIN assessments a ON a.id = vl.assessment_id
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN attempts att ON att.id = vl.attempt_id
            ORDER BY vl.created_at DESC, vl.id DESC
            LIMIT 100
            """
        ).fetchall()
        return {"violations": [dict(r) for r in rows]}


@router.post("/retention/run")
def execute_retention(current_user: dict = Depends(admin_only)):
    return run_retention_sweep(current_user["id"])


@router.get("/retention/logs")
def get_retention_logs(_: dict = Depends(admin_only)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT rl.*, u.full_name AS executed_by_name
            FROM retention_audit_logs rl
            LEFT JOIN users u ON u.id = rl.executed_by_user_id
            ORDER BY rl.created_at DESC, rl.id DESC
            LIMIT 20
            """
        ).fetchall()
        return {"logs": [dict(r) for r in rows]}


@router.get("/exports/institutional")
def export_institutional_report(
    fmt: str = Query("csv", pattern="^(csv|xlsx|pdf)$"),
    _: dict = Depends(admin_only),
):
    with db_session() as conn:
        policy = conn.execute("SELECT allow_admin_exports, institution_name FROM institutional_policies WHERE id = 1").fetchone()
        if policy and not policy["allow_admin_exports"]:
            raise HTTPException(status_code=403, detail="Admin report exports are disabled by institutional policy.")

        rows_raw = conn.execute(
            """
            SELECT a.title, sub.code AS subject_code, c.name AS class_name, sec.name AS section_name,
                   sp.roll_number, u.full_name AS student_name, att.attempt_number, att.status,
                   att.total_score, att.max_score, att.percentage, att.violation_count,
                   att.is_flagged, att.retention_status, att.submitted_at
            FROM attempts att
            JOIN assessments a ON a.id = att.assessment_id
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN sections sec ON sec.id = a.section_id
            JOIN classes c ON c.id = sec.class_id
            JOIN users u ON u.id = att.student_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            ORDER BY a.id DESC, att.percentage DESC
            """
        ).fetchall()

    headers = [
        "Assessment", "Subject", "Class", "Section", "Roll No", "Student",
        "Attempt #", "Status", "Score", "Max Score", "Percentage",
        "Violations", "Flagged", "Retention", "Submitted At",
    ]
    data_rows = [
        [
            r["title"], r["subject_code"], r["class_name"], r["section_name"],
            r["roll_number"] or "", r["student_name"], r["attempt_number"], r["status"],
            round(r["total_score"], 2), round(r["max_score"], 2), f"{round(r['percentage'], 1)}%",
            r["violation_count"], "YES" if r["is_flagged"] else "NO", r["retention_status"],
            r["submitted_at"] or "",
        ]
        for r in rows_raw
    ]

    if fmt == "csv":
        return Response(
            content=build_csv_bytes(headers, data_rows),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="institutional_assessment_report.csv"'},
        )
    if fmt == "xlsx":
        return Response(
            content=build_xlsx_bytes("InstitutionalReport", headers, data_rows),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="institutional_assessment_report.xlsx"'},
        )

    inst_name = policy["institution_name"] if policy else "Institution"
    pdf_lines = [
        f"{r[0][:24]} | {r[1]} | {r[4]} {r[5][:18]} | {r[10]} ({r[7]}) | Viol:{r[11]}"
        for r in data_rows
    ] or ["No assessment attempts recorded yet."]
    pdf_bytes = build_pdf_summary_bytes(
        f"{inst_name} - Institutional Examination Report",
        f"Total Attempt Records: {len(data_rows)}",
        pdf_lines,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="institutional_assessment_report.pdf"'},
    )


@router.post("/sync-mongodb")
def admin_sync_mongodb(_: dict = Depends(admin_only)):
    sync_res = sync_sqlite_to_mongodb()
    health = check_mongo_health()
    return {"sync": sync_res, "health": health}
