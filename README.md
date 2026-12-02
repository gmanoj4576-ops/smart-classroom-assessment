# Aurelia Assess — Institutional Online Assessment & Examination Platform

A full-stack web application for institutional online assessments and examinations built with **FastAPI**, **SQLite**, **OpenPyXL**, **Pillow**, and a zero-build modern **ES Module HTML5/CSS3/JS** frontend featuring **IndexedDB** offline resilience, client-side proctoring, pure-Python scannable QR code generation, and WhatsApp Group dispatch automation.

---

## 1. Strictly 3 Institutional Roles & Seeded Demo Accounts

| Role | Identifier / Email | Password | Portal Scope |
|---|---|---|---|
| **Admin Teacher** | `admin@aurelia.edu` (`admin.director`) | `Admin@2026` | Academic hierarchy (`Dept -> Programme -> Class -> Section -> Subject`), WhatsApp Group mappings, `.csv`/`.xlsx` bulk roster ingestion, all 15 institutional policies, analytics, violation audit, retention sweep & exports |
| **Teacher** | `ananya.sharma@aurelia.edu` (`fac-101`) | `Teach@101` | Assigned classes/subjects, exam authoring & scheduling, accommodations, publish + Exam Access QR + auto WhatsApp dispatch, live monitor, subjective grading, result release + auto WhatsApp summary, exports |
| **Student** | `aarav.mehta@aurelia.edu` (`cs2026-001`) | `Pass@001` | Portal/QR entry, SEB/fullscreen lockdown check, timed exams (global & per-question), free/linear navigation, 6s heartbeat + IndexedDB offline sync, progressive anti-cheat warnings, results, answer key & leaderboard |

Additional seeded students include `diya.patel@aurelia.edu` / `Pass@002` (with `+25%` extra time, reduced proctoring, and screen-reader mode enabled) and `kabir.singh@aurelia.edu` / `Pass@003`.

---

## 2. Project Structure

```text
classroom assesment/
├── run.py                          # Launches uvicorn on 127.0.0.1:8000
├── requirements.txt                # Python dependencies
├── README.md
├── app/
│   ├── main.py                     # FastAPI entrypoint, static files, lifespan seed
│   ├── config.py                   # DB path, token expiry, strict role enum
│   ├── database.py                 # SQLite WAL schema & context manager
│   ├── auth.py                     # PBKDF2 hashing, HS256 JWT, strict role guards
│   ├── schemas.py                  # Pydantic v2 validation models
│   ├── seed.py                     # Realistic institutional seed data
│   ├── routers/
│   │   ├── auth_router.py          # Login, logout, /me, demo accounts
│   │   ├── admin_router.py         # Hierarchy, WA groups, 15 policies, roster, audit, retention, exports
│   │   ├── teacher_router.py       # Assignments, exam authoring, publish+QR, monitor, grading, release, exports
│   │   ├── student_router.py       # Dashboard, QR join check, start/resume, heartbeat, violations, results, PDF
│   │   └── whatsapp_router.py      # QR SVG/PNG endpoints, WhatsApp dispatch logs & manual resend
│   └── services/
│       ├── qr_service.py           # Pure-Python Reed-Solomon QR Code SVG/PNG generator
│       ├── whatsapp_service.py     # WhatsApp Cloud API / Webhook / Local Sandbox dispatch service
│       ├── roster_service.py       # .csv/.xlsx template & bulk upload parser + conflict report
│       ├── export_service.py       # .csv, .xlsx, and binary PDF report generators
│       └── retention_service.py    # Configurable archival & PII purge sweep
├── static/
│   ├── index.html
│   ├── styles.css
│   └── js/
│       ├── app.js                  # SPA router & role shell
│       ├── api.js                  # Auth fetch wrapper, downloads, modals, toasts
│       ├── idb.js                  # IndexedDB offline exam bundle & answer queue
│       ├── proctor.js              # Tab-switch, blur, fullscreen, clipboard & DevTools detection
│       └── views/
│           ├── login.js
│           ├── admin.js
│           ├── teacher.js
│           └── student.js
└── tests/
    ├── test_qr_and_exports.py
    └── test_api_e2e.py
```

---

## 3. Setup & Running Locally

```bash
# 1. Install dependencies (if not already present)
python3 -m pip install -r requirements.txt

# 2. Run the application
python3 run.py
```

Open **http://127.0.0.1:8000** in your browser. Interactive OpenAPI documentation is also available at **http://127.0.0.1:8000/docs**.

### Running Automated Tests

```bash
python3 -m unittest discover -s tests -v
```
