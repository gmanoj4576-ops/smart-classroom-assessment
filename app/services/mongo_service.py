"""
MongoDB Atlas bidirectional persistence & sync service.
- On startup (including Vercel serverless cold starts), restores existing
  collections from MongoDB Atlas into local/ephemeral SQLite so accounts,
  assessments, attendance, and results persist across all devices.
- After mutations (signup, user creation, assessment publish, attendance,
  exam submission), syncs affected tables back to MongoDB Atlas.
"""

import os
import time
from typing import Any, Dict, Iterable, List

from app.config import MONGODB_DB_NAME, MONGODB_URI
from app.database import db_session

_CLIENT = None
_LAST_PULL_TS: Dict[str, float] = {}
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
    "assessment_accommodations",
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
        client.close()
        db_name = os.environ.get("MONGODB_DB_NAME", MONGODB_DB_NAME)
        return {"configured": True, "status": "connected", "database": db_name}
    except Exception as exc:
        return {"configured": True, "status": "error", "detail": str(exc)}


def sync_tables_to_mongodb(tables: Iterable[str]) -> Dict[str, Any]:
    db = _get_db()
    if db is None:
        return {"synced": False, "reason": "MongoDB not configured or disabled"}
    synced_counts: Dict[str, int] = {}
    try:
        from pymongo import ReplaceOne

        with db_session() as conn:
            for tbl in tables:
                if tbl not in _SYNC_TABLES:
                    continue
                rows = [dict(r) for r in conn.execute(f"SELECT * FROM {tbl}").fetchall()]
                if not rows:
                    db[tbl].delete_many({})
                    synced_counts[tbl] = 0
                    continue
                ops = []
                active_ids = []
                for row in rows:
                    doc = dict(row)
                    pk = doc.get("id") if "id" in doc else doc.get("user_id")
                    if pk is not None:
                        doc["_id"] = pk
                        active_ids.append(pk)
                        ops.append(ReplaceOne({"_id": pk}, doc, upsert=True))
                if ops:
                    db[tbl].bulk_write(ops, ordered=False)
                    db[tbl].delete_many({"_id": {"$nin": active_ids}})
                synced_counts[tbl] = len(ops)
                _LAST_PULL_TS[tbl] = time.monotonic()
        return {"synced": True, "collections": synced_counts}
    except Exception as exc:
        return {"synced": False, "detail": str(exc)}


def sync_sqlite_to_mongodb() -> Dict[str, Any]:
    return sync_tables_to_mongodb(_SYNC_TABLES)


def restore_tables_from_mongodb(tables: Iterable[str], min_interval_seconds: float = 2.0) -> Dict[str, Any]:
    """
    Lightweight live pull from MongoDB Atlas into local SQLite for the requested tables
    so all Vercel serverless workers see newly created/assigned users, sections,
    and assessments in real time.
    """
    db = _get_db()
    if db is None:
        return {"restored": False}
    now = time.monotonic()
    due_tables = [t for t in tables if t in _SYNC_TABLES and (now - _LAST_PULL_TS.get(t, 0.0)) >= min_interval_seconds]
    if not due_tables:
        return {"restored": True, "cached": True}
    try:
        restored_counts: Dict[str, int] = {}
        with db_session() as conn:
            conn.execute("PRAGMA foreign_keys = OFF;")
            for tbl in due_tables:
                docs = list(db[tbl].find({}))
                cols_info = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
                valid_cols = {c["name"] for c in cols_info}
                pk_col = "id" if "id" in valid_cols else ("user_id" if "user_id" in valid_cols else None)
                active_pks = []
                count = 0
                for doc in docs:
                    clean = {k: v for k, v in doc.items() if k in valid_cols}
                    if not clean:
                        continue
                    if pk_col and pk_col in clean:
                        active_pks.append(clean[pk_col])
                    col_names = ", ".join(clean.keys())
                    placeholders = ", ".join("?" for _ in clean)
                    conn.execute(
                        f"INSERT OR REPLACE INTO {tbl} ({col_names}) VALUES ({placeholders})",
                        list(clean.values()),
                    )
                    count += 1
                if pk_col:
                    if active_pks:
                        marks = ", ".join("?" for _ in active_pks)
                        conn.execute(f"DELETE FROM {tbl} WHERE {pk_col} NOT IN ({marks})", active_pks)
                    elif db[tbl].count_documents({}, limit=1) == 0:
                        conn.execute(f"DELETE FROM {tbl}")
                restored_counts[tbl] = count
                _LAST_PULL_TS[tbl] = now
            conn.execute("PRAGMA foreign_keys = ON;")
        return {"restored": True, "collections": restored_counts}
    except Exception as exc:
        return {"restored": False, "detail": str(exc)}


def restore_sqlite_from_mongodb() -> Dict[str, Any]:
    """
    Pulls all documents from MongoDB Atlas into SQLite (used on Vercel cold starts
    or fresh deployments so previously signed-up users & exams are immediately present).
    """
    db = _get_db()
    if db is None:
        return {"restored": False, "reason": "MongoDB not configured or disabled"}
    try:
        if db["users"].count_documents({}, limit=1) == 0:
            return {"restored": False, "reason": "MongoDB is empty"}

        restored_counts: Dict[str, int] = {}
        with db_session() as conn:
            conn.execute("PRAGMA foreign_keys = OFF;")
            for tbl in _SYNC_TABLES:
                docs = list(db[tbl].find({}))
                if not docs:
                    restored_counts[tbl] = 0
                    continue
                cols_info = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
                valid_cols = {c["name"] for c in cols_info}
                count = 0
                for doc in docs:
                    clean = {k: v for k, v in doc.items() if k in valid_cols}
                    if not clean:
                        continue
                    col_names = ", ".join(clean.keys())
                    placeholders = ", ".join("?" for _ in clean)
                    conn.execute(
                        f"INSERT OR REPLACE INTO {tbl} ({col_names}) VALUES ({placeholders})",
                        list(clean.values()),
                    )
                    count += 1
                restored_counts[tbl] = count
            conn.execute("PRAGMA foreign_keys = ON;")
        return {"restored": True, "collections": restored_counts}
    except Exception as exc:
        return {"restored": False, "detail": str(exc)}


def fetch_and_cache_user_from_mongodb(identifier: str) -> bool:
    """
    Live fallback: if a user isn't in this instance's SQLite (e.g. another Vercel
    serverless worker), look them up in MongoDB Atlas by email/username/google_uid
    and hydrate them + their profile into SQLite.
    """
    db = _get_db()
    if db is None:
        return False
    ident = identifier.strip().lower()
    if not ident:
        return False
    try:
        or_clauses = [
            {"email": {"$regex": f"^{ident}$", "$options": "i"}},
            {"username": {"$regex": f"^{ident}$", "$options": "i"}},
            {"google_uid": identifier.strip()},
        ]
        if identifier.strip().isdigit():
            or_clauses.append({"id": int(identifier.strip())})
        doc = db["users"].find_one({"$or": or_clauses})
        if not doc:
            return False
        with db_session() as conn:
            conn.execute("PRAGMA foreign_keys = OFF;")
            cols_u = {c["name"] for c in conn.execute("PRAGMA table_info(users)").fetchall()}
            u_clean = {k: v for k, v in doc.items() if k in cols_u}
            conn.execute(
                f"INSERT OR REPLACE INTO users ({', '.join(u_clean.keys())}) VALUES ({', '.join('?' for _ in u_clean)})",
                list(u_clean.values()),
            )
            uid = doc.get("id")
            if uid is not None:
                for p_tbl in ("student_profiles", "teacher_profiles"):
                    p_doc = db[p_tbl].find_one({"user_id": uid})
                    if p_doc:
                        cols_p = {c["name"] for c in conn.execute(f"PRAGMA table_info({p_tbl})").fetchall()}
                        p_clean = {k: v for k, v in p_doc.items() if k in cols_p}
                        conn.execute(
                            f"INSERT OR REPLACE INTO {p_tbl} ({', '.join(p_clean.keys())}) VALUES ({', '.join('?' for _ in p_clean)})",
                            list(p_clean.values()),
                        )
            conn.execute("PRAGMA foreign_keys = ON;")
        return True
    except Exception:
        return False
