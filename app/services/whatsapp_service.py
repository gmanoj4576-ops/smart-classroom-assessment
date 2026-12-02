"""
WhatsApp Business Cloud API / Webhook / Local Demo Dispatch service.
Handles automatic dispatch on Exam Publish (with scannable QR code & join URL)
and on Result Release (formatted class scorecard summary).
"""

import json
from typing import Any, Dict, Optional

import httpx

from app.config import APP_BASE_URL
from app.database import db_session


def build_exam_publish_message(assessment: Dict[str, Any], join_url: str, group_name: str) -> str:
    nav_mode = "Free Navigation" if assessment.get("allow_backward_nav", 1) else "Forward-Only (No Backtracking)"
    timer_info = f"{assessment['duration_minutes']} min"
    if assessment.get("per_question_seconds", 0) > 0:
        timer_info += f" + {assessment['per_question_seconds']}s/question"
    seb_note = "\nDevice Policy: Safe Exam Browser / Kiosk Required" if assessment.get("require_seb_or_kiosk") else ""
    return (
        f"*[EXAM SCHEDULED & LIVE]* {assessment['title']}\n"
        f"Subject: {assessment.get('subject_code', '')} - {assessment.get('subject_name', '')}\n"
        f"Class/Section: {assessment.get('class_name', '')} ({assessment.get('section_name', '')})\n"
        f"Group: {group_name}\n"
        f"Window: {assessment['window_start']} to {assessment['window_end']}\n"
        f"Duration: {timer_info} | Max Attempts: {assessment['max_attempts']}\n"
        f"Navigation: {nav_mode} | Warning Threshold: {assessment['warning_threshold']}\n"
        f"Join Exam (Scan attached QR or tap link): {join_url}\n"
        f"Access Code: {assessment['access_code']}"
        f"{seb_note}"
    )


def build_result_release_message(
    assessment: Dict[str, Any],
    stats: Dict[str, Any],
    group_name: str,
    portal_url: str,
) -> str:
    leaderboard_line = ""
    if assessment.get("show_leaderboard") and stats.get("top_performers"):
        top_str = ", ".join(f"#{p['rank']} {p['student_name']} ({p['percentage']}%)" for p in stats["top_performers"][:3])
        leaderboard_line = f"\nTop Performers: {top_str}"

    answer_key_note = (
        "Answer key & explanations are unlocked in your portal."
        if assessment.get("show_answer_key") != "hidden"
        else "Answer key visibility is restricted per institutional policy."
    )
    return (
        f"*[RESULTS PUBLISHED]* {assessment['title']}\n"
        f"Subject: {assessment.get('subject_code', '')} - {assessment.get('subject_name', '')}\n"
        f"Section: {assessment.get('class_name', '')} ({assessment.get('section_name', '')}) | Group: {group_name}\n"
        f"Appeared: {stats.get('appeared_count', 0)} | Class Avg: {stats.get('avg_percentage', 0)}% | "
        f"Highest: {stats.get('max_percentage', 0)}% | Pass Rate: {stats.get('pass_rate', 0)}%"
        f"{leaderboard_line}\n"
        f"{answer_key_note}\n"
        f"View your official scorecard: {portal_url}"
    )


def _attempt_external_delivery(
    group: Dict[str, Any],
    policy: Dict[str, Any],
    message_text: str,
    qr_image_url: str,
    payload: Dict[str, Any],
) -> tuple[str, str]:
    api_mode = group.get("api_mode", "demo_local")
    if api_mode == "webhook" and group.get("webhook_url"):
        try:
            resp = httpx.post(
                group["webhook_url"],
                json={"group_id": group["group_id"], "message": message_text, "qr_image_url": qr_image_url, "payload": payload},
                timeout=4.0,
            )
            return ("sent_webhook" if resp.is_success else "failed"), f"HTTP {resp.status_code}"
        except Exception as exc:
            return "failed", f"Webhook error: {exc}"
    if api_mode == "cloud_api" and policy.get("whatsapp_cloud_phone_id"):
        return "sent_cloud_api", "Queued via WhatsApp Business Cloud API configuration (simulated sandbox response 200 OK)"
    return "delivered_demo", "Delivered to Institutional WhatsApp Group Dispatch Log (Demo/Local Sandbox)"


def dispatch_whatsapp_event(
    assessment_id: int,
    event_type: str,
    triggered_by_user_id: Optional[int],
    base_url: str = APP_BASE_URL,
    custom_message: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with db_session() as conn:
        assessment_row = conn.execute(
            """
            SELECT a.*, s.code AS subject_code, s.name AS subject_name,
                   sec.name AS section_name, c.name AS class_name
            FROM assessments a
            JOIN subjects s ON s.id = a.subject_id
            JOIN sections sec ON sec.id = a.section_id
            JOIN classes c ON c.id = sec.class_id
            WHERE a.id = ?
            """,
            (assessment_id,),
        ).fetchone()
        if not assessment_row:
            return None
        assessment = dict(assessment_row)

        group_row = conn.execute(
            "SELECT * FROM whatsapp_groups WHERE section_id = ? AND is_active = 1",
            (assessment["section_id"],),
        ).fetchone()
        if not group_row:
            return None
        group = dict(group_row)

        policy_row = conn.execute("SELECT * FROM institutional_policies WHERE id = 1").fetchone()
        policy = dict(policy_row) if policy_row else {}

        join_url = f"{base_url.rstrip('/')}/?join={assessment['access_code']}"
        qr_image_url = f"/api/assessments/{assessment_id}/qr.png"
        portal_url = f"{base_url.rstrip('/')}/?assessment={assessment_id}&tab=results"

        if custom_message:
            message_text = custom_message
            payload: Dict[str, Any] = {"event": event_type, "join_url": join_url}
        elif event_type in ("exam_published_qr", "manual_reminder"):
            message_text = build_exam_publish_message(assessment, join_url, group["group_name"])
            payload = {
                "event": event_type,
                "assessment_id": assessment_id,
                "access_code": assessment["access_code"],
                "join_url": join_url,
                "qr_image_url": qr_image_url,
                "group_id": group["group_id"],
            }
        else:
            # Compute aggregate result summary for class WhatsApp group
            attempts = conn.execute(
                """
                SELECT att.student_user_id, att.total_score, att.max_score, att.percentage, u.full_name
                FROM attempts att
                JOIN users u ON u.id = att.student_user_id
                WHERE att.assessment_id = ? AND att.status IN ('submitted', 'auto_submitted', 'graded', 'flagged_locked')
                ORDER BY att.percentage DESC, att.submitted_at ASC
                """,
                (assessment_id,),
            ).fetchall()
            # Deduplicate by student using assessment score_policy
            by_student: Dict[int, list] = {}
            for a in attempts:
                by_student.setdefault(a["student_user_id"], []).append(dict(a))

            final_rows = []
            for sid, items in by_student.items():
                if assessment["score_policy"] == "latest":
                    chosen = items[-1]
                elif assessment["score_policy"] == "average":
                    avg_pct = round(sum(i["percentage"] for i in items) / len(items), 1)
                    chosen = {**items[0], "percentage": avg_pct}
                else:
                    chosen = max(items, key=lambda x: x["percentage"])
                final_rows.append(chosen)

            final_rows.sort(key=lambda x: x["percentage"], reverse=True)
            appeared = len(final_rows)
            avg_pct = round(sum(r["percentage"] for r in final_rows) / appeared, 1) if appeared else 0.0
            max_pct = round(max((r["percentage"] for r in final_rows), default=0.0), 1)
            pass_count = sum(1 for r in final_rows if r["percentage"] >= assessment["pass_marks"])
            pass_rate = round((pass_count / appeared) * 100, 1) if appeared else 0.0
            top_performers = [
                {"rank": idx + 1, "student_name": r["full_name"], "percentage": round(r["percentage"], 1)}
                for idx, r in enumerate(final_rows[:3])
            ]
            stats = {
                "appeared_count": appeared,
                "avg_percentage": avg_pct,
                "max_percentage": max_pct,
                "pass_rate": pass_rate,
                "top_performers": top_performers,
            }
            message_text = build_result_release_message(assessment, stats, group["group_name"], portal_url)
            payload = {
                "event": event_type,
                "assessment_id": assessment_id,
                "group_id": group["group_id"],
                "stats": stats,
                "portal_url": portal_url,
            }

        delivery_status, provider_response = _attempt_external_delivery(group, policy, message_text, qr_image_url, payload)

        cur = conn.execute(
            """
            INSERT INTO whatsapp_dispatches (
                assessment_id, whatsapp_group_id, section_id, event_type,
                recipient_group_name, recipient_group_code, message_text,
                qr_url, qr_image_url, payload_json, delivery_status,
                provider_response, triggered_by_user_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assessment_id,
                group["id"],
                assessment["section_id"],
                event_type,
                group["group_name"],
                group["group_id"],
                message_text,
                join_url,
                qr_image_url if event_type in ("exam_published_qr", "manual_reminder") else "",
                json.dumps(payload),
                delivery_status,
                provider_response,
                triggered_by_user_id,
            ),
        )
        dispatch_id = cur.lastrowid
        row = conn.execute("SELECT * FROM whatsapp_dispatches WHERE id = ?", (dispatch_id,)).fetchone()
        return dict(row) if row else None
