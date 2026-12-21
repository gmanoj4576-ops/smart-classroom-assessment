"""
Realistic institutional seed data so all 3 roles (Admin Teacher, Teacher, Student)
can log in and test the entire examination lifecycle immediately.
"""

import json
from datetime import datetime, timedelta, timezone

from app.auth import hash_password
from app.database import db_session, init_db
from app.services.whatsapp_service import dispatch_whatsapp_event


def seed_database(force: bool = False, include_demo_data: bool = True) -> None:
    init_db()
    with db_session() as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        if existing > 0 and not force:
            return

        if force:
            for tbl in (
                "activity_logs", "network_events", "assessment_attendance", "teaching_materials",
                "retention_audit_logs", "roster_import_logs", "whatsapp_dispatches",
                "violation_logs", "attempt_answers", "attempts", "assessment_accommodations",
                "questions", "assessments", "whatsapp_groups", "teacher_assignments",
                "student_profiles", "teacher_profiles", "subjects", "sections",
                "classes", "academic_terms", "programmes", "departments", "users",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            conn.execute("DELETE FROM sqlite_sequence")

        # 1. Academic Hierarchy
        cse_id = conn.execute(
            "INSERT INTO departments (code, name, head_name) VALUES (?, ?, ?)",
            ("CSE", "Computer Science & Engineering", "Dr. Nandini Kulkarni"),
        ).lastrowid
        ece_id = conn.execute(
            "INSERT INTO departments (code, name, head_name) VALUES (?, ?, ?)",
            ("ECE", "Electronics & Communication Engineering", "Dr. Arvind Subramanian"),
        ).lastrowid

        btech_cse_id = conn.execute(
            "INSERT INTO programmes (department_id, code, name, duration_years) VALUES (?, ?, ?, ?)",
            (cse_id, "BTECH-CSE", "B.Tech Computer Science & Engineering", 4),
        ).lastrowid
        btech_ece_id = conn.execute(
            "INSERT INTO programmes (department_id, code, name, duration_years) VALUES (?, ?, ?, ?)",
            (ece_id, "BTECH-ECE", "B.Tech Electronics & Communication", 4),
        ).lastrowid

        term_id = conn.execute(
            "INSERT INTO academic_terms (code, name, start_date, end_date, is_current) VALUES (?, ?, ?, ?, 1)",
            ("2026-ODD", "Odd Semester 2026-27", "2026-08-01", "2026-12-20"),
        ).lastrowid

        cse_y2_id = conn.execute(
            "INSERT INTO classes (programme_id, term_id, year_number, name) VALUES (?, ?, ?, ?)",
            (btech_cse_id, term_id, 2, "B.Tech CSE Year 2"),
        ).lastrowid
        ece_y2_id = conn.execute(
            "INSERT INTO classes (programme_id, term_id, year_number, name) VALUES (?, ?, ?, ?)",
            (btech_ece_id, term_id, 2, "B.Tech ECE Year 2"),
        ).lastrowid

        cse_sec_a = conn.execute(
            "INSERT INTO sections (class_id, name, capacity) VALUES (?, ?, ?)",
            (cse_y2_id, "A", 60),
        ).lastrowid
        cse_sec_b = conn.execute(
            "INSERT INTO sections (class_id, name, capacity) VALUES (?, ?, ?)",
            (cse_y2_id, "B", 60),
        ).lastrowid
        ece_sec_a = conn.execute(
            "INSERT INTO sections (class_id, name, capacity) VALUES (?, ?, ?)",
            (ece_y2_id, "A", 60),
        ).lastrowid

        cs201_id = conn.execute(
            "INSERT INTO subjects (department_id, programme_id, class_id, code, name, credits) VALUES (?, ?, ?, ?, ?, ?)",
            (cse_id, btech_cse_id, cse_y2_id, "CS201", "Data Structures & Algorithms", 4),
        ).lastrowid
        cs202_id = conn.execute(
            "INSERT INTO subjects (department_id, programme_id, class_id, code, name, credits) VALUES (?, ?, ?, ?, ?, ?)",
            (cse_id, btech_cse_id, cse_y2_id, "CS202", "Operating Systems", 4),
        ).lastrowid
        ec201_id = conn.execute(
            "INSERT INTO subjects (department_id, programme_id, class_id, code, name, credits) VALUES (?, ?, ?, ?, ?, ?)",
            (ece_id, btech_ece_id, ece_y2_id, "EC201", "Digital Logic & Systems", 3),
        ).lastrowid

        # 2. Class WhatsApp Groups
        conn.execute(
            """
            INSERT INTO whatsapp_groups (section_id, group_name, group_id, invite_link, api_mode, is_active)
            VALUES (?, ?, ?, ?, 'demo_local', 1)
            """,
            (cse_sec_a, "CSE Year 2 - Section A Exam Alerts", "120363042198001@g.us", "https://chat.whatsapp.com/DemoCse2A"),
        )
        conn.execute(
            """
            INSERT INTO whatsapp_groups (section_id, group_name, group_id, invite_link, api_mode, is_active)
            VALUES (?, ?, ?, ?, 'demo_local', 1)
            """,
            (cse_sec_b, "CSE Year 2 - Section B Exam Alerts", "120363042198002@g.us", "https://chat.whatsapp.com/DemoCse2B"),
        )
        conn.execute(
            """
            INSERT INTO whatsapp_groups (section_id, group_name, group_id, invite_link, api_mode, is_active)
            VALUES (?, ?, ?, ?, 'demo_local', 1)
            """,
            (ece_sec_a, "ECE Year 2 - Section A Exam Alerts", "120363042198003@g.us", "https://chat.whatsapp.com/DemoEce2A"),
        )

        # 3. Strictly 3 Login Roles
        admin_id = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, role, full_name, phone)
            VALUES (?, ?, ?, 'admin_teacher', ?, ?)
            """,
            ("admin.director", "admin@aurelia.edu", hash_password("Admin@2026"), "Dr. Elena Vance (Controller of Exams)", "+91-9800000001"),
        ).lastrowid

        if not include_demo_data:
            return

        t1_id = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, role, full_name, phone)
            VALUES (?, ?, ?, 'teacher', ?, ?)
            """,
            ("fac-101", "ananya.sharma@aurelia.edu", hash_password("Teach@101"), "Prof. Ananya Sharma", "+91-9800000101"),
        ).lastrowid
        conn.execute(
            "INSERT INTO teacher_profiles (user_id, employee_id, department_id, designation) VALUES (?, ?, ?, ?)",
            (t1_id, "FAC-101", cse_id, "Associate Professor"),
        )
        conn.execute(
            "INSERT INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
            (t1_id, cse_sec_a, cs201_id, term_id),
        )
        conn.execute(
            "INSERT INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
            (t1_id, cse_sec_b, cs201_id, term_id),
        )
        conn.execute(
            "INSERT INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
            (t1_id, cse_sec_a, cs202_id, term_id),
        )

        t2_id = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, role, full_name, phone)
            VALUES (?, ?, ?, 'teacher', ?, ?)
            """,
            ("fac-102", "rohan.kapoor@aurelia.edu", hash_password("Teach@102"), "Dr. Rohan Kapoor", "+91-9800000102"),
        ).lastrowid
        conn.execute(
            "INSERT INTO teacher_profiles (user_id, employee_id, department_id, designation) VALUES (?, ?, ?, ?)",
            (t2_id, "FAC-102", ece_id, "Professor"),
        )
        conn.execute(
            "INSERT INTO teacher_assignments (teacher_user_id, section_id, subject_id, term_id) VALUES (?, ?, ?, ?)",
            (t2_id, ece_sec_a, ec201_id, term_id),
        )

        students_seed = [
            ("cs2026-001", "aarav.mehta@aurelia.edu", "Pass@001", "Aarav Mehta", "+91-9810000001", "CS2026-001", cse_id, btech_cse_id, cse_y2_id, cse_sec_a, "+91-9810009001", 0, 0, 0),
            ("cs2026-002", "diya.patel@aurelia.edu", "Pass@002", "Diya Patel", "+91-9810000002", "CS2026-002", cse_id, btech_cse_id, cse_y2_id, cse_sec_a, "+91-9810009002", 25, 1, 1),
            ("cs2026-003", "kabir.singh@aurelia.edu", "Pass@003", "Kabir Singh", "+91-9810000003", "CS2026-003", cse_id, btech_cse_id, cse_y2_id, cse_sec_a, "+91-9810009003", 0, 0, 0),
            ("cs2026-004", "meera.iyer@aurelia.edu", "Pass@004", "Meera Iyer", "+91-9810000004", "CS2026-004", cse_id, btech_cse_id, cse_y2_id, cse_sec_b, "+91-9810009004", 0, 0, 0),
        ]
        student_ids = {}
        for uname, email, pwd, fname, phone, roll, did, pid, cid, sid, gphone, et, rp, sr in students_seed:
            uid = conn.execute(
                """
                INSERT INTO users (username, email, password_hash, role, full_name, phone)
                VALUES (?, ?, ?, 'student', ?, ?)
                """,
                (uname, email, hash_password(pwd), fname, phone),
            ).lastrowid
            conn.execute(
                """
                INSERT INTO student_profiles (
                    user_id, roll_number, department_id, programme_id, class_id, section_id,
                    guardian_phone, extra_time_pct, reduced_proctoring, screen_reader_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (uid, roll, did, pid, cid, sid, gphone, et, rp, sr),
            )
            student_ids[roll] = uid

        # 4. Seed Live Published Assessment (CS201 Midterm) + Completed Quiz
        now = datetime.now(timezone.utc)
        w_start = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        w_end = (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

        midterm_id = conn.execute(
            """
            INSERT INTO assessments (
                title, description, teacher_user_id, subject_id, section_id, term_id,
                status, window_start, window_end, duration_minutes, per_question_seconds,
                allow_backward_nav, shuffle_questions, shuffle_options, max_attempts,
                score_policy, warning_threshold, violation_consequence, result_release_mode,
                results_released, show_answer_key, show_explanations, show_leaderboard,
                require_fullscreen, block_clipboard_shortcuts, require_seb_or_kiosk,
                offline_cache_allowed, access_code, assessment_pin, assessment_date, start_time,
                attendance_finalized, total_marks, pass_marks
            ) VALUES (?, ?, ?, ?, ?, ?, 'published', ?, ?, 25, 0, 1, 0, 1, 2, 'highest', 3, 'auto_submit', 'manual', 0, 'after_release', 1, 1, 1, 1, 0, 1, 'EX-CS201A', '482910', ?, '09:30', 1, 15, 40)
            """,
            (
                "CS201 Midterm: Trees, Graphs & Complexity",
                "Mixed objective + subjective + coding assessment covering AVL trees, BFS/DFS, Dijkstra, and Python implementation.",
                t1_id,
                cs201_id,
                cse_sec_a,
                term_id,
                w_start,
                w_end,
                now.strftime("%Y-%m-%d"),
            ),
        ).lastrowid

        midterm_questions = [
            (
                0, "mcq",
                "What is the worst-case time complexity of searching for a key in a balanced AVL tree with n nodes?",
                ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
                "O(log n)",
                "AVL trees maintain height O(log n) via rotations, guaranteeing O(log n) worst-case lookup.",
                2.0, "python", "",
            ),
            (
                1, "multi_select",
                "Which of the following graph algorithms can correctly compute shortest paths on graphs with non-negative edge weights? (Select all that apply)",
                ["Dijkstra's Algorithm", "Breadth-First Search (for unweighted)", "Prim's MST Algorithm", "Bellman-Ford Algorithm"],
                ["Dijkstra's Algorithm", "Breadth-First Search (for unweighted)", "Bellman-Ford Algorithm"],
                "Prim's builds a Minimum Spanning Tree, whereas Dijkstra, BFS (unit weights), and Bellman-Ford compute shortest paths.",
                3.0, "python", "",
            ),
            (
                2, "short_answer",
                "Explain in 2-3 sentences why Dijkstra's algorithm fails when negative edge weights exist.",
                [],
                "Dijkstra greedily finalizes vertices assuming path lengths only increase; a negative edge later can reduce an already-finalized vertex distance.",
                "Greedy relaxation assumes monotonic non-decreasing path costs.",
                5.0, "python", "",
            ),
            (
                3, "coding",
                "Write a Python function `has_cycle(adj)` that takes an adjacency list dict and returns True if the undirected graph contains a cycle.",
                [],
                "Use DFS with parent tracking or Union-Find to detect back edges.",
                "Tracking visited nodes and the immediate parent node avoids false positives on undirected edges.",
                5.0, "python", "def has_cycle(adj: dict) -> bool:\n    # Write your implementation here\n    pass\n",
            ),
        ]
        for idx, qtype, prompt, opts, corr, exp, marks, lang, starter in midterm_questions:
            conn.execute(
                """
                INSERT INTO questions (
                    assessment_id, order_index, question_type, prompt, options_json,
                    correct_answer_json, explanation, marks, code_language, starter_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (midterm_id, idx, qtype, prompt, json.dumps(opts), json.dumps(corr), exp, marks, lang, starter),
            )

        # Accommodation override for Diya Patel on Midterm
        conn.execute(
            """
            INSERT INTO assessment_accommodations (assessment_id, student_user_id, extra_time_pct, reduced_proctoring, screen_reader_mode, seb_exempt, notes)
            VALUES (?, ?, 25, 1, 1, 1, 'Approved 25% extra time & screen-reader accommodation')
            """,
            (midterm_id, student_ids["CS2026-002"]),
        )

        # Completed & Released Quiz 1
        quiz1_id = conn.execute(
            """
            INSERT INTO assessments (
                title, description, teacher_user_id, subject_id, section_id, term_id,
                status, window_start, window_end, duration_minutes, per_question_seconds,
                allow_backward_nav, shuffle_questions, shuffle_options, max_attempts,
                score_policy, warning_threshold, violation_consequence, result_release_mode,
                results_released, results_released_at, show_answer_key, show_explanations, show_leaderboard,
                require_fullscreen, block_clipboard_shortcuts, require_seb_or_kiosk,
                offline_cache_allowed, access_code, assessment_pin, assessment_date, start_time,
                attendance_finalized, total_marks, pass_marks
            ) VALUES (?, ?, ?, ?, ?, ?, 'published', ?, ?, 15, 45, 0, 0, 0, 2, 'highest', 3, 'auto_submit', 'manual', 1, datetime('now'), 'after_release', 1, 1, 1, 1, 0, 1, 'EX-CS201Q1', '193745', ?, '11:00', 1, 4, 40)
            """,
            (
                "CS201 Quiz 1: Asymptotic Analysis (Linear Timer)",
                "Forward-only rapid quiz with 45s per-question timer demonstrating released results, answer keys, and leaderboard.",
                t1_id,
                cs201_id,
                cse_sec_a,
                term_id,
                (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                w_end,
                (now - timedelta(days=3)).strftime("%Y-%m-%d"),
            ),
        ).lastrowid

        # Seed attendance (present for CSE Sec A students)
        for stu_roll in ("CS2026-001", "CS2026-002", "CS2026-003"):
            conn.execute(
                "INSERT INTO assessment_attendance (assessment_id, student_user_id, status, marked_by_user_id) VALUES (?, ?, 'present', ?)",
                (midterm_id, student_ids[stu_roll], t1_id),
            )
            conn.execute(
                "INSERT INTO assessment_attendance (assessment_id, student_user_id, status, marked_by_user_id) VALUES (?, ?, 'present', ?)",
                (quiz1_id, student_ids[stu_roll], t1_id),
            )

        # Seed sample teaching material for AI question generation
        sample_notes = (
            "AVL Trees and Graph Traversal Lecture Notes. "
            "An AVL tree is a self-balancing binary search tree where the height difference between left and right subtrees is at most one. "
            "Searching, insertion, and deletion in an AVL tree take O(log n) worst-case time complexity. "
            "Breadth-First Search uses a FIFO queue to explore vertices level by level and finds shortest paths in unweighted graphs. "
            "Depth-First Search uses a stack or recursion to traverse deeply before backtracking. "
            "Dijkstra's algorithm computes single-source shortest paths in weighted graphs with non-negative edge weights using a priority queue. "
            "Bellman-Ford algorithm supports negative edge weights and detects negative weight cycles."
        )
        conn.execute(
            """
            INSERT INTO teaching_materials (teacher_user_id, subject_id, title, filename, file_type, extracted_text, word_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (t1_id, cs201_id, "Unit 3: Trees & Graph Algorithms", "unit3_trees_graphs.txt", "txt", sample_notes, len(sample_notes.split())),
        )
        conn.execute(
            """
            INSERT INTO activity_logs (actor_user_id, actor_role, action, entity_type, entity_id, details)
            VALUES (?, 'admin_teacher', 'INSTITUTION_INITIALIZED', 'system', '1', 'Seeded academic hierarchy, rosters, assessments, and policies.')
            """,
            (admin_id,),
        )

        q1_a = conn.execute(
            """
            INSERT INTO questions (assessment_id, order_index, question_type, prompt, options_json, correct_answer_json, explanation, marks)
            VALUES (?, 0, 'mcq', 'Which notation describes a tight asymptotic bound?', ?, ?, ?, 2.0)
            """,
            (quiz1_id, json.dumps(["Big-O (O)", "Big-Omega (Ω)", "Big-Theta (Θ)", "Little-o (o)"]), json.dumps("Big-Theta (Θ)"), "Theta gives both upper and lower asymptotic bounds."),
        ).lastrowid
        q1_b = conn.execute(
            """
            INSERT INTO questions (assessment_id, order_index, question_type, prompt, options_json, correct_answer_json, explanation, marks)
            VALUES (?, 1, 'mcq', 'The recurrence T(n) = 2T(n/2) + O(n) solves to:', ?, ?, ?, 2.0)
            """,
            (quiz1_id, json.dumps(["O(n)", "O(n log n)", "O(n^2)", "O(log n)"]), json.dumps("O(n log n)"), "By Master Theorem Case 2, T(n) = Θ(n log n)."),
        ).lastrowid

        # Seeded attempts on Quiz 1 for Diya & Kabir (leaving Aarav fresh to test!)
        att_diya = conn.execute(
            """
            INSERT INTO attempts (
                assessment_id, student_user_id, attempt_number, status, started_at, submitted_at, expires_at,
                question_order_json, violation_count, is_flagged, objective_score, total_score, max_score, percentage, grading_status
            ) VALUES (?, ?, 1, 'graded', datetime('now', '-2 days'), datetime('now', '-2 days', '+10 minutes'), datetime('now', '-1 day'), ?, 0, 0, 4.0, 4.0, 4.0, 100.0, 'auto_graded')
            """,
            (quiz1_id, student_ids["CS2026-002"], json.dumps([q1_a, q1_b])),
        ).lastrowid
        conn.execute(
            "INSERT INTO attempt_answers (attempt_id, question_id, answer_json, is_correct, marks_awarded) VALUES (?, ?, ?, 1, 2.0)",
            (att_diya, q1_a, json.dumps("Big-Theta (Θ)")),
        )
        conn.execute(
            "INSERT INTO attempt_answers (attempt_id, question_id, answer_json, is_correct, marks_awarded) VALUES (?, ?, ?, 1, 2.0)",
            (att_diya, q1_b, json.dumps("O(n log n)")),
        )

        att_kabir = conn.execute(
            """
            INSERT INTO attempts (
                assessment_id, student_user_id, attempt_number, status, started_at, submitted_at, expires_at,
                question_order_json, violation_count, is_flagged, flag_reason, objective_score, total_score, max_score, percentage, grading_status
            ) VALUES (?, ?, 1, 'auto_submitted', datetime('now', '-2 days'), datetime('now', '-2 days', '+6 minutes'), datetime('now', '-1 day'), ?, 4, 1, 'Exceeded warning threshold (4/3) via tab_switch', 2.0, 2.0, 4.0, 50.0, 'auto_graded')
            """,
            (quiz1_id, student_ids["CS2026-003"], json.dumps([q1_a, q1_b])),
        ).lastrowid
        conn.execute(
            "INSERT INTO attempt_answers (attempt_id, question_id, answer_json, is_correct, marks_awarded) VALUES (?, ?, ?, 1, 2.0)",
            (att_kabir, q1_a, json.dumps("Big-Theta (Θ)")),
        )
        conn.execute(
            "INSERT INTO attempt_answers (attempt_id, question_id, answer_json, is_correct, marks_awarded) VALUES (?, ?, ?, 0, 0.0)",
            (att_kabir, q1_b, json.dumps("O(n^2)")),
        )
        conn.execute(
            """
            INSERT INTO violation_logs (attempt_id, assessment_id, student_user_id, event_type, severity, metadata_json)
            VALUES (?, ?, ?, 'tab_switch', 'critical_auto_submit', '{"source":"visibilitychange"}')
            """,
            (att_kabir, quiz1_id, student_ids["CS2026-003"]),
        )

    # Trigger initial WhatsApp dispatch logs for both seeded published exams
    dispatch_whatsapp_event(midterm_id, "exam_published_qr", t1_id)
    dispatch_whatsapp_event(quiz1_id, "exam_published_qr", t1_id)
    dispatch_whatsapp_event(quiz1_id, "result_released", t1_id)
