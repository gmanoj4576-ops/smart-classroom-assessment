"""
MongoDB Atlas persistence & sync service.
Connects via MONGODB_URI when configured and mirrors institutional collections
(users, departments, programmes, classes, sections, subjects, assessments,
questions, attempts, attendance, materials, activity_logs, policies) to MongoDB Atlas.
"""

import os
from typing import Any, Dict, List

from app.config import MONGODB_DB_NAME, MONGODB_URI
from app.database import db_session

_CLIENT = None
_SYNC_TABLES: List[str] = [
    "institutional_policies",
    "departments",
    "programmes",
    "academic_terms",
    "classes",
    "sections",
    "subjects",
    "whatsapp_groups",
    "users",
    "teacher_profiles",
    "teacher_assignments",
    "student_profiles",
    "teaching_materials",
    "assessments",
    "questions",
    "assessment_attendance",
    "attempts",
    "attempt_answers",
    "violation_logs",
    "network_events",
    "whatsapp_dispatches",
    "activity_logs",
]


def _get_db():
    global _CLIENT
    uri = os.environ.get("MONGODB_URI", MONGODB_URI).strip()
    if not uri or os.environ.get("DISABLE_MONGO_SYNC") == "1":
        return None
    try:
        from pymongo import MongoClient

        if _CLIENT is None:
            _CLIENT = MongoClient(uri, serverSelectionTimeoutMS=4000, connectTimeoutMS=4000)
        return _CLIENT[os.environ.get("MONGODB_DB_NAME", MONGODB_DB_NAME)]
    except Exception:
        return None


def check_mongo_health() -> Dict[str, Any]:
    uri = os.environ.get("MONGODB_URI", MONGODB_URI).strip()
    if not uri:
        return {"configured": False, "status": "not_configured"}
    try:
        from pymongo import MongoClient

        client = MongoClient(uri, serverSelectionTimeoutMS=4000, connectTimeoutMS=4000)
        client.admin.command("ping")
        db_name = os.environ.get("MONGODB_DB_NAME", MONGODB_DB_NAME)
        return {"configured": True, "status": "connected", "database": db_name}
    except Exception as exc:
        return {"configured": True, "status": "error", "detail": str(exc)}


def sync_sqlite_to_mongodb() -> Dict[str, Any]:
    db = _get_db()
    if db is None:
        return {"synced": False, "reason": "MongoDB not configured or disabled"}
    synced_counts: Dict[str, int] = {}
    try:
        from pymongo import ReplaceOne

        with db_session() as conn:
            for tbl in _SYNC_TABLES:
                rows = [dict(r) for r in conn.execute(f"SELECT * FROM {tbl}").fetchall()]
                if not rows:
                    synced_counts[tbl] = 0
                    continue
                ops = []
                for row in rows:
                    doc = dict(row)
                    # Redact password hashes when mirroring to cloud analytics/backup if desired,
                    # or keep full user record for seamless DB parity
                    pk = doc.get("id") or doc.get("user_id")
                    if pk is not None:
                        doc["_id"] = pk
                        ops.append(ReplaceOne({"_id": pk}, doc, upsert=True))
                if ops:
                    db[tbl].bulk_write(ops, ordered=False)
                synced_counts[tbl] = len(ops)
        return {"synced": True, "collections": synced_counts}
    except Exception as exc:
        return {"synced": False, "detail": str(exc)}
