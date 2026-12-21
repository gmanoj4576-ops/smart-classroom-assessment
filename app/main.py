from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.routers import admin_router, auth_router, student_router, teacher_router, whatsapp_router
from app.seed import seed_database
from app.services.mongo_service import check_mongo_health, restore_sqlite_from_mongodb, sync_sqlite_to_mongodb

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    restored = restore_sqlite_from_mongodb()
    seed_database(force=False, include_demo_data=False)
    if not restored.get("restored"):
        sync_sqlite_to_mongodb()
    yield


app = FastAPI(
    title="ClassRecap Daily — Recap Today's Class with Daily Assessment",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_no_cache_header(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    return response

app.include_router(auth_router.router)
app.include_router(admin_router.router)
app.include_router(teacher_router.router)
app.include_router(student_router.router)
app.include_router(whatsapp_router.router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "institutional-assessment-platform",
        "mongodb": check_mongo_health(),
    }


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))
