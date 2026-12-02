"""
Student data-retention & archival policy execution service.
"""

from typing import Any, Dict

from app.database import db_session


def run_retention_sweep(executed_by_user_id: int) -> Dict[str, Any]:
    with db_session() as conn:
        policy = conn.execute(
            "SELECT retention_days, auto_archive_after_days FROM institutional_policies WHERE id = 1"
        ).fetchone()
        retention_days = int(policy["retention_days"]) if policy else 365
        archive_days = int(policy["auto_archive_after_days"]) if policy else 180

        cur_archive = conn.execute(
            """
            UPDATE attempts
            SET retention_status = 'archived'
            WHERE retention_status = 'active'
              AND status IN ('submitted', 'auto_submitted', 'graded', 'flagged_locked')
              AND datetime(COALESCE(submitted_at, started_at)) <= datetime('now', ?)
            """,
            (f"-{archive_days} days",),
        )
        archived_count = cur_archive.rowcount

        cur_purge = conn.execute(
            """
            UPDATE attempts
            SET retention_status = 'purged_pii', device_info = '[REDACTED_RETENTION]'
            WHERE retention_status != 'purged_pii'
              AND datetime(COALESCE(submitted_at, started_at)) <= datetime('now', ?)
            """,
            (f"-{retention_days} days",),
        )
        purged_count = cur_purge.rowcount

        notes = (
            f"Evaluated attempts against auto-archive ({archive_days}d) and retention/PII-redaction ({retention_days}d)."
        )
        conn.execute(
            """
            INSERT INTO retention_audit_logs (
                executed_by_user_id, archived_attempts, purged_attempts,
                retention_days_used, auto_archive_days_used, notes
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (executed_by_user_id, archived_count, purged_count, retention_days, archive_days, notes),
        )

        counts = conn.execute(
            """
            SELECT
                SUM(CASE WHEN retention_status = 'active' THEN 1 ELSE 0 END) AS active_count,
                SUM(CASE WHEN retention_status = 'archived' THEN 1 ELSE 0 END) AS archived_count,
                SUM(CASE WHEN retention_status = 'purged_pii' THEN 1 ELSE 0 END) AS purged_count
            FROM attempts
            """
        ).fetchone()

        return {
            "newly_archived": archived_count,
            "newly_purged_pii": purged_count,
            "retention_days": retention_days,
            "auto_archive_after_days": archive_days,
            "totals": {
                "active": counts["active_count"] or 0,
                "archived": counts["archived_count"] or 0,
                "purged_pii": counts["purged_count"] or 0,
            },
            "notes": notes,
        }
