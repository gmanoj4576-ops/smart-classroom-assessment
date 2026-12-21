import re
import secrets
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.config import COOKIE_NAME, FIREBASE_WEB_CONFIG, STRICT_ROLES
from app.database import db_session
from app.schemas import ChangePasswordRequest, GoogleLoginRequest, LoginRequest, ProfileUpdateRequest, SignupRequest
from app.services.mongo_service import (
    check_mongo_health,
    fetch_and_cache_user_from_mongodb,
    restore_tables_from_mongodb,
    sync_tables_to_mongodb,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _enrich_user_profile(conn, user: dict) -> dict:
    profile = dict(user)
    profile.pop("password_hash", None)
    profile.pop("active_session_jti", None)
    role = profile["role"]
    if role == "teacher":
        tp = conn.execute(
            """
            SELECT tp.*, d.code AS department_code, d.name AS department_name
            FROM teacher_profiles tp
            LEFT JOIN departments d ON d.id = tp.department_id
            WHERE tp.user_id = ?
            """,
            (user["id"],),
        ).fetchone()
        profile["teacher_profile"] = dict(tp) if tp else None
    elif role == "student":
        sp = conn.execute(
            """
            SELECT sp.*, d.code AS department_code, d.name AS department_name,
                   p.code AS programme_code, p.name AS programme_name,
                   c.name AS class_name, c.year_number, sec.name AS section_name
            FROM student_profiles sp
            LEFT JOIN departments d ON d.id = sp.department_id
            LEFT JOIN programmes p ON p.id = sp.programme_id
            LEFT JOIN classes c ON c.id = sp.class_id
            LEFT JOIN sections sec ON sec.id = sp.section_id
            WHERE sp.user_id = ?
            """,
            (user["id"],),
        ).fetchone()
        profile["student_profile"] = dict(sp) if sp else None
    return profile


def _issue_session_response(conn, user_row: dict, response: Response) -> dict:
    jti = secrets.token_hex(16)
    conn.execute(
        "UPDATE users SET active_session_jti = ?, updated_at = datetime('now') WHERE id = ?",
        (jti, user_row["id"]),
    )
    token = create_access_token(user_row["id"], user_row["role"], jti)
    profile = _enrich_user_profile(conn, user_row)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=24 * 3600,
    )
    return {"access_token": token, "token_type": "bearer", "user": profile}


def _verify_firebase_or_google_token(
    id_token: Optional[str],
    firebase_api_key: Optional[str],
    fallback_email: Optional[str],
    fallback_name: Optional[str],
    fallback_uid: Optional[str],
) -> tuple[str, str, str]:
    api_key = (firebase_api_key or FIREBASE_WEB_CONFIG.get("apiKey") or "").strip()
    if id_token and api_key:
        try:
            resp = httpx.post(
                f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}",
                json={"idToken": id_token},
                timeout=6.0,
            )
            if resp.is_success:
                users = resp.json().get("users") or []
                if users:
                    u = users[0]
                    return (
                        str(u.get("email", "")).strip().lower(),
                        str(u.get("displayName") or fallback_name or u.get("email", "").split("@")[0]).strip(),
                        str(u.get("localId") or fallback_uid or "").strip(),
                    )
            raise HTTPException(status_code=401, detail="Firebase ID token verification failed.")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=401, detail=f"Firebase token check failed: {exc}")

    if id_token:
        try:
            resp = httpx.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": id_token},
                timeout=5.0,
            )
            if resp.is_success:
                info = resp.json()
                return (
                    str(info.get("email", "")).strip().lower(),
                    str(info.get("name") or fallback_name or "").strip(),
                    str(info.get("sub") or fallback_uid or "").strip(),
                )
        except Exception:
            pass

    email = (fallback_email or "").strip().lower()
    if not email or not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="A valid Google email address is required.")
    name = (fallback_name or email.split("@")[0]).strip()
    uid = (fallback_uid or f"google-demo-{secrets.token_hex(6)}").strip()
    return email, name, uid


@router.post("/login")
def login(payload: LoginRequest, response: Response):
    ident = payload.identifier.strip().lower()
    with db_session() as conn:
        user = conn.execute(
            """
            SELECT * FROM users
            WHERE (LOWER(username) = ? OR LOWER(email) = ?) AND is_active = 1
            """,
            (ident, ident),
        ).fetchone()
    if not user:
        if fetch_and_cache_user_from_mongodb(ident):
            with db_session() as conn:
                user = conn.execute(
                    "SELECT * FROM users WHERE (LOWER(username) = ? OR LOWER(email) = ?) AND is_active = 1",
                    (ident, ident),
                ).fetchone()
    with db_session() as conn:
        if not user or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid institutional credentials")
        if user["role"] not in STRICT_ROLES:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unsupported role")
        if payload.selected_role and user["role"] != payload.selected_role:
            role_labels = {"admin_teacher": "Admin Teacher", "teacher": "Teacher", "student": "Student"}
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role mismatch: This account belongs to '{role_labels.get(user['role'], user['role'])}', not '{role_labels.get(payload.selected_role, payload.selected_role)}'.",
            )
        return _issue_session_response(conn, dict(user), response)


@router.post("/google-login")
def google_login(payload: GoogleLoginRequest, response: Response):
    email, full_name, google_uid = _verify_firebase_or_google_token(
        payload.id_token,
        payload.firebase_api_key,
        payload.email,
        payload.full_name,
        payload.google_uid,
    )
    with db_session() as conn:
        user = conn.execute(
            """
            SELECT * FROM users
            WHERE (LOWER(email) = ? OR (google_uid IS NOT NULL AND google_uid = ?)) AND is_active = 1
            """,
            (email, google_uid),
        ).fetchone()
    if not user:
        if fetch_and_cache_user_from_mongodb(email) or (google_uid and fetch_and_cache_user_from_mongodb(google_uid)):
            with db_session() as conn:
                user = conn.execute(
                    "SELECT * FROM users WHERE (LOWER(email) = ? OR (google_uid IS NOT NULL AND google_uid = ?)) AND is_active = 1",
                    (email, google_uid),
                ).fetchone()
    with db_session() as conn:
        if not user:
            return {
                "needs_signup": True,
                "email": email,
                "full_name": full_name,
                "google_uid": google_uid,
                "selected_role": payload.selected_role,
            }

        if payload.selected_role and user["role"] != payload.selected_role:
            role_labels = {"admin_teacher": "Admin Teacher", "teacher": "Teacher", "student": "Student"}
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role mismatch: Google account '{email}' is registered as '{role_labels.get(user['role'])}'. Please select '{role_labels.get(user['role'])}' to enter.",
            )

        if not user["google_uid"] and google_uid:
            conn.execute("UPDATE users SET google_uid = ?, auth_provider = 'google_firebase' WHERE id = ?", (google_uid, user["id"]))
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

        return _issue_session_response(conn, dict(user), response)


@router.post("/signup")
def signup(payload: SignupRequest, response: Response):
    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if payload.role not in ("teacher", "student"):
        raise HTTPException(status_code=403, detail="Public Sign Up is only for Student and Teacher accounts. Admin accounts are added directly by the institution.")

    google_uid = payload.google_uid
    full_name = payload.full_name.strip()
    if payload.auth_provider == "google_firebase":
        verified_email, verified_name, verified_uid = _verify_firebase_or_google_token(
            payload.id_token,
            payload.firebase_api_key,
            email,
            full_name,
            google_uid,
        )
        email = verified_email
        full_name = full_name or verified_name
        google_uid = verified_uid
        pwd_hash = hash_password(secrets.token_urlsafe(24))
    else:
        if not payload.password or len(payload.password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters for email signup.")
        pwd_hash = hash_password(payload.password)

    with db_session() as conn:
        if conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please sign in.")

        if payload.role == "student":
            roll = (payload.roll_number or "").strip().upper()
            if not roll:
                raise HTTPException(status_code=400, detail="Roll Number is required for Student signup.")
            if conn.execute("SELECT user_id FROM student_profiles WHERE UPPER(roll_number) = ?", (roll,)).fetchone():
                raise HTTPException(status_code=409, detail=f"Roll Number '{roll}' is already registered.")
            if not (payload.department_id and payload.programme_id and payload.class_id and payload.section_id):
                raise HTTPException(status_code=400, detail="Department, Programme, Class, and Section are required for Student signup.")
            sec = conn.execute("SELECT id FROM sections WHERE id = ?", (payload.section_id,)).fetchone()
            if not sec:
                raise HTTPException(status_code=400, detail="Selected Section does not exist.")
            username = roll.lower()
        elif payload.role == "teacher":
            emp_id = (payload.employee_id or "").strip().upper()
            if not emp_id:
                raise HTTPException(status_code=400, detail="Employee ID is required for Teacher signup.")
            if conn.execute("SELECT user_id FROM teacher_profiles WHERE UPPER(employee_id) = ?", (emp_id,)).fetchone():
                raise HTTPException(status_code=409, detail=f"Employee ID '{emp_id}' is already registered.")
            if not payload.department_id:
                raise HTTPException(status_code=400, detail="Department is required for Teacher signup.")
            username = emp_id.lower()
        else:
            base_u = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0].lower()) or "admin"
            username = base_u
            suffix = 1
            while conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (username,)).fetchone():
                username = f"{base_u}{suffix}"
                suffix += 1

        if conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (username,)).fetchone():
            username = f"{username}-{secrets.token_hex(2)}"

        cur = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, role, full_name, phone, auth_provider, google_uid)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (username, email, pwd_hash, payload.role, full_name, payload.phone.strip(), payload.auth_provider, google_uid),
        )
        uid = cur.lastrowid

        if payload.role == "student":
            conn.execute(
                """
                INSERT INTO student_profiles (
                    user_id, roll_number, department_id, programme_id, class_id, section_id,
                    guardian_phone, extra_time_pct, screen_reader_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    payload.roll_number.strip().upper(),
                    payload.department_id,
                    payload.programme_id,
                    payload.class_id,
                    payload.section_id,
                    payload.guardian_phone.strip(),
                    payload.extra_time_pct,
                    1 if payload.screen_reader_mode else 0,
                ),
            )
        elif payload.role == "teacher":
            conn.execute(
                """
                INSERT INTO teacher_profiles (user_id, employee_id, department_id, designation)
                VALUES (?, ?, ?, ?)
                """,
                (uid, payload.employee_id.strip().upper(), payload.department_id, payload.designation.strip() or "Assistant Professor"),
            )

        user_row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
        res = _issue_session_response(conn, user_row, response)
    sync_tables_to_mongodb(["users", "student_profiles", "teacher_profiles"])
    return res


@router.get("/public-hierarchy")
def public_hierarchy():
    restore_tables_from_mongodb(["departments", "programmes", "academic_terms", "classes", "sections", "subjects"])
    with db_session() as conn:
        departments = [dict(r) for r in conn.execute("SELECT id, code, name FROM departments ORDER BY code").fetchall()]
        programmes = [dict(r) for r in conn.execute("SELECT id, department_id, code, name FROM programmes ORDER BY code").fetchall()]
        terms = [dict(r) for r in conn.execute("SELECT id, code, name, is_current FROM academic_terms ORDER BY is_current DESC, start_date DESC").fetchall()]
        classes = [dict(r) for r in conn.execute("SELECT id, programme_id, term_id, year_number, name FROM classes ORDER BY year_number, name").fetchall()]
        sections = [dict(r) for r in conn.execute("SELECT id, class_id, name FROM sections ORDER BY name").fetchall()]
        subjects = [dict(r) for r in conn.execute("SELECT id, department_id, programme_id, class_id, code, name FROM subjects ORDER BY code").fetchall()]
    fb_enabled = bool(FIREBASE_WEB_CONFIG.get("apiKey") and FIREBASE_WEB_CONFIG.get("authDomain") and FIREBASE_WEB_CONFIG.get("projectId"))
    return {
        "departments": departments,
        "programmes": programmes,
        "terms": terms,
        "classes": classes,
        "sections": sections,
        "subjects": subjects,
        "firebase_enabled": fb_enabled,
        "firebase_config": FIREBASE_WEB_CONFIG if fb_enabled else None,
    }


@router.post("/logout")
def logout(response: Response, current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        conn.execute("UPDATE users SET active_session_jti = NULL WHERE id = ?", (current_user["id"],))
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (current_user["id"],)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        policy = conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone()
        return {
            "user": _enrich_user_profile(conn, dict(user)),
            "policy_summary": dict(policy) if policy else {},
        }


@router.get("/profile")
def get_profile(current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (current_user["id"],)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        enriched = _enrich_user_profile(conn, dict(user))
        role = enriched["role"]
        stats = {}
        if role == "admin_teacher":
            stats = {
                "departments": conn.execute("SELECT COUNT(*) AS c FROM departments").fetchone()["c"],
                "programmes": conn.execute("SELECT COUNT(*) AS c FROM programmes").fetchone()["c"],
                "classes": conn.execute("SELECT COUNT(*) AS c FROM classes").fetchone()["c"],
                "sections": conn.execute("SELECT COUNT(*) AS c FROM sections").fetchone()["c"],
                "subjects": conn.execute("SELECT COUNT(*) AS c FROM subjects").fetchone()["c"],
                "teachers": conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'teacher'").fetchone()["c"],
                "students": conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'student'").fetchone()["c"],
                "assessments": conn.execute("SELECT COUNT(*) AS c FROM assessments").fetchone()["c"],
                "attempts": conn.execute("SELECT COUNT(*) AS c FROM attempts").fetchone()["c"],
                "mongo_health": check_mongo_health(),
            }
        elif role == "teacher":
            uid = current_user["id"]
            stats = {
                "assigned_classes": conn.execute(
                    "SELECT COUNT(*) AS c FROM teacher_assignments WHERE teacher_user_id = ?", (uid,)
                ).fetchone()["c"],
                "assessments_total": conn.execute(
                    "SELECT COUNT(*) AS c FROM assessments WHERE teacher_user_id = ?", (uid,)
                ).fetchone()["c"],
                "assessments_published": conn.execute(
                    "SELECT COUNT(*) AS c FROM assessments WHERE teacher_user_id = ? AND status IN ('published', 'closed')",
                    (uid,),
                ).fetchone()["c"],
                "materials_total": conn.execute(
                    "SELECT COUNT(*) AS c FROM teaching_materials WHERE teacher_user_id = ?", (uid,)
                ).fetchone()["c"],
                "results_released": conn.execute(
                    "SELECT COUNT(*) AS c FROM assessments WHERE teacher_user_id = ? AND results_released = 1", (uid,)
                ).fetchone()["c"],
            }
        elif role == "student":
            uid = current_user["id"]
            att_row = conn.execute(
                """
                SELECT COUNT(*) AS attempts_total,
                       COALESCE(AVG(percentage), 0) AS average_pct,
                       COALESCE(MAX(percentage), 0) AS best_pct
                FROM attempts
                WHERE student_user_id = ? AND status IN ('submitted', 'auto_submitted')
                """,
                (uid,),
            ).fetchone()
            present_cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM assessment_attendance WHERE student_user_id = ? AND status = 'present'",
                (uid,),
            ).fetchone()["c"]
            stats = {
                "attempts_total": att_row["attempts_total"],
                "average_pct": round(float(att_row["average_pct"] or 0), 1),
                "best_pct": round(float(att_row["best_pct"] or 0), 1),
                "attendance_present": present_cnt,
            }
        return {"user": enriched, "stats": stats}


@router.put("/profile")
def update_profile(payload: ProfileUpdateRequest, current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    role = current_user["role"]
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if payload.full_name is not None and payload.full_name.strip():
            conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (payload.full_name.strip(), uid))
        if role == "teacher":
            if payload.designation is not None:
                conn.execute("UPDATE teacher_profiles SET designation = ? WHERE user_id = ?", (payload.designation.strip(), uid))
        elif role == "student":
            if payload.guardian_phone is not None:
                conn.execute(
                    "UPDATE student_profiles SET guardian_phone = ? WHERE user_id = ?",
                    (payload.guardian_phone.strip(), uid),
                )
            if payload.screen_reader_mode is not None:
                conn.execute(
                    "UPDATE student_profiles SET screen_reader_mode = ? WHERE user_id = ?",
                    (1 if payload.screen_reader_mode else 0, uid),
                )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        enriched = _enrich_user_profile(conn, dict(updated))
    sync_tables_to_mongodb(["users", "teacher_profiles", "student_profiles"])
    return {"ok": True, "user": enriched}


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    if len(payload.new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters")
    uid = current_user["id"]
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if not verify_password(payload.current_password, user["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(payload.new_password), uid))
    sync_tables_to_mongodb(["users"])
    return {"ok": True}


@router.get("/demo-accounts")
def demo_accounts():
    """Returns seeded demo credentials for the strictly 3 institutional login roles."""
    return {
        "strict_roles": [
            {
                "role": "admin_teacher",
                "label": "Admin Teacher",
                "username": "admin.director",
                "email": "admin@aurelia.edu",
                "password": "Admin@2026",
                "scope": "Institution hierarchy, WhatsApp groups, bulk rosters, 15 policies, analytics & retention",
            },
            {
                "role": "teacher",
                "label": "Teacher",
                "username": "fac-101",
                "email": "ananya.sharma@aurelia.edu",
                "password": "Teach@101",
                "scope": "Exam authoring, QR & WhatsApp publish, live proctoring monitor, grading & result release",
            },
            {
                "role": "student",
                "label": "Student",
                "username": "cs2026-001",
                "email": "aarav.mehta@aurelia.edu",
                "password": "Pass@001",
                "scope": "QR/portal entry, timed exams with offline sync & proctoring, scorecards & answer keys",
            },
        ]
    }
