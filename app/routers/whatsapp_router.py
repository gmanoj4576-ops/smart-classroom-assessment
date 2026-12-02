from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth import get_current_user, require_role
from app.config import APP_BASE_URL
from app.database import db_session
from app.schemas import ResendWhatsAppRequest
from app.services.qr_service import generate_qr_png_bytes, generate_qr_svg
from app.services.whatsapp_service import dispatch_whatsapp_event

router = APIRouter(tags=["QR & WhatsApp Automation"])


def _get_assessment_join_url(assessment_id: int, request: Request) -> tuple[dict, str]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Assessment not found")
        a = dict(row)
    base_url = str(request.base_url).rstrip("/") if request else APP_BASE_URL
    join_url = f"{base_url}/?join={a['access_code']}"
    return a, join_url


@router.get("/api/assessments/{assessment_id}/qr.svg")
def get_assessment_qr_svg(assessment_id: int, request: Request):
    _, join_url = _get_assessment_join_url(assessment_id, request)
    svg = generate_qr_svg(join_url, scale=6, border=4)
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/api/assessments/{assessment_id}/qr.png")
def get_assessment_qr_png(assessment_id: int, request: Request):
    _, join_url = _get_assessment_join_url(assessment_id, request)
    png = generate_qr_png_bytes(join_url, scale=8, border=4)
    return Response(content=png, media_type="image/png")


@router.get("/api/whatsapp/dispatches")
def list_whatsapp_dispatches(current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ("admin_teacher", "teacher"):
        raise HTTPException(status_code=403, detail="Only Admin Teachers and Teachers can view WhatsApp dispatch logs.")
    with db_session() as conn:
        if current_user["role"] == "admin_teacher":
            rows = conn.execute(
                """
                SELECT wd.*, a.title AS assessment_title, u.full_name AS triggered_by_name
                FROM whatsapp_dispatches wd
                LEFT JOIN assessments a ON a.id = wd.assessment_id
                LEFT JOIN users u ON u.id = wd.triggered_by_user_id
                ORDER BY wd.created_at DESC, wd.id DESC
                LIMIT 50
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT wd.*, a.title AS assessment_title, u.full_name AS triggered_by_name
                FROM whatsapp_dispatches wd
                LEFT JOIN assessments a ON a.id = wd.assessment_id
                LEFT JOIN users u ON u.id = wd.triggered_by_user_id
                WHERE a.teacher_user_id = ?
                ORDER BY wd.created_at DESC, wd.id DESC
                LIMIT 50
                """,
                (current_user["id"],),
            ).fetchall()
        return {"dispatches": [dict(r) for r in rows]}


@router.post("/api/whatsapp/dispatches/{assessment_id}/resend")
def resend_whatsapp_dispatch(
    assessment_id: int,
    payload: ResendWhatsAppRequest,
    request: Request,
    current_user: dict = Depends(require_role("admin_teacher", "teacher")),
):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Assessment not found")
        if current_user["role"] == "teacher" and row["teacher_user_id"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Not assigned to this assessment")

    base_url = str(request.base_url).rstrip("/") if request else APP_BASE_URL
    dispatch = dispatch_whatsapp_event(
        assessment_id=assessment_id,
        event_type=payload.event_type,
        triggered_by_user_id=current_user["id"],
        base_url=base_url,
        custom_message=payload.custom_message,
    )
    if not dispatch:
        raise HTTPException(status_code=400, detail="No active WhatsApp group mapped for this assessment's section.")
    return {"dispatch": dispatch}
