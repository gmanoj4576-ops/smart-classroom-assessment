import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if os.environ.get("VERCEL") or not os.access(str(BASE_DIR), os.W_OK):
    DATA_DIR = Path("/tmp/aurelia_data")
else:
    DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv(BASE_DIR / ".env")

DB_PATH = Path(os.environ.get("ASSESSMENT_DB_PATH", str(DATA_DIR / "assessment_platform.db")))
SECRET_KEY = os.environ.get("ASSESSMENT_SECRET_KEY", "inst-assess-dev-secret-change-in-prod-2026")
TOKEN_EXPIRE_HOURS = int(os.environ.get("ASSESSMENT_TOKEN_EXPIRE_HOURS", "24"))
APP_BASE_URL = os.environ.get("ASSESSMENT_BASE_URL", "http://127.0.0.1:8000")
COOKIE_NAME = "inst_assess_session"

STRICT_ROLES = ("admin_teacher", "teacher", "student")

FIREBASE_WEB_CONFIG = {
    "apiKey": os.environ.get("FIREBASE_API_KEY", ""),
    "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN", ""),
    "projectId": os.environ.get("FIREBASE_PROJECT_ID", ""),
    "storageBucket": os.environ.get("FIREBASE_STORAGE_BUCKET", ""),
    "messagingSenderId": os.environ.get("FIREBASE_MESSAGING_SENDER_ID", ""),
    "appId": os.environ.get("FIREBASE_APP_ID", ""),
    "measurementId": os.environ.get("FIREBASE_MEASUREMENT_ID", ""),
}

MONGODB_URI = os.environ.get("MONGODB_URI", "")
MONGODB_DB_NAME = os.environ.get("MONGODB_DB_NAME", "aurelia_assess")
