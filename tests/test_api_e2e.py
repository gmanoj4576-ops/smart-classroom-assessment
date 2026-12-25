import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

# Point DB to an isolated temporary file before importing app modules
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["ASSESSMENT_DB_PATH"] = os.path.join(_TMP_DIR.name, "test_platform.db")
os.environ["DISABLE_MONGO_SYNC"] = "1"
os.environ["DISABLE_EXTERNAL_AI"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.seed import seed_database  # noqa: E402


class TestInstitutionalPlatformE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed_database(force=True)
        cls.client = TestClient(app)

    def _login(self, identifier: str, password: str) -> str:
        resp = self.client.post("/api/auth/login", json={"identifier": identifier, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["access_token"]

    def _auth(self, token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def test_01_strict_three_roles_rbac_enforcement(self):
        admin_tok = self._login("admin@aurelia.edu", "Admin@2026")
        teacher_tok = self._login("ananya.sharma@aurelia.edu", "Teach@101")
        student_tok = self._login("aarav.mehta@aurelia.edu", "Pass@001")

        # Student cannot access Admin or Teacher endpoints
        self.assertEqual(self.client.get("/api/admin/analytics", headers=self._auth(student_tok)).status_code, 403)
        self.assertEqual(self.client.get("/api/teacher/assessments", headers=self._auth(student_tok)).status_code, 403)

        # Teacher cannot access Admin endpoints
        self.assertEqual(self.client.get("/api/admin/policies", headers=self._auth(teacher_tok)).status_code, 403)

        # Admin cannot access Student exam endpoint
        self.assertEqual(self.client.get("/api/student/dashboard", headers=self._auth(admin_tok)).status_code, 403)

        # Demo endpoint advertises strictly 3 roles
        demo = self.client.get("/api/auth/demo-accounts").json()
        self.assertEqual([r["role"] for r in demo["strict_roles"]], ["admin_teacher", "teacher", "student"])

    def test_02_admin_hierarchy_policies_roster_and_retention(self):
        tok = self._login("admin@aurelia.edu", "Admin@2026")
        hdr = self._auth(tok)

        # Create a new subject and map/update institutional policies
        h = self.client.get("/api/admin/hierarchy", headers=hdr).json()
        self.assertGreaterEqual(len(h["departments"]), 2)
        self.assertGreaterEqual(len(h["sections"]), 3)

        policies = self.client.get("/api/admin/policies", headers=hdr).json()
        policies["warning_threshold"] = 3
        policies["retention_days"] = 365
        policies["auto_archive_after_days"] = 180
        upd = self.client.put("/api/admin/policies", headers=hdr, json={
            "institution_name": policies["institution_name"],
            "default_duration_minutes": policies["default_duration_minutes"],
            "default_per_question_seconds": policies["default_per_question_seconds"],
            "default_allow_backward_nav": bool(policies["default_allow_backward_nav"]),
            "default_max_attempts": policies["default_max_attempts"],
            "default_score_policy": policies["default_score_policy"],
            "warning_threshold": 3,
            "violation_consequence": policies["violation_consequence"],
            "default_result_release_mode": policies["default_result_release_mode"],
            "default_show_answer_key": policies["default_show_answer_key"],
            "default_show_explanations": bool(policies["default_show_explanations"]),
            "global_leaderboard_enabled": bool(policies["global_leaderboard_enabled"]),
            "allow_admin_exports": bool(policies["allow_admin_exports"]),
            "allow_teacher_exports": bool(policies["allow_teacher_exports"]),
            "allow_student_scorecard_pdf": bool(policies["allow_student_scorecard_pdf"]),
            "retention_days": 365,
            "auto_archive_after_days": 180,
            "allow_accessibility_overrides": bool(policies["allow_accessibility_overrides"]),
            "offline_sync_enabled": bool(policies["offline_sync_enabled"]),
            "heartbeat_interval_seconds": policies["heartbeat_interval_seconds"],
            "require_fullscreen": bool(policies["require_fullscreen"]),
            "block_clipboard_shortcuts": bool(policies["block_clipboard_shortcuts"]),
            "require_seb_or_kiosk": bool(policies["require_seb_or_kiosk"]),
            "single_active_session": bool(policies["single_active_session"]),
            "allowed_browser_families": policies["allowed_browser_families"],
            "whatsapp_cloud_phone_id": policies["whatsapp_cloud_phone_id"],
            "whatsapp_cloud_token_masked": policies["whatsapp_cloud_token_masked"],
            "whatsapp_auto_publish": bool(policies["whatsapp_auto_publish"]),
            "whatsapp_auto_results": bool(policies["whatsapp_auto_results"]),
        })
        self.assertEqual(upd.status_code, 200, upd.text)

        # Download CSV & XLSX templates
        self.assertEqual(self.client.get("/api/admin/roster/template?roster_type=student&fmt=xlsx", headers=hdr).status_code, 200)
        self.assertEqual(self.client.get("/api/admin/roster/template?roster_type=teacher&fmt=csv", headers=hdr).status_code, 200)

        # Upload CSV with 1 valid student and 1 invalid/duplicate student
        csv_payload = (
            "roll_number,full_name,email,phone,department_code,programme_code,class_year,section_name,guardian_phone,extra_time_pct,reduced_proctoring,screen_reader_mode\n"
            "CS2026-099,Neha Verma,neha.verma@aurelia.edu,+91-9811112222,CSE,BTECH-CSE,2,A,+91-9811119999,25,1,0\n"
            "CS2026-001,Duplicate Roll,aarav.mehta@aurelia.edu,+91-9811113333,CSE,BTECH-CSE,2,A,+91-9811119998,0,0,0\n"
        ).encode("utf-8")
        up = self.client.post(
            "/api/admin/roster/upload",
            headers=hdr,
            data={"roster_type": "student"},
            files={"file": ("students.csv", csv_payload, "text/csv")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        rep = up.json()
        self.assertEqual(rep["inserted_rows"], 1)
        self.assertEqual(rep["error_rows"], 1)

        # Retention sweep & institutional exports
        ret = self.client.post("/api/admin/retention/run", headers=hdr)
        self.assertEqual(ret.status_code, 200)
        for fmt in ("csv", "xlsx", "pdf"):
            exp = self.client.get(f"/api/admin/exports/institutional?fmt={fmt}", headers=hdr)
            self.assertEqual(exp.status_code, 200)
            self.assertGreater(len(exp.content), 20)

    def test_03_full_exam_lifecycle_qr_whatsapp_proctoring_grading_release(self):
        teacher_tok = self._login("ananya.sharma@aurelia.edu", "Teach@101")
        t_hdr = self._auth(teacher_tok)

        asg = self.client.get("/api/teacher/assignments", headers=t_hdr).json()["assignments"][0]
        now = datetime.now(timezone.utc)
        create_payload = {
            "title": "E2E Verification Exam",
            "description": "Tests linear lock, proctoring, WhatsApp QR, grading, and result release.",
            "subject_id": asg["subject_id"],
            "section_id": asg["section_id"],
            "term_id": asg["term_id"],
            "window_start": (now - timedelta(minutes=10)).isoformat(),
            "window_end": (now + timedelta(hours=2)).isoformat(),
            "duration_minutes": 20,
            "per_question_seconds": 60,
            "allow_backward_nav": False,
            "shuffle_questions": False,
            "shuffle_options": False,
            "max_attempts": 2,
            "score_policy": "highest",
            "warning_threshold": 2,
            "violation_consequence": "auto_submit",
            "result_release_mode": "manual",
            "show_answer_key": "after_release",
            "show_explanations": True,
            "show_leaderboard": True,
            "require_fullscreen": True,
            "block_clipboard_shortcuts": True,
            "require_seb_or_kiosk": True,
            "offline_cache_allowed": True,
            "pass_marks": 40,
            "questions": [
                {
                    "order_index": 0,
                    "question_type": "mcq",
                    "prompt": "2 + 2 = ?",
                    "options": ["3", "4", "5"],
                    "correct_answer": "4",
                    "explanation": "Basic arithmetic",
                    "marks": 2,
                },
                {
                    "order_index": 1,
                    "question_type": "short_answer",
                    "prompt": "Why use binary search?",
                    "options": [],
                    "correct_answer": "O(log n) lookup on sorted arrays",
                    "explanation": "Halves search space each step.",
                    "marks": 3,
                },
            ],
        }
        created = self.client.post("/api/teacher/assessments", headers=t_hdr, json=create_payload)
        self.assertEqual(created.status_code, 200, created.text)
        aid = created.json()["id"]

        # Publish & verify auto-generated QR + WhatsApp dispatch
        pub = self.client.post(f"/api/teacher/assessments/{aid}/publish?auto_share_whatsapp=true", headers=t_hdr)
        self.assertEqual(pub.status_code, 200, pub.text)
        pub_json = pub.json()
        access_code = pub_json["assessment"]["access_code"]
        self.assertIsNotNone(pub_json["whatsapp_dispatch"])
        self.assertEqual(pub_json["whatsapp_dispatch"]["event_type"], "exam_published_qr")

        # QR endpoints serve valid PNG & SVG
        self.assertEqual(self.client.get(f"/api/assessments/{aid}/qr.png").status_code, 200)
        self.assertEqual(self.client.get(f"/api/assessments/{aid}/qr.svg").status_code, 200)

        # Student attempts to join WITHOUT SEB header -> blocked (Requirement #15)
        student_tok = self._login("aarav.mehta@aurelia.edu", "Pass@001")
        s_hdr = self._auth(student_tok)
        blocked_join = self.client.get(f"/api/student/join/{access_code}", headers=s_hdr)
        self.assertEqual(blocked_join.status_code, 403)

        # Student joins WITH SEB header -> eligible
        s_seb_hdr = {**s_hdr, "X-SafeExamBrowser": "verified"}
        ok_join = self.client.get(f"/api/student/join/{access_code}", headers=s_seb_hdr)
        self.assertEqual(ok_join.status_code, 200)
        self.assertTrue(ok_join.json()["eligible"])

        # Start exam
        started = self.client.post(f"/api/student/assessments/{aid}/start", headers=s_seb_hdr)
        self.assertEqual(started.status_code, 200, started.text)
        bundle = started.json()
        attempt_id = bundle["attempt"]["id"]
        q0_id = bundle["questions"][0]["id"]
        q1_id = bundle["questions"][1]["id"]

        # Heartbeat advance to index 1 with offline sync flag
        hb1 = self.client.post(
            f"/api/student/attempts/{attempt_id}/heartbeat",
            headers=s_hdr,
            json={"current_question_index": 1, "answers": {str(q0_id): "4", str(q1_id): "O(log n) sorted search"}, "offline_synced": True},
        )
        self.assertEqual(hb1.status_code, 200)

        # Attempt backward navigation to index 0 when allow_backward_nav=False -> rejected
        hb_back = self.client.post(
            f"/api/student/attempts/{attempt_id}/heartbeat",
            headers=s_hdr,
            json={"current_question_index": 0, "answers": {}},
        )
        self.assertEqual(hb_back.status_code, 400)

        # Anti-cheating progressive escalation (threshold = 2):
        # Violation 1 -> warning; Violation 2 -> final_warning; Violation 3 -> auto_submitted
        v1 = self.client.post(f"/api/student/attempts/{attempt_id}/violation", headers=s_hdr, json={"event_type": "tab_switch", "metadata": {}}).json()
        self.assertEqual(v1["action"], "warning")
        v2 = self.client.post(f"/api/student/attempts/{attempt_id}/violation", headers=s_hdr, json={"event_type": "window_blur", "metadata": {}}).json()
        self.assertEqual(v2["action"], "final_warning")
        v3 = self.client.post(f"/api/student/attempts/{attempt_id}/violation", headers=s_hdr, json={"event_type": "fullscreen_exit", "metadata": {}}).json()
        self.assertEqual(v3["action"], "auto_submitted")

        # Teacher grades subjective question & releases results -> auto WhatsApp result_released dispatch
        grade_resp = self.client.post(
            f"/api/teacher/assessments/{aid}/attempts/{attempt_id}/grade",
            headers=t_hdr,
            json={"grades": [{"question_id": q1_id, "marks_awarded": 3, "teacher_feedback": "Spot on"}]},
        )
        self.assertEqual(grade_resp.status_code, 200)
        self.assertEqual(grade_resp.json()["attempt"]["percentage"], 100.0)

        rel = self.client.post(f"/api/teacher/assessments/{aid}/release-results?auto_share_whatsapp=true", headers=t_hdr)
        self.assertEqual(rel.status_code, 200)
        self.assertEqual(rel.json()["whatsapp_dispatch"]["event_type"], "result_released")

        # Student views result, answer key, leaderboard & downloads PDF scorecard
        res_view = self.client.get(f"/api/student/assessments/{aid}/result", headers=s_hdr).json()
        self.assertTrue(res_view["results_released"])
        self.assertTrue(res_view["show_answer_key"])
        self.assertEqual(res_view["official_percentage"], 100.0)
        self.assertEqual(res_view["my_rank"], 1)

        pdf_sc = self.client.get(f"/api/student/assessments/{aid}/scorecard.pdf", headers=s_hdr)
        self.assertEqual(pdf_sc.status_code, 200)
        self.assertTrue(pdf_sc.content.startswith(b"%PDF-1.4"))

        # Teacher exports CSV/XLSX/PDF
        for fmt in ("csv", "xlsx", "pdf"):
            texp = self.client.get(f"/api/teacher/assessments/{aid}/export?fmt={fmt}", headers=t_hdr)
            self.assertEqual(texp.status_code, 200)

    def test_04_role_selector_signup_and_google_auth(self):
        # 1. Role mismatch on login must fail with 403
        bad = self.client.post(
            "/api/auth/login",
            json={"identifier": "aarav.mehta@aurelia.edu", "password": "Pass@001", "selected_role": "teacher"},
        )
        self.assertEqual(bad.status_code, 403)

        # Matching selected_role succeeds
        ok = self.client.post(
            "/api/auth/login",
            json={"identifier": "aarav.mehta@aurelia.edu", "password": "Pass@001", "selected_role": "student"},
        )
        self.assertEqual(ok.status_code, 200)

        # 2. Public hierarchy for signup page
        pub = self.client.get("/api/auth/public-hierarchy").json()
        dept_id = pub["departments"][0]["id"]
        prog_id = pub["programmes"][0]["id"]
        cls_id = pub["classes"][0]["id"]
        sec_id = pub["sections"][0]["id"]

        # 3. Google login for unknown email returns needs_signup=True
        g_new = self.client.post(
            "/api/auth/google-login",
            json={
                "selected_role": "student",
                "email": "riya.google@gmail.com",
                "full_name": "Riya Google",
                "google_uid": "goog-uid-999",
            },
        )
        self.assertEqual(g_new.status_code, 200)
        self.assertTrue(g_new.json()["needs_signup"])

        # 4. Complete Google Account signup with role, name, and institutional details
        g_signup = self.client.post(
            "/api/auth/signup",
            json={
                "role": "student",
                "auth_provider": "google_firebase",
                "full_name": "Riya Google",
                "email": "riya.google@gmail.com",
                "phone": "+91-9876511111",
                "google_uid": "goog-uid-999",
                "roll_number": "CS2026-501",
                "department_id": dept_id,
                "programme_id": prog_id,
                "class_id": cls_id,
                "section_id": sec_id,
                "guardian_phone": "+91-9876522222",
            },
        )
        self.assertEqual(g_signup.status_code, 200, g_signup.text)
        self.assertEqual(g_signup.json()["user"]["role"], "student")
        self.assertEqual(g_signup.json()["user"]["auth_provider"], "google_firebase")

        # 5. Subsequent Google login with matching role succeeds; mismatched role fails
        g_bad_role = self.client.post(
            "/api/auth/google-login",
            json={"selected_role": "admin_teacher", "email": "riya.google@gmail.com", "google_uid": "goog-uid-999"},
        )
        self.assertEqual(g_bad_role.status_code, 403)

        g_ok = self.client.post(
            "/api/auth/google-login",
            json={"selected_role": "student", "email": "riya.google@gmail.com", "google_uid": "goog-uid-999"},
        )
        self.assertEqual(g_ok.status_code, 200)
        self.assertIn("access_token", g_ok.json())

        # 6. Email/password signup for a Teacher
        t_signup = self.client.post(
            "/api/auth/signup",
            json={
                "role": "teacher",
                "auth_provider": "local",
                "full_name": "Prof. Kunal Verma",
                "email": "kunal.verma@aurelia.edu",
                "password": "Password123!",
                "phone": "+91-9876533333",
                "employee_id": "FAC-888",
                "department_id": dept_id,
                "designation": "Professor",
            },
        )
        self.assertEqual(t_signup.status_code, 200, t_signup.text)
        self.assertEqual(t_signup.json()["user"]["role"], "teacher")

    def test_05_ai_material_generation_attendance_pin_and_network_events(self):
        import io
        import zipfile

        t_tok = self._login("ananya.sharma@aurelia.edu", "Teach@101")
        t_hdr = self._auth(t_tok)

        # Teacher dashboard stats
        tdash = self.client.get("/api/teacher/dashboard", headers=t_hdr)
        self.assertEqual(tdash.status_code, 200)
        self.assertGreaterEqual(tdash.json()["assigned_classes_count"], 1)

        # Build an in-memory PPTX slide archive and upload as teaching material
        pptx_buf = io.BytesIO()
        with zipfile.ZipFile(pptx_buf, "w") as zf:
            zf.writestr(
                "ppt/slides/slide1.xml",
                '<?xml version="1.0"?><p:sld xmlns:p="http://p" xmlns:a="http://a"><a:t>Binary Search Trees maintain sorted keys and support O(log n) lookup when balanced. Red-Black Trees enforce color invariants to guarantee logarithmic height.</a:t></p:sld>',
            )
        up_mat = self.client.post(
            "/api/teacher/materials/upload",
            headers=t_hdr,
            data={"title": "Lecture 7 Trees"},
            files={"file": ("trees.pptx", pptx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
        )
        self.assertEqual(up_mat.status_code, 200, up_mat.text)
        mat_id = up_mat.json()["material"]["id"]

        # AI Question Generation from uploaded PPTX
        ai_res = self.client.post(
            "/api/teacher/ai/generate-questions",
            headers=t_hdr,
            json={
                "material_ids": [mat_id],
                "topic": "Binary Search Trees",
                "num_questions": 4,
                "difficulty": "mixed",
                "question_types": ["mcq", "true_false"],
                "marks_per_question": 2,
                "per_question_seconds": 30,
            },
        )
        self.assertEqual(ai_res.status_code, 200, ai_res.text)
        gen_qs = ai_res.json()["questions"]
        self.assertEqual(len(gen_qs), 4)
        self.assertTrue(ai_res.json()["approval_required"])

        # Teacher approves & creates assessment with AI-generated MCQ & True/False questions
        asg = self.client.get("/api/teacher/assignments", headers=t_hdr).json()["assignments"][0]
        now = datetime.now(timezone.utc)
        created = self.client.post(
            "/api/teacher/assessments",
            headers=t_hdr,
            json={
                "title": "AI Grounded Trees Quiz",
                "description": "Tests attendance gate, PIN join, True/False & network logs",
                "subject_id": asg["subject_id"],
                "section_id": asg["section_id"],
                "term_id": asg["term_id"],
                "window_start": (now - timedelta(minutes=5)).isoformat(),
                "window_end": (now + timedelta(hours=2)).isoformat(),
                "duration_minutes": 15,
                "per_question_seconds": 30,
                "allow_backward_nav": True,
                "shuffle_questions": False,
                "shuffle_options": False,
                "max_attempts": 1,
                "questions": gen_qs,
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        aid = created.json()["id"]

        pub = self.client.post(f"/api/teacher/assessments/{aid}/publish?auto_share_whatsapp=false", headers=t_hdr)
        self.assertEqual(pub.status_code, 200)
        pin = pub.json()["assessment_pin"]
        self.assertEqual(len(pin), 6)

        # Mark Aarav (cs2026-001) ABSENT on this assessment
        att_get = self.client.get(f"/api/teacher/assessments/{aid}/attendance", headers=t_hdr).json()
        aarav_row = next(r for r in att_get["roster"] if r["roll_number"] == "CS2026-001")
        records = [
            {"student_user_id": r["student_user_id"], "status": "absent" if r["roll_number"] == "CS2026-001" else "present"}
            for r in att_get["roster"]
        ]
        att_save = self.client.post(
            f"/api/teacher/assessments/{aid}/attendance",
            headers=t_hdr,
            json={"records": records, "finalize": True},
        )
        self.assertEqual(att_save.status_code, 200)

        # Absent student is blocked from joining by PIN, while general dashboard still works
        s_tok = self._login("aarav.mehta@aurelia.edu", "Pass@001")
        s_hdr = self._auth(s_tok)
        self.assertEqual(self.client.get("/api/student/dashboard", headers=s_hdr).status_code, 200)
        blocked = self.client.get(f"/api/student/join/{pin}", headers=s_hdr)
        self.assertEqual(blocked.status_code, 403)

        # Post-finalization correction without reason fails; with reason succeeds
        no_reason = self.client.post(
            f"/api/teacher/assessments/{aid}/attendance",
            headers=t_hdr,
            json={"records": [{"student_user_id": aarav_row["student_user_id"], "status": "present"}], "finalize": True, "correction_reason": ""},
        )
        self.assertEqual(no_reason.status_code, 400)

        with_reason = self.client.post(
            f"/api/teacher/assessments/{aid}/attendance",
            headers=t_hdr,
            json={"records": [{"student_user_id": aarav_row["student_user_id"], "status": "present"}], "finalize": True, "correction_reason": "Verified late arrival"},
        )
        self.assertEqual(with_reason.status_code, 200)

        # Now student joins by PIN & takes exam
        ok_join = self.client.get(f"/api/student/join/{pin}", headers=s_hdr)
        self.assertEqual(ok_join.status_code, 200)
        start = self.client.post(f"/api/student/assessments/{aid}/start", headers=s_hdr).json()
        attempt_id = start["attempt"]["id"]

        # Record network disconnect & reconnect without creating a cheating violation
        self.assertEqual(
            self.client.post(f"/api/student/attempts/{attempt_id}/network-event", headers=s_hdr, json={"event_type": "disconnected", "offline_seconds": 0}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/student/attempts/{attempt_id}/network-event", headers=s_hdr, json={"event_type": "reconnected", "offline_seconds": 4}).status_code,
            200,
        )

        # Answer first question correctly, leave rest blank, submit
        q0 = start["questions"][0]
        corr0 = gen_qs[0]["correct_answer"]
        self.client.post(
            f"/api/student/attempts/{attempt_id}/heartbeat",
            headers=s_hdr,
            json={"current_question_index": 0, "answers": {str(q0["id"]): corr0}},
        )
        sub = self.client.post(f"/api/student/attempts/{attempt_id}/submit", headers=s_hdr)
        self.assertEqual(sub.status_code, 200)
        self.assertEqual(sub.json()["attempt"]["violation_count"], 0)

        # Teacher monitor shows live counts + network events + releases results
        mon = self.client.get(f"/api/teacher/assessments/{aid}/monitor", headers=t_hdr).json()
        self.assertEqual(mon["live_counts"]["submitted_students"], 1)
        self.assertEqual(len(mon["network_events"]), 2)
        self.client.post(f"/api/teacher/assessments/{aid}/release-results?auto_share_whatsapp=false", headers=t_hdr)

        res = self.client.get(f"/api/student/assessments/{aid}/result", headers=s_hdr).json()
        self.assertEqual(res["correct_count"], 1)
        self.assertEqual(res["unanswered_count"], 3)

    def test_06_admin_crud_toggle_and_password_reset(self):
        a_tok = self._login("admin@aurelia.edu", "Admin@2026")
        a_hdr = self._auth(a_tok)
        h = self.client.get("/api/admin/hierarchy", headers=a_hdr).json()

        # Create, edit, and delete a department
        dept = self.client.post("/api/admin/departments", headers=a_hdr, json={"code": "CHEM", "name": "Chemistry", "head_name": "Dr. A"}).json()
        upd = self.client.put(f"/api/admin/departments/{dept['id']}", headers=a_hdr, json={"code": "CHEM", "name": "Applied Chemistry", "head_name": "Dr. B"})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["name"], "Applied Chemistry")
        self.assertEqual(self.client.delete(f"/api/admin/departments/{dept['id']}", headers=a_hdr).status_code, 200)

        # Create individual student, deactivate, reactivate, reset password
        stu = self.client.post(
            "/api/admin/users/student",
            headers=a_hdr,
            json={
                "roll_number": "CS2026-777",
                "full_name": "Arjun Test",
                "email": "arjun.test@aurelia.edu",
                "phone": "+91-9876540000",
                "department_id": h["departments"][0]["id"],
                "programme_id": h["programmes"][0]["id"],
                "class_id": h["classes"][0]["id"],
                "section_id": h["sections"][0]["id"],
                "password": "OldPass@1",
            },
        )
        self.assertEqual(stu.status_code, 200)
        uid = stu.json()["id"]

        self.assertEqual(self.client.post(f"/api/admin/users/{uid}/toggle-active", headers=a_hdr).json()["is_active"], False)
        self.assertEqual(self.client.post("/api/auth/login", json={"identifier": "arjun.test@aurelia.edu", "password": "OldPass@1"}).status_code, 401)
        self.assertEqual(self.client.post(f"/api/admin/users/{uid}/toggle-active", headers=a_hdr).json()["is_active"], True)
        self.assertEqual(self.client.post(f"/api/admin/users/{uid}/reset-password", headers=a_hdr, json={"new_password": "NewPass@2"}).status_code, 200)
        self._login("arjun.test@aurelia.edu", "NewPass@2")
        self.assertGreaterEqual(len(self.client.get("/api/admin/activity-logs", headers=a_hdr).json()["logs"]), 3)

    def test_07_pdf_ai_natural_english_signup_no_admin_and_custom_creds(self):
        import zlib

        # 1. Public signup rejects admin_teacher role
        bad_admin = self.client.post(
            "/api/auth/signup",
            json={
                "role": "admin_teacher",
                "auth_provider": "local",
                "full_name": "Unauthorized Admin",
                "email": "fake.admin@aurelia.edu",
                "password": "Password123!",
            },
        )
        self.assertIn(bad_admin.status_code, (403, 422))

        # 2. Admin provisions student with explicit custom username & password in a section
        # and creates teacher assigned to a class & subject
        a_hdr = self._auth(self._login("admin@aurelia.edu", "Admin@2026"))
        h = self.client.get("/api/admin/hierarchy", headers=a_hdr).json()
        stu = self.client.post(
            "/api/admin/users/student",
            headers=a_hdr,
            json={
                "roll_number": "CS2026-888",
                "username": "sara.sec_a",
                "full_name": "Sara Khan",
                "email": "sara.khan@aurelia.edu",
                "department_id": h["departments"][0]["id"],
                "programme_id": h["programmes"][0]["id"],
                "class_id": h["classes"][0]["id"],
                "section_id": h["sections"][0]["id"],
                "password": "SaraCustom#2026",
            },
        )
        self.assertEqual(stu.status_code, 200, stu.text)
        self.assertEqual(stu.json()["username"], "sara.sec_a")
        self._login("sara.sec_a", "SaraCustom#2026")

        tea = self.client.post(
            "/api/admin/users/teacher",
            headers=a_hdr,
            json={
                "employee_id": "FAC-889",
                "username": "prof.nair",
                "full_name": "Prof. Vikram Nair",
                "email": "vikram.nair@aurelia.edu",
                "department_id": h["departments"][0]["id"],
                "password": "NairTeach#2026",
                "assigned_section_id": h["sections"][0]["id"],
                "assigned_subject_id": h["subjects"][0]["id"],
            },
        )
        self.assertEqual(tea.status_code, 200, tea.text)
        t_tok = self._login("prof.nair", "NairTeach#2026")
        t_hdr = self._auth(t_tok)
        self.assertEqual(len(self.client.get("/api/teacher/assignments", headers=t_hdr).json()["assignments"]), 1)

        # 3. Upload a compressed FlateDecode PDF document and verify natural-English AI questions
        pdf_stream_body = (
            b"BT\n/F1 12 Tf\n72 720 Td\n"
            b"(A Hash Table is a data structure that maps keys to values using a hash function.) Tj\nT*\n"
            b"(Linear Probing is a collision resolution technique that checks sequential slots.) Tj\nT*\n"
            b"(A Binary Heap supports O(log n) insertion and minimum element extraction.) Tj\nT*\n"
            b"(Breadth-First Search uses a FIFO queue to explore graph vertices level by level.) Tj\n"
            b"ET\n"
        )
        compressed = zlib.compress(pdf_stream_body)
        fake_pdf = b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(compressed)).encode() + b" /Filter /FlateDecode >>\nstream\n" + compressed + b"\nendstream\nendobj\n%%EOF"

        up = self.client.post(
            "/api/teacher/materials/upload",
            headers=t_hdr,
            data={"title": "PDF Hashing Notes"},
            files={"file": ("hashing_notes.pdf", fake_pdf, "application/pdf")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        mat = up.json()["material"]
        self.assertIn("Hash Table", mat["extracted_text"])

        ai = self.client.post(
            "/api/teacher/ai/generate-questions",
            headers=t_hdr,
            json={
                "material_ids": [mat["id"]],
                "num_questions": 4,
                "difficulty": "medium",
                "question_types": ["mcq", "true_false"],
                "marks_per_question": 2,
                "per_question_seconds": 45,
            },
        )
        self.assertEqual(ai.status_code, 200, ai.text)
        qs = ai.json()["questions"]
        self.assertEqual(len(qs), 4)
        for q in qs:
            self.assertNotIn("________", q["prompt"])
            self.assertNotIn("FlateDecode", q["prompt"])
            self.assertTrue(len(q["prompt"]) > 20)

    def test_08_unassigned_teacher_open_exam_and_profile_features(self):
        # 1) Sign up an unassigned teacher directly (no class assignments yet)
        admin_tok = self._login("admin@aurelia.edu", "Admin@2026")
        new_teacher_res = self.client.post(
            "/api/auth/signup",
            json={
                "role": "teacher",
                "username": "unassigned.prof",
                "email": "unassigned@aurelia.edu",
                "full_name": "Prof. Unassigned",
                "password": "Teacher@2026",
                "employee_id": "FAC-999",
                "department_id": 1,
                "designation": "Visiting Lecturer",
            },
        )
        self.assertEqual(new_teacher_res.status_code, 200, new_teacher_res.text)

        # 2) Unassigned teacher logs in & sees empty assignments but populated all_sections/all_subjects
        ut_tok = self._login("unassigned@aurelia.edu", "Teacher@2026")
        asg_res = self.client.get("/api/teacher/assignments", headers=self._auth(ut_tok))
        self.assertEqual(asg_res.status_code, 200, asg_res.text)
        asg_data = asg_res.json()
        self.assertEqual(len(asg_data["assignments"]), 0)
        self.assertTrue(len(asg_data["all_sections"]) > 0)
        self.assertTrue(len(asg_data["all_subjects"]) > 0)

        sec_id = asg_data["all_sections"][0]["section_id"]
        sub_id = asg_data["all_subjects"][0]["subject_id"]
        term_id = asg_data["all_sections"][0]["term_id"] or 1
        now = datetime.now(timezone.utc)

        # 3) Unassigned teacher creates & publishes an open-access assessment
        create_res = self.client.post(
            "/api/teacher/assessments",
            headers=self._auth(ut_tok),
            json={
                "title": "Open Recap Quiz",
                "description": "Open to all students via PIN/QR",
                "subject_id": sub_id,
                "section_id": sec_id,
                "term_id": term_id,
                "is_open_access": True,
                "assessment_date": now.date().isoformat(),
                "start_time": "10:00",
                "window_start": (now - timedelta(minutes=10)).isoformat(),
                "window_end": (now + timedelta(days=2)).isoformat(),
                "duration_minutes": 15,
                "questions": [
                    {
                        "question_type": "mcq",
                        "difficulty": "easy",
                        "topic": "Recap",
                        "prompt": "What does HTTP 200 represent?",
                        "options": ["OK", "Not Found", "Server Error", "Redirect"],
                        "correct_answer": "OK",
                        "explanation": "200 OK indicates success.",
                        "marks": 2,
                        "order_index": 0,
                    }
                ],
            },
        )
        self.assertEqual(create_res.status_code, 200, create_res.text)
        aid = create_res.json()["id"]

        pub_res = self.client.post(
            f"/api/teacher/assessments/{aid}/publish?auto_share_whatsapp=false",
            headers=self._auth(ut_tok),
        )
        self.assertEqual(pub_res.status_code, 200, pub_res.text)
        pin = pub_res.json()["assessment_pin"]

        # 4) Student joins and starts open-access assessment using PIN
        stu_tok = self._login("aarav.mehta@aurelia.edu", "Pass@001")
        join_res = self.client.get(f"/api/student/join/{pin}", headers=self._auth(stu_tok))
        self.assertEqual(join_res.status_code, 200, join_res.text)
        self.assertEqual(join_res.json()["assessment"]["id"], aid)

        start_res = self.client.post(
            f"/api/student/assessments/{aid}/start",
            headers=self._auth(stu_tok),
        )
        self.assertEqual(start_res.status_code, 200, start_res.text)

        # 5) Profile GET/PUT & change password + admin sync endpoint
        for tok in (admin_tok, ut_tok, stu_tok):
            p_res = self.client.get("/api/auth/profile", headers=self._auth(tok))
            self.assertEqual(p_res.status_code, 200, p_res.text)
            self.assertIn("stats", p_res.json())

        upd_res = self.client.put(
            "/api/auth/profile",
            headers=self._auth(ut_tok),
            json={"full_name": "Prof. Unassigned Updated", "designation": "Senior Lecturer"},
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)
        self.assertEqual(upd_res.json()["user"]["full_name"], "Prof. Unassigned Updated")

        pw_res = self.client.post(
            "/api/auth/change-password",
            headers=self._auth(ut_tok),
            json={"current_password": "Teacher@2026", "new_password": "Teacher@2027"},
        )
        self.assertEqual(pw_res.status_code, 200, pw_res.text)
        ut_tok2 = self._login("unassigned@aurelia.edu", "Teacher@2027")
        self.assertTrue(bool(ut_tok2))

        sync_res = self.client.post("/api/admin/sync-mongodb", headers=self._auth(admin_tok))
        self.assertEqual(sync_res.status_code, 200, sync_res.text)

    def test_09_xlsx_material_upload_and_ai_generation(self):
        import io
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "DBMS Concepts"
        ws.append(["Concept", "Explanation"])
        ws.append(["Normalization", "Normalization eliminates redundant data and prevents update anomalies in relational tables."])
        ws.append(["Primary Key", "A primary key uniquely identifies every row in a database table and cannot be null."])
        ws.append(["Foreign Key", "A foreign key enforces referential integrity between two related database tables."])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        t_tok = self._login("ananya.sharma@aurelia.edu", "Teach@101")
        up = self.client.post(
            "/api/teacher/materials/upload",
            headers=self._auth(t_tok),
            data={"title": "DBMS Sheet"},
            files={"file": ("dbms.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        mat = up.json()["material"]
        self.assertEqual(mat["file_type"], "xlsx")
        self.assertGreater(mat["word_count"], 10)

        gen = self.client.post(
            "/api/teacher/ai/generate-questions",
            headers=self._auth(t_tok),
            json={
                "material_ids": [mat["id"]],
                "topic": "Database Systems",
                "num_questions": 3,
                "difficulty": "medium",
                "question_types": ["mcq", "true_false"],
            },
        )
        self.assertEqual(gen.status_code, 200, gen.text)
        self.assertEqual(gen.json().get("deleted_materials"), 1)
        qs = gen.json()["questions"]
        self.assertEqual(len(qs), 3)
        self.assertEqual(len({q["prompt"].lower() for q in qs}), len(qs), "Duplicate question prompts generated!")
        combined_prompts = " ".join(q["prompt"].lower() for q in qs)
        self.assertTrue(
            "normalization" in combined_prompts or "primary key" in combined_prompts or "foreign key" in combined_prompts or "database" in combined_prompts,
            f"Expected DBMS questions grounded in uploaded sheet, got: {combined_prompts}",
        )
        for q in qs:
            if q["question_type"] == "mcq":
                self.assertEqual(len(q["options"]), 4)
                self.assertEqual(len({o.lower() for o in q["options"]}), 4)
                for opt in q["options"]:
                    self.assertNotIn("none of the", opt.lower())
                    self.assertNotIn("unrelated", opt.lower())

        # Ensure unrelated subject (Biology mentioning "process") NEVER triggers OS/Thread questions
        bio_gen = self.client.post(
            "/api/teacher/ai/generate-questions",
            headers=self._auth(t_tok),
            json={
                "raw_notes": "Photosynthesis is the process by which green plants convert sunlight into chemical energy. Chlorophyll absorbs light energy in chloroplasts.",
                "topic": "Photosynthesis",
                "num_questions": 2,
                "difficulty": "medium",
                "question_types": ["mcq", "true_false"],
            },
        )
        self.assertEqual(bio_gen.status_code, 200, bio_gen.text)
        bio_prompts = " ".join(q["prompt"].lower() for q in bio_gen.json()["questions"])
        self.assertNotIn("thread", bio_prompts)
        self.assertNotIn("os kernel", bio_prompts)
        self.assertTrue("photosynthesis" in bio_prompts or "chlorophyll" in bio_prompts, bio_prompts)

    def test_10_chatgpt_gemini_text_and_docx_import(self):
        import io
        import zipfile

        t_tok = self._login("ananya.sharma@aurelia.edu", "Teach@101")
        sample_qa = (
            "Q1. Why does an index speed up SELECT queries in SQL?\n"
            "A) It deletes duplicate rows automatically\n"
            "B) It maintains a sorted lookup structure (such as a B-Tree) pointing to table rows\n"
            "C) It disables ACID transactions\n"
            "D) It converts foreign keys into text columns\n"
            "Answer: B\n"
            "Explanation: Indexes allow logarithmic lookup instead of full table scans.\n\n"
            "Q2. True or False: Normalization increases update anomalies.\n"
            "Answer: False\n"
            "Explanation: Normalization reduces redundancy and prevents update anomalies.\n"
        )
        res_txt = self.client.post(
            "/api/teacher/ai/import-text",
            headers=self._auth(t_tok),
            json={"raw_text": sample_qa, "marks_per_question": 2, "topic": "SQL"},
        )
        self.assertEqual(res_txt.status_code, 200, res_txt.text)
        qs = res_txt.json()["questions"]
        self.assertEqual(len(qs), 2)
        self.assertEqual(qs[0]["question_type"], "mcq")
        self.assertEqual(qs[0]["correct_answer"], "It maintains a sorted lookup structure (such as a B-Tree) pointing to table rows")
        self.assertEqual(qs[1]["question_type"], "true_false")
        self.assertEqual(qs[1]["correct_answer"], "False")

        # Also test Word (.docx) upload import
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in sample_qa.splitlines() if line.strip())
            + "</w:body></w:document>"
        )
        docx_buf = io.BytesIO()
        with zipfile.ZipFile(docx_buf, "w") as zf:
            zf.writestr("word/document.xml", doc_xml)
        docx_buf.seek(0)

        res_file = self.client.post(
            "/api/teacher/ai/import-file",
            headers=self._auth(t_tok),
            data={"marks_per_question": "3", "topic": "SQL"},
            files={"file": ("chatgpt_questions.docx", docx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        self.assertEqual(res_file.status_code, 200, res_file.text)
        self.assertEqual(res_file.json()["count"], 2)


if __name__ == "__main__":
    unittest.main()
