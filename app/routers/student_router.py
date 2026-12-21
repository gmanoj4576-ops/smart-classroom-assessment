import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth import require_role
from app.database import db_session
from app.schemas import HeartbeatRequest, NetworkEventRequest, ViolationReportRequest
from app.services.export_service import build_pdf_summary_bytes
from app.services.mongo_service import restore_tables_from_mongodb, sync_tables_to_mongodb

router = APIRouter(prefix="/api/student", tags=["Student"])
student_only = require_role("student")


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    clean = ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        try:
            dt = datetime.strptime(clean[:19], "%Y-%m-%d %H:%M:%S")
            return dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _are_results_visible(assessment: Dict[str, Any], attempt: Optional[Dict[str, Any]]) -> bool:
    if assessment.get("results_released"):
        return True
    mode = assessment.get("result_release_mode", "manual")
    if mode == "immediate" and attempt and attempt.get("grading_status") in ("auto_graded", "fully_graded"):
        return True
    if mode == "scheduled" and assessment.get("result_release_at"):
        rel_dt = _parse_iso(assessment["result_release_at"])
        if rel_dt and _now_utc() >= rel_dt:
            return True
    return False


def _is_answer_key_visible(assessment: Dict[str, Any], results_visible: bool) -> bool:
    rule = assessment.get("show_answer_key", "after_release")
    if rule == "hidden":
        return False
    if rule == "after_release":
        return results_visible
    if rule == "after_window_close":
        end_dt = _parse_iso(assessment.get("window_end"))
        return bool(end_dt and _now_utc() >= end_dt and results_visible)
    return False


def _get_student_accommodations(conn, assessment_id: int, user_id: int) -> Dict[str, Any]:
    sp = conn.execute(
        "SELECT extra_time_pct, reduced_proctoring, screen_reader_mode FROM student_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    aa = conn.execute(
        "SELECT * FROM assessment_accommodations WHERE assessment_id = ? AND student_user_id = ?",
        (assessment_id, user_id),
    ).fetchone()
    return {
        "extra_time_pct": max(int(sp["extra_time_pct"]) if sp else 0, int(aa["extra_time_pct"]) if aa else 0),
        "reduced_proctoring": bool((sp and sp["reduced_proctoring"]) or (aa and aa["reduced_proctoring"])),
        "screen_reader_mode": bool((sp and sp["screen_reader_mode"]) or (aa and aa["screen_reader_mode"])),
        "seb_exempt": bool(aa and aa["seb_exempt"]),
    }


def _check_seb_compliance(request: Request, assessment: Dict[str, Any], accommodations: Dict[str, Any]) -> None:
    if not assessment.get("require_seb_or_kiosk") or accommodations.get("seb_exempt"):
        return
    ua = request.headers.get("User-Agent", "")
    seb_hdr = request.headers.get("X-SafeExamBrowser", "") or request.headers.get("X-Kiosk-Mode", "")
    if "SEB" in ua or "SafeExamBrowser" in ua or seb_hdr.lower() in ("1", "true", "verified"):
        return
    raise HTTPException(
        status_code=403,
        detail="Device Lockdown Policy: This exam requires Safe Exam Browser (SEB) or Kiosk Mode verification.",
    )


def _check_attendance_eligibility(conn, assessment: Dict[str, Any], student_user_id: int) -> None:
    att = conn.execute(
        "SELECT status FROM assessment_attendance WHERE assessment_id = ? AND student_user_id = ?",
        (assessment["id"], student_user_id),
    ).fetchone()
    if att and att["status"] == "absent":
        raise HTTPException(
            status_code=403,
            detail="Attendance Check Failed: You were marked ABSENT for this assessment. Only present students can join.",
        )
    if assessment.get("attendance_finalized") and (not att or att["status"] != "present"):
        raise HTTPException(
            status_code=403,
            detail="Attendance Check Failed: You are not marked Present on the finalized roster for this assessment.",
        )


def _finalize_and_score_attempt(conn, attempt_id: int, assessment: Dict[str, Any], final_status: str) -> Dict[str, Any]:
    questions = [
        dict(r)
        for r in conn.execute("SELECT * FROM questions WHERE assessment_id = ?", (assessment["id"],)).fetchall()
    ]
    answers_rows = conn.execute("SELECT * FROM attempt_answers WHERE attempt_id = ?", (attempt_id,)).fetchall()
    ans_map = {r["question_id"]: dict(r) for r in answers_rows}

    obj_score = 0.0
    max_score = 0.0
    has_subjective = False

    for q in questions:
        max_score += float(q["marks"])
        qtype = q["question_type"]
        ans_row = ans_map.get(q["id"])
        student_val = json.loads(ans_row["answer_json"]) if ans_row and ans_row["answer_json"] else None
        correct_val = json.loads(q["correct_answer_json"] or "null")

        if qtype in ("mcq", "true_false", "multi_select"):
            is_correct = 0
            awarded = 0.0
            if qtype in ("mcq", "true_false") and student_val is not None and str(student_val).strip().lower() == str(correct_val).strip().lower():
                is_correct = 1
                awarded = float(q["marks"])
            elif qtype == "multi_select" and isinstance(student_val, list) and isinstance(correct_val, list):
                if set(map(str, student_val)) == set(map(str, correct_val)):
                    is_correct = 1
                    awarded = float(q["marks"])
            obj_score += awarded
            conn.execute(
                """
                INSERT INTO attempt_answers (attempt_id, question_id, answer_json, is_correct, marks_awarded)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(attempt_id, question_id) DO UPDATE SET
                    is_correct = excluded.is_correct,
                    marks_awarded = excluded.marks_awarded
                """,
                (attempt_id, q["id"], json.dumps(student_val), is_correct, awarded),
            )
        else:
            has_subjective = True

    grading_status = "pending" if has_subjective else "auto_graded"
    if final_status == "submitted" and not has_subjective:
        final_status = "graded"
    pct = round((obj_score / max_score) * 100.0, 2) if max_score > 0 else 0.0
    conn.execute(
        """
        UPDATE attempts
        SET status = ?, submitted_at = COALESCE(submitted_at, datetime('now')),
            objective_score = ?, total_score = ?, max_score = ?,
            percentage = ?, grading_status = ?
        WHERE id = ?
        """,
        (final_status, obj_score, obj_score, max_score, pct, grading_status, attempt_id),
    )
    row = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    return dict(row)


def _compute_official_score(attempts: List[Dict[str, Any]], policy: str) -> Optional[float]:
    completed = [a for a in attempts if a["status"] != "in_progress"]
    if not completed:
        return None
    if policy == "latest":
        return round(completed[-1]["percentage"], 1)
    if policy == "average":
        return round(sum(a["percentage"] for a in completed) / len(completed), 1)
    return round(max(a["percentage"] for a in completed), 1)


@router.get("/dashboard")
def student_dashboard(current_user: dict = Depends(student_only)):
    restore_tables_from_mongodb(["assessments", "questions", "assessment_attendance", "assessment_accommodations", "student_profiles", "users", "attempts", "attempt_answers", "subjects"])
    with db_session() as conn:
        sp = conn.execute(
            """
            SELECT sp.*, d.code AS department_code, p.code AS programme_code,
                   c.name AS class_name, sec.name AS section_name
            FROM student_profiles sp
            LEFT JOIN departments d ON d.id = sp.department_id
            LEFT JOIN programmes p ON p.id = sp.programme_id
            LEFT JOIN classes c ON c.id = sp.class_id
            LEFT JOIN sections sec ON sec.id = sp.section_id
            WHERE sp.user_id = ?
            """,
            (current_user["id"],),
        ).fetchone()
        if not sp:
            raise HTTPException(status_code=404, detail="Student profile not found")

        policy = dict(conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone())

        assessments_raw = conn.execute(
            """
            SELECT a.*, sub.code AS subject_code, sub.name AS subject_name,
                   u.full_name AS teacher_name,
                   (SELECT COUNT(*) FROM questions q WHERE q.assessment_id = a.id) AS question_count
            FROM assessments a
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN users u ON u.id = a.teacher_user_id
            WHERE (a.section_id = ? OR a.is_open_access = 1) AND a.status = 'published'
            ORDER BY a.window_start DESC
            """,
            (sp["section_id"],),
        ).fetchall()

        assessments = []
        for row in assessments_raw:
            a = dict(row)
            attempts = [
                dict(att)
                for att in conn.execute(
                    """
                    SELECT * FROM attempts
                    WHERE assessment_id = ? AND student_user_id = ?
                    ORDER BY attempt_number ASC
                    """,
                    (a["id"], current_user["id"]),
                ).fetchall()
            ]
            latest_att = attempts[-1] if attempts else None
            results_visible = _are_results_visible(a, latest_att)
            a["attempts"] = attempts
            a["attempts_used"] = len(attempts)
            a["in_progress_attempt_id"] = next((x["id"] for x in attempts if x["status"] == "in_progress"), None)
            a["official_percentage"] = _compute_official_score(attempts, a["score_policy"]) if results_visible else None
            a["results_visible"] = results_visible
            a["accommodations"] = _get_student_accommodations(conn, a["id"], current_user["id"])
            att_row = conn.execute(
                "SELECT status FROM assessment_attendance WHERE assessment_id = ? AND student_user_id = ?",
                (a["id"], current_user["id"]),
            ).fetchone()
            a["my_attendance"] = att_row["status"] if att_row else ("unmarked" if a.get("attendance_finalized") else "present")
            now_dt = _now_utc()
            w_s = _parse_iso(a["window_start"])
            w_e = _parse_iso(a["window_end"])
            if w_s and now_dt < w_s:
                a["category"] = "upcoming"
            elif (w_e and now_dt > w_e) or (len(attempts) >= a["max_attempts"] and not a["in_progress_attempt_id"]):
                a["category"] = "completed"
            else:
                a["category"] = "available"
            assessments.append(a)

        return {
            "profile": dict(sp),
            "policy": policy,
            "assessments": assessments,
        }


@router.get("/join/{access_code}")
def validate_qr_join(access_code: str, request: Request, current_user: dict = Depends(student_only)):
    restore_tables_from_mongodb(["assessments", "questions", "assessment_attendance", "assessment_accommodations", "student_profiles", "users"])
    code_or_pin = access_code.strip().upper()
    with db_session() as conn:
        sp = conn.execute("SELECT section_id FROM student_profiles WHERE user_id = ?", (current_user["id"],)).fetchone()
        assessment = conn.execute(
            """
            SELECT a.*, sub.code AS subject_code, sub.name AS subject_name,
                   sec.name AS section_name, c.name AS class_name, u.full_name AS teacher_name
            FROM assessments a
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN sections sec ON sec.id = a.section_id
            JOIN classes c ON c.id = sec.class_id
            JOIN users u ON u.id = a.teacher_user_id
            WHERE UPPER(a.access_code) = ? OR UPPER(COALESCE(a.assessment_pin, '')) = ?
            """,
            (code_or_pin, code_or_pin),
        ).fetchone()
        if not assessment:
            raise HTTPException(status_code=404, detail="Invalid Exam Access QR Code or Assessment PIN.")
        a = dict(assessment)
        if not a.get("is_open_access"):
            if not sp or sp["section_id"] != a["section_id"]:
                raise HTTPException(status_code=403, detail="Enrollment Check Failed: You are not enrolled in this assessment's section.")
        if a["status"] != "published":
            raise HTTPException(status_code=400, detail=f"Assessment is currently '{a['status']}' and not open for entry.")

        if not a.get("is_open_access"):
            _check_attendance_eligibility(conn, a, current_user["id"])

        now = _now_utc()
        w_start = _parse_iso(a["window_start"])
        w_end = _parse_iso(a["window_end"])
        if w_start and now < w_start:
            raise HTTPException(status_code=400, detail=f"Assessment window has not opened yet (opens {a['window_start']}).")
        if w_end and now > w_end:
            raise HTTPException(status_code=400, detail=f"Assessment window closed at {a['window_end']}.")

        accomm = _get_student_accommodations(conn, a["id"], current_user["id"])
        _check_seb_compliance(request, a, accomm)

        attempts = conn.execute(
            "SELECT id, attempt_number, status FROM attempts WHERE assessment_id = ? AND student_user_id = ? ORDER BY attempt_number",
            (a["id"], current_user["id"]),
        ).fetchall()
        in_prog = next((x for x in attempts if x["status"] == "in_progress"), None)
        if not in_prog and len(attempts) >= a["max_attempts"]:
            raise HTTPException(status_code=400, detail=f"Maximum attempts ({a['max_attempts']}) exhausted.")

        return {
            "eligible": True,
            "assessment": a,
            "accommodations": accomm,
            "attempts_used": len(attempts),
            "resumable_attempt_id": in_prog["id"] if in_prog else None,
        }


@router.post("/assessments/{assessment_id}/start")
def start_or_resume_attempt(assessment_id: int, request: Request, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        sp = conn.execute("SELECT section_id FROM student_profiles WHERE user_id = ?", (current_user["id"],)).fetchone()
        row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Assessment not found")
        a = dict(row)
        if not a.get("is_open_access"):
            if not sp or sp["section_id"] != a["section_id"]:
                raise HTTPException(status_code=403, detail="Not enrolled in this assessment's section.")
        if a["status"] != "published":
            raise HTTPException(status_code=400, detail="Assessment is not live.")

        if not a.get("is_open_access"):
            _check_attendance_eligibility(conn, a, current_user["id"])

        now = _now_utc()
        w_start = _parse_iso(a["window_start"])
        w_end = _parse_iso(a["window_end"])
        if w_start and now < w_start:
            raise HTTPException(status_code=400, detail="Exam window not open yet.")
        if w_end and now > w_end:
            raise HTTPException(status_code=400, detail="Exam window has closed.")

        accomm = _get_student_accommodations(conn, assessment_id, current_user["id"])
        _check_seb_compliance(request, a, accomm)

        existing = conn.execute(
            """
            SELECT * FROM attempts
            WHERE assessment_id = ? AND student_user_id = ?
            ORDER BY attempt_number ASC
            """,
            (assessment_id, current_user["id"]),
        ).fetchall()

        in_prog = next((dict(x) for x in existing if x["status"] == "in_progress"), None)
        questions_raw = [
            dict(q)
            for q in conn.execute("SELECT * FROM questions WHERE assessment_id = ? ORDER BY order_index", (assessment_id,)).fetchall()
        ]
        if not questions_raw:
            raise HTTPException(status_code=400, detail="Assessment has no questions configured.")

        if in_prog:
            attempt = in_prog
            q_order = json.loads(attempt["question_order_json"] or "[]")
        else:
            if len(existing) >= a["max_attempts"]:
                raise HTTPException(status_code=400, detail="Maximum attempts reached.")
            attempt_num = len(existing) + 1
            extra_factor = 1.0 + (accomm["extra_time_pct"] / 100.0)
            effective_mins = max(1, round(a["duration_minutes"] * extra_factor))
            expires_at = (now + timedelta(minutes=effective_mins)).isoformat()

            q_ids = [q["id"] for q in questions_raw]
            if a["shuffle_questions"]:
                random.shuffle(q_ids)
            q_order = q_ids
            ua = request.headers.get("User-Agent", "")[:140]
            cur = conn.execute(
                """
                INSERT INTO attempts (
                    assessment_id, student_user_id, attempt_number, status,
                    started_at, expires_at, last_heartbeat_at, current_question_index,
                    question_order_json, max_score, device_info
                ) VALUES (?, ?, ?, 'in_progress', ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    assessment_id,
                    current_user["id"],
                    attempt_num,
                    now.isoformat(),
                    expires_at,
                    now.isoformat(),
                    json.dumps(q_order),
                    sum(float(q["marks"]) for q in questions_raw),
                    ua,
                ),
            )
            attempt = dict(conn.execute("SELECT * FROM attempts WHERE id = ?", (cur.lastrowid,)).fetchone())

        q_by_id = {q["id"]: q for q in questions_raw}
        ordered_questions = []
        for idx, qid in enumerate(q_order):
            q = q_by_id.get(qid)
            if not q:
                continue
            opts = json.loads(q["options_json"] or "[]")
            if a["shuffle_options"] and q["question_type"] in ("mcq", "multi_select") and len(opts) > 1:
                rng = random.Random(f"{attempt['id']}-{qid}")
                opts = opts[:]
                rng.shuffle(opts)
            q_per_sec = int(q.get("per_question_seconds") or 0) or int(a.get("per_question_seconds") or 0)
            if q_per_sec > 0:
                q_per_sec = round(q_per_sec * (1.0 + accomm["extra_time_pct"] / 100.0))
            ordered_questions.append({
                "id": q["id"],
                "display_index": idx,
                "question_type": q["question_type"],
                "difficulty": q.get("difficulty", "medium"),
                "topic": q.get("topic", ""),
                "per_question_seconds": q_per_sec,
                "prompt": q["prompt"],
                "options": opts,
                "marks": q["marks"],
                "code_language": q["code_language"],
                "starter_code": q["starter_code"],
            })

        saved_answers = {
            str(r["question_id"]): json.loads(r["answer_json"] or "null")
            for r in conn.execute("SELECT question_id, answer_json FROM attempt_answers WHERE attempt_id = ?", (attempt["id"],)).fetchall()
        }
        policy = dict(conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone())

        effective_per_q = 0
        if a["per_question_seconds"] > 0:
            effective_per_q = round(a["per_question_seconds"] * (1.0 + accomm["extra_time_pct"] / 100.0))

        return {
            "attempt": attempt,
            "assessment": {
                **a,
                "effective_per_question_seconds": effective_per_q,
            },
            "accommodations": accomm,
            "policy": {
                "heartbeat_interval_seconds": policy["heartbeat_interval_seconds"],
                "offline_sync_enabled": bool(policy["offline_sync_enabled"] and a["offline_cache_allowed"]),
                "block_clipboard_shortcuts": bool(a["block_clipboard_shortcuts"]),
                "require_fullscreen": bool(a["require_fullscreen"]),
            },
            "questions": ordered_questions,
            "saved_answers": saved_answers,
        }


@router.post("/attempts/{attempt_id}/heartbeat")
def save_heartbeat(attempt_id: int, payload: HeartbeatRequest, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        attempt = conn.execute(
            "SELECT * FROM attempts WHERE id = ? AND student_user_id = ?",
            (attempt_id, current_user["id"]),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")
        if attempt["status"] != "in_progress":
            return {"status": attempt["status"], "locked": True}

        assessment = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (attempt["assessment_id"],)).fetchone())
        exp_dt = _parse_iso(attempt["expires_at"])
        if exp_dt and _now_utc() >= exp_dt:
            finalized = _finalize_and_score_attempt(conn, attempt_id, assessment, "auto_submitted")
            return {"status": finalized["status"], "auto_submitted": True, "reason": "Timer expired"}

        q_order = json.loads(attempt["question_order_json"] or "[]")
        cur_idx = int(attempt["current_question_index"])
        req_idx = min(payload.current_question_index, max(0, len(q_order) - 1))

        # Enforce forward-only linear lock on backend
        if not assessment["allow_backward_nav"] and req_idx < cur_idx:
            raise HTTPException(status_code=400, detail="Backward navigation is disabled for this assessment.")

        for qid_str, val in payload.answers.items():
            try:
                qid = int(qid_str)
            except ValueError:
                continue
            if not assessment["allow_backward_nav"] and qid in q_order:
                q_pos = q_order.index(qid)
                if q_pos < cur_idx:
                    continue
            conn.execute(
                """
                INSERT INTO attempt_answers (attempt_id, question_id, answer_json, updated_at)
                VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(attempt_id, question_id) DO UPDATE SET
                    answer_json = excluded.answer_json,
                    updated_at = datetime('now')
                """,
                (attempt_id, qid, json.dumps(val)),
            )

        sync_inc = 1 if payload.offline_synced else 0
        conn.execute(
            """
            UPDATE attempts
            SET current_question_index = ?,
                last_heartbeat_at = ?,
                offline_sync_count = offline_sync_count + ?
            WHERE id = ?
            """,
            (max(cur_idx, req_idx) if not assessment["allow_backward_nav"] else req_idx, _now_utc().isoformat(), sync_inc, attempt_id),
        )
        return {"status": "in_progress", "saved_at": _now_utc().isoformat(), "offline_synced": payload.offline_synced}


@router.post("/attempts/{attempt_id}/violation")
def report_violation(attempt_id: int, payload: ViolationReportRequest, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        attempt = conn.execute(
            "SELECT * FROM attempts WHERE id = ? AND student_user_id = ?",
            (attempt_id, current_user["id"]),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")
        if attempt["status"] != "in_progress":
            return {"action": "already_closed", "status": attempt["status"], "violation_count": attempt["violation_count"]}

        assessment = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (attempt["assessment_id"],)).fetchone())
        accomm = _get_student_accommodations(conn, assessment["id"], current_user["id"])

        new_count = int(attempt["violation_count"]) + 1
        threshold = int(assessment["warning_threshold"])
        if accomm["reduced_proctoring"]:
            threshold = threshold * 2

        consequence = assessment["violation_consequence"]
        if new_count < threshold:
            severity = "warning"
            action = "warning"
            message = f"Proctoring Warning {new_count}/{threshold}: {payload.event_type.replace('_', ' ')} detected."
        elif new_count == threshold:
            severity = "final_warning"
            action = "final_warning"
            message = (
                f"FINAL WARNING ({new_count}/{threshold}): Next violation will trigger '{consequence.replace('_', ' ')}'."
            )
        else:
            severity = "critical_auto_submit"
            if consequence == "auto_submit":
                action = "auto_submitted"
                message = "Warning threshold exceeded. Assessment automatically submitted and flagged for review."
            elif consequence == "lock_and_flag":
                action = "flagged_locked"
                message = "Warning threshold exceeded. Session locked and flagged for Teacher/Admin review."
            else:
                action = "flagged_continue"
                message = "Warning threshold exceeded. Attempt flagged for Teacher/Admin review."

        conn.execute(
            """
            INSERT INTO violation_logs (attempt_id, assessment_id, student_user_id, event_type, severity, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (attempt_id, assessment["id"], current_user["id"], payload.event_type, severity, json.dumps(payload.metadata)),
        )

        is_flagged = 1 if new_count >= threshold else attempt["is_flagged"]
        flag_reason = f"Exceeded warning threshold ({new_count}/{threshold}) via {payload.event_type}" if new_count > threshold else attempt["flag_reason"]

        conn.execute(
            "UPDATE attempts SET violation_count = ?, is_flagged = ?, flag_reason = ? WHERE id = ?",
            (new_count, is_flagged, flag_reason, attempt_id),
        )

        if action in ("auto_submitted", "flagged_locked"):
            _finalize_and_score_attempt(conn, attempt_id, assessment, action)

        return {
            "action": action,
            "severity": severity,
            "violation_count": new_count,
            "threshold": threshold,
            "message": message,
        }


@router.post("/attempts/{attempt_id}/network-event")
def record_network_event(attempt_id: int, payload: NetworkEventRequest, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        attempt = conn.execute(
            "SELECT * FROM attempts WHERE id = ? AND student_user_id = ?",
            (attempt_id, current_user["id"]),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")
        conn.execute(
            """
            INSERT INTO network_events (attempt_id, assessment_id, student_user_id, event_type, offline_seconds)
            VALUES (?, ?, ?, ?, ?)
            """,
            (attempt_id, attempt["assessment_id"], current_user["id"], payload.event_type, payload.offline_seconds),
        )
        if payload.event_type == "disconnected":
            conn.execute(
                "UPDATE attempts SET connection_status = 'disconnected', last_disconnect_at = datetime('now') WHERE id = ?",
                (attempt_id,),
            )
        else:
            conn.execute(
                "UPDATE attempts SET connection_status = 'connected', last_reconnect_at = datetime('now') WHERE id = ?",
                (attempt_id,),
            )
        return {"ok": True, "event_type": payload.event_type}


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: int, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        attempt = conn.execute(
            "SELECT * FROM attempts WHERE id = ? AND student_user_id = ?",
            (attempt_id, current_user["id"]),
        ).fetchone()
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found")
        if attempt["status"] != "in_progress":
            return {"attempt": dict(attempt)}
        assessment = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (attempt["assessment_id"],)).fetchone())
        finalized = _finalize_and_score_attempt(conn, attempt_id, assessment, "submitted")
    sync_tables_to_mongodb(["attempts", "attempt_answers"])
    return {"attempt": finalized}


@router.get("/assessments/{assessment_id}/result")
def get_student_result(assessment_id: int, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        assessment_row = conn.execute(
            """
            SELECT a.*, sub.code AS subject_code, sub.name AS subject_name,
                   sec.name AS section_name, c.name AS class_name
            FROM assessments a
            JOIN subjects sub ON sub.id = a.subject_id
            JOIN sections sec ON sec.id = a.section_id
            JOIN classes c ON c.id = sec.class_id
            WHERE a.id = ?
            """,
            (assessment_id,),
        ).fetchone()
        if not assessment_row:
            raise HTTPException(status_code=404, detail="Assessment not found")
        assessment = dict(assessment_row)
        policy = dict(conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone())

        attempts = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM attempts
                WHERE assessment_id = ? AND student_user_id = ?
                ORDER BY attempt_number ASC
                """,
                (assessment_id, current_user["id"]),
            ).fetchall()
        ]
        if not attempts:
            raise HTTPException(status_code=404, detail="No attempts found for this assessment")

        latest = attempts[-1]
        results_visible = _are_results_visible(assessment, latest)
        if not results_visible:
            return {
                "results_released": False,
                "result_release_mode": assessment["result_release_mode"],
                "result_release_at": assessment["result_release_at"],
                "attempts": [{"attempt_number": a["attempt_number"], "status": a["status"], "submitted_at": a["submitted_at"]} for a in attempts],
            }

        official_pct = _compute_official_score(attempts, assessment["score_policy"])
        show_key = _is_answer_key_visible(assessment, results_visible)

        breakdown = []
        if show_key:
            breakdown = [
                {
                    "question_id": r["id"],
                    "question_type": r["question_type"],
                    "prompt": r["prompt"],
                    "options": json.loads(r["options_json"] or "[]"),
                    "correct_answer": json.loads(r["correct_answer_json"] or "null"),
                    "student_answer": json.loads(r["answer_json"] or "null"),
                    "marks": r["marks"],
                    "marks_awarded": r["marks_awarded"] or 0,
                    "is_correct": r["is_correct"],
                    "explanation": r["explanation"] if assessment["show_explanations"] else "",
                    "teacher_feedback": r["teacher_feedback"] or "",
                }
                for r in conn.execute(
                    """
                    SELECT q.*, aa.answer_json, aa.marks_awarded, aa.is_correct, aa.teacher_feedback
                    FROM questions q
                    LEFT JOIN attempt_answers aa ON aa.question_id = q.id AND aa.attempt_id = ?
                    WHERE q.assessment_id = ?
                    ORDER BY q.order_index
                    """,
                    (latest["id"], assessment_id),
                ).fetchall()
            ]

        leaderboard = []
        my_rank = None
        if policy["global_leaderboard_enabled"] and assessment["show_leaderboard"]:
            all_att = conn.execute(
                """
                SELECT att.student_user_id, u.full_name, sp.roll_number, att.percentage
                FROM attempts att
                JOIN users u ON u.id = att.student_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE att.assessment_id = ? AND att.status != 'in_progress'
                ORDER BY att.attempt_number ASC
                """,
                (assessment_id,),
            ).fetchall()
            grouped: Dict[int, list] = {}
            for row in all_att:
                grouped.setdefault(row["student_user_id"], []).append(dict(row))
            board = []
            for sid, items in grouped.items():
                if assessment["score_policy"] == "latest":
                    score = items[-1]["percentage"]
                elif assessment["score_policy"] == "average":
                    score = sum(i["percentage"] for i in items) / len(items)
                else:
                    score = max(i["percentage"] for i in items)
                board.append({
                    "student_user_id": sid,
                    "student_name": items[0]["full_name"],
                    "roll_number": items[0]["roll_number"],
                    "percentage": round(score, 1),
                    "is_me": sid == current_user["id"],
                })
            board.sort(key=lambda x: x["percentage"], reverse=True)
            for idx, entry in enumerate(board, start=1):
                entry["rank"] = idx
                if entry["is_me"]:
                    my_rank = idx
            leaderboard = board[:10]

        summary_rows = conn.execute(
            """
            SELECT q.id, aa.answer_json, aa.is_correct
            FROM questions q
            LEFT JOIN attempt_answers aa ON aa.question_id = q.id AND aa.attempt_id = ?
            WHERE q.assessment_id = ?
            """,
            (latest["id"], assessment_id),
        ).fetchall()
        correct_count = 0
        incorrect_count = 0
        unanswered_count = 0
        for sr in summary_rows:
            ans_val = json.loads(sr["answer_json"] or "null") if sr["answer_json"] else None
            if ans_val is None or ans_val == "" or ans_val == []:
                unanswered_count += 1
            elif sr["is_correct"] == 1:
                correct_count += 1
            elif sr["is_correct"] == 0:
                incorrect_count += 1

        return {
            "results_released": True,
            "assessment": assessment,
            "attempts": attempts,
            "official_percentage": official_pct,
            "passed": (official_pct or 0) >= assessment["pass_marks"],
            "correct_count": correct_count,
            "incorrect_count": incorrect_count,
            "unanswered_count": unanswered_count,
            "show_answer_key": show_key,
            "breakdown": breakdown,
            "leaderboard_enabled": bool(policy["global_leaderboard_enabled"] and assessment["show_leaderboard"]),
            "my_rank": my_rank,
            "leaderboard": leaderboard,
            "allow_scorecard_pdf": bool(policy["allow_student_scorecard_pdf"]),
        }


@router.get("/assessments/{assessment_id}/scorecard.pdf")
def download_student_scorecard_pdf(assessment_id: int, current_user: dict = Depends(student_only)):
    with db_session() as conn:
        policy = conn.execute("SELECT allow_student_scorecard_pdf, institution_name FROM institutional_policies WHERE id = 1").fetchone()
        if policy and not policy["allow_student_scorecard_pdf"]:
            raise HTTPException(status_code=403, detail="Student PDF scorecard downloads are disabled.")
        assessment = conn.execute(
            """
            SELECT a.*, sub.code AS subject_code, sub.name AS subject_name
            FROM assessments a JOIN subjects sub ON sub.id = a.subject_id
            WHERE a.id = ?
            """,
            (assessment_id,),
        ).fetchone()
        if not assessment:
            raise HTTPException(status_code=404, detail="Assessment not found")
        attempts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM attempts WHERE assessment_id = ? AND student_user_id = ? ORDER BY attempt_number",
                (assessment_id, current_user["id"]),
            ).fetchall()
        ]
        if not attempts or not _are_results_visible(dict(assessment), attempts[-1]):
            raise HTTPException(status_code=403, detail="Results have not been released yet.")
        sp = conn.execute("SELECT roll_number FROM student_profiles WHERE user_id = ?", (current_user["id"],)).fetchone()

    official = _compute_official_score(attempts, assessment["score_policy"])
    lines = [
        f"Student: {current_user['full_name']} ({sp['roll_number'] if sp else ''})",
        f"Subject: {assessment['subject_code']} - {assessment['subject_name']}",
        f"Score Policy: {assessment['score_policy'].upper()} | Official Percentage: {official}%",
        f"Status: {'PASSED' if (official or 0) >= assessment['pass_marks'] else 'NEEDS REVIEW'} (Pass Mark: {assessment['pass_marks']}%)",
        "",
        "Attempt History:",
    ] + [
        f"  Attempt #{a['attempt_number']}: {round(a['total_score'],2)}/{round(a['max_score'],2)} ({round(a['percentage'],1)}%) | {a['status']} | Violations: {a['violation_count']}"
        for a in attempts
    ]
    pdf_bytes = build_pdf_summary_bytes(
        f"{policy['institution_name'] if policy else 'Institution'} - Official Scorecard",
        f"Assessment: {assessment['title']}",
        lines,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="scorecard_{assessment_id}.pdf"'},
    )
