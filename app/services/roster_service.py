"""
Bulk Student & Teacher roster template generation (.csv / .xlsx),
schema validation, duplicate/conflict detection, and credential provisioning.
"""

import csv
import io
import json
import re
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from app.auth import hash_password
from app.database import db_session

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9\-\s]{8,18}$")

STUDENT_COLUMNS = [
    "roll_number",
    "full_name",
    "email",
    "phone",
    "department_code",
    "programme_code",
    "class_year",
    "section_name",
    "guardian_phone",
    "extra_time_pct",
    "reduced_proctoring",
    "screen_reader_mode",
]

TEACHER_COLUMNS = [
    "employee_id",
    "full_name",
    "email",
    "phone",
    "department_code",
    "designation",
    "assigned_subject_code",
    "assigned_section_name",
    "assigned_class_year",
    "assigned_programme_code",
]


def _sample_row(roster_type: str) -> List[Any]:
    if roster_type == "student":
        return [
            "CS2026-101",
            "Priya Nair",
            "priya.nair@aurelia.edu",
            "+91-9876501234",
            "CSE",
            "BTECH-CSE",
            2,
            "A",
            "+91-9876509999",
            25,
            0,
            0,
        ]
    return [
        "FAC-204",
        "Dr. Vikram Rao",
        "vikram.rao@aurelia.edu",
        "+91-9811122233",
        "CSE",
        "Associate Professor",
        "CS201",
        "A",
        2,
        "BTECH-CSE",
    ]


def generate_roster_template_csv(roster_type: str) -> bytes:
    cols = STUDENT_COLUMNS if roster_type == "student" else TEACHER_COLUMNS
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols)
    writer.writerow(_sample_row(roster_type))
    return buf.getvalue().encode("utf-8")


def generate_roster_template_xlsx(roster_type: str) -> bytes:
    cols = STUDENT_COLUMNS if roster_type == "student" else TEACHER_COLUMNS
    wb = Workbook()
    ws = wb.active
    ws.title = f"{roster_type.capitalize()}Roster"
    ws.append(cols)
    ws.append(_sample_row(roster_type))

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 4, 15)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _parse_upload_rows(filename: str, content: bytes) -> Tuple[List[str], List[Dict[str, Any]]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip() for h in (reader.fieldnames or [])]
        rows = [{k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k} for row in reader]
        return headers, rows
    if lower.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            return [], []
        headers = [str(h or "").strip() for h in all_rows[0]]
        rows: List[Dict[str, Any]] = []
        for raw in all_rows[1:]:
            if all(v is None or str(v).strip() == "" for v in raw):
                continue
            item: Dict[str, Any] = {}
            for idx, h in enumerate(headers):
                if not h:
                    continue
                val = raw[idx] if idx < len(raw) else ""
                item[h] = "" if val is None else str(val).strip()
            rows.append(item)
        return headers, rows
    raise ValueError("Unsupported file format. Upload a .csv or .xlsx roster file.")


def process_bulk_roster_upload(
    roster_type: str,
    filename: str,
    content: bytes,
    uploaded_by_user_id: int,
) -> Dict[str, Any]:
    expected_cols = STUDENT_COLUMNS if roster_type == "student" else TEACHER_COLUMNS
    headers, rows = _parse_upload_rows(filename, content)
    missing_cols = [c for c in expected_cols[:6] if c not in headers]
    if missing_cols:
        raise ValueError(f"Missing required template columns: {', '.join(missing_cols)}")

    errors: List[Dict[str, Any]] = []
    provisioned: List[Dict[str, Any]] = []

    with db_session() as conn:
        seen_emails = set()
        seen_ids = set()

        for idx, row in enumerate(rows, start=2):
            row_errors: List[str] = []
            full_name = str(row.get("full_name", "")).strip()
            email = str(row.get("email", "")).strip().lower()
            phone = str(row.get("phone", "")).strip()
            dept_code = str(row.get("department_code", "")).strip().upper()

            if not full_name:
                row_errors.append("full_name is required")
            if not email or not EMAIL_RE.match(email):
                row_errors.append("valid email is required")
            if phone and not PHONE_RE.match(phone):
                row_errors.append("phone format invalid (expected 8-18 digits/+/-)")

            dept = conn.execute("SELECT id FROM departments WHERE UPPER(code) = ?", (dept_code,)).fetchone()
            if not dept:
                row_errors.append(f"unknown department_code '{dept_code}'")

            if email in seen_emails:
                row_errors.append(f"duplicate email '{email}' in upload file")
            existing_email = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
            if existing_email:
                row_errors.append(f"email '{email}' already exists in institution")

            if roster_type == "student":
                roll = str(row.get("roll_number", "")).strip().upper()
                prog_code = str(row.get("programme_code", "")).strip().upper()
                class_year_raw = str(row.get("class_year", "")).strip()
                section_name = str(row.get("section_name", "")).strip().upper()
                guardian_phone = str(row.get("guardian_phone", "")).strip()

                if not roll:
                    row_errors.append("roll_number is required")
                if roll in seen_ids:
                    row_errors.append(f"duplicate roll_number '{roll}' in file")
                if conn.execute("SELECT user_id FROM student_profiles WHERE UPPER(roll_number) = ?", (roll,)).fetchone():
                    row_errors.append(f"roll_number '{roll}' already provisioned")

                try:
                    class_year = int(float(class_year_raw))
                except Exception:
                    class_year = -1
                    row_errors.append("class_year must be an integer")

                prog = conn.execute(
                    "SELECT id FROM programmes WHERE UPPER(code) = ?",
                    (prog_code,),
                ).fetchone()
                if not prog:
                    row_errors.append(f"unknown programme_code '{prog_code}'")

                cls = None
                sec = None
                if prog and class_year > 0:
                    cls = conn.execute(
                        "SELECT id FROM classes WHERE programme_id = ? AND year_number = ?",
                        (prog["id"], class_year),
                    ).fetchone()
                    if not cls:
                        row_errors.append(f"class year {class_year} not found for programme '{prog_code}'")
                if cls:
                    sec = conn.execute(
                        "SELECT id FROM sections WHERE class_id = ? AND UPPER(name) = ?",
                        (cls["id"], section_name),
                    ).fetchone()
                    if not sec:
                        row_errors.append(f"section '{section_name}' not found in {prog_code} Year {class_year}")

                try:
                    extra_time = max(0, min(200, int(float(row.get("extra_time_pct") or 0))))
                except Exception:
                    extra_time = 0
                reduced_proc = 1 if str(row.get("reduced_proctoring") or "0").strip() in ("1", "true", "True", "yes") else 0
                screen_reader = 1 if str(row.get("screen_reader_mode") or "0").strip() in ("1", "true", "True", "yes") else 0

                if row_errors:
                    errors.append({"row": idx, "identifier": roll or email, "errors": row_errors})
                    continue

                seen_emails.add(email)
                seen_ids.add(roll)
                custom_u = str(row.get("username") or "").strip().lower()
                username = custom_u or roll.lower()
                custom_p = str(row.get("password") or "").strip()
                temp_password = custom_p if len(custom_p) >= 6 else f"Pass@{roll[-4:] if len(roll) >= 4 else '2026'}"
                cur = conn.execute(
                    """
                    INSERT INTO users (username, email, password_hash, role, full_name, phone)
                    VALUES (?, ?, ?, 'student', ?, ?)
                    """,
                    (username, email, hash_password(temp_password), full_name, phone),
                )
                uid = cur.lastrowid
                conn.execute(
                    """
                    INSERT INTO student_profiles (
                        user_id, roll_number, department_id, programme_id, class_id, section_id,
                        guardian_phone, extra_time_pct, reduced_proctoring, screen_reader_mode
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, roll, dept["id"], prog["id"], cls["id"], sec["id"], guardian_phone, extra_time, reduced_proc, screen_reader),
                )
                provisioned.append({
                    "row": idx,
                    "role": "student",
                    "identifier": roll,
                    "username": username,
                    "email": email,
                    "temp_password": temp_password,
                })
            else:
                emp_id = str(row.get("employee_id", "")).strip().upper()
                designation = str(row.get("designation", "Assistant Professor")).strip() or "Assistant Professor"
                subj_code = str(row.get("assigned_subject_code", "")).strip().upper()
                sec_name = str(row.get("assigned_section_name", "")).strip().upper()
                cls_year_raw = str(row.get("assigned_class_year", "")).strip()
                prog_code = str(row.get("assigned_programme_code", "")).strip().upper()

                if not emp_id:
                    row_errors.append("employee_id is required")
                if emp_id in seen_ids:
                    row_errors.append(f"duplicate employee_id '{emp_id}' in file")
                if conn.execute("SELECT user_id FROM teacher_profiles WHERE UPPER(employee_id) = ?", (emp_id,)).fetchone():
                    row_errors.append(f"employee_id '{emp_id}' already provisioned")

                subj = None
                sec = None
                if subj_code:
                    subj = conn.execute("SELECT id, class_id FROM subjects WHERE UPPER(code) = ?", (subj_code,)).fetchone()
                    if not subj:
                        row_errors.append(f"unknown assigned_subject_code '{subj_code}'")
                    elif sec_name:
                        sec = conn.execute(
                            "SELECT id FROM sections WHERE class_id = ? AND UPPER(name) = ?",
                            (subj["class_id"], sec_name),
                        ).fetchone()
                        if not sec:
                            row_errors.append(f"section '{sec_name}' not found for subject '{subj_code}'")

                if row_errors:
                    errors.append({"row": idx, "identifier": emp_id or email, "errors": row_errors})
                    continue

                seen_emails.add(email)
                seen_ids.add(emp_id)
                custom_u = str(row.get("username") or "").strip().lower()
                username = custom_u or emp_id.lower()
                custom_p = str(row.get("password") or "").strip()
                temp_password = custom_p if len(custom_p) >= 6 else f"Teach@{emp_id[-3:] if len(emp_id) >= 3 else '2026'}"
                cur = conn.execute(
                    """
                    INSERT INTO users (username, email, password_hash, role, full_name, phone)
                    VALUES (?, ?, ?, 'teacher', ?, ?)
                    """,
                    (username, email, hash_password(temp_password), full_name, phone),
                )
                uid = cur.lastrowid
                conn.execute(
                    """
                    INSERT INTO teacher_profiles (user_id, employee_id, department_id, designation)
                    VALUES (?, ?, ?, ?)
                    """,
                    (uid, emp_id, dept["id"], designation),
                )
                if subj and sec:
                    term = conn.execute("SELECT id FROM academic_terms WHERE is_current = 1 LIMIT 1").fetchone()
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id)
                        VALUES (?, ?, ?, ?)
                        """,
                        (uid, sec["id"], subj["id"], term["id"] if term else None),
                    )
                provisioned.append({
                    "row": idx,
                    "role": "teacher",
                    "identifier": emp_id,
                    "username": username,
                    "email": email,
                    "temp_password": temp_password,
                })

        conn.execute(
            """
            INSERT INTO roster_import_logs (
                uploaded_by_user_id, roster_type, filename, total_rows, inserted_rows, error_rows, report_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uploaded_by_user_id,
                roster_type,
                filename,
                len(rows),
                len(provisioned),
                len(errors),
                json.dumps({"provisioned": provisioned, "errors": errors}),
            ),
        )

    return {
        "roster_type": roster_type,
        "filename": filename,
        "total_rows": len(rows),
        "inserted_rows": len(provisioned),
        "error_rows": len(errors),
        "provisioned": provisioned,
        "errors": errors,
    }
