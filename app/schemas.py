from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)
    selected_role: Optional[str] = Field(None, pattern="^(admin_teacher|teacher|student)$")


class GoogleLoginRequest(BaseModel):
    selected_role: Optional[str] = Field(None, pattern="^(admin_teacher|teacher|student)$")
    id_token: Optional[str] = None
    firebase_api_key: Optional[str] = None
    email: Optional[str] = None
    full_name: Optional[str] = None
    google_uid: Optional[str] = None


class SignupRequest(BaseModel):
    role: str = Field(..., pattern="^(teacher|student)$")
    auth_provider: str = Field("local", pattern="^(local|google_firebase)$")
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: Optional[str] = None
    phone: str = ""
    google_uid: Optional[str] = None
    id_token: Optional[str] = None
    firebase_api_key: Optional[str] = None
    # Student fields
    roll_number: Optional[str] = None
    department_id: Optional[int] = None
    programme_id: Optional[int] = None
    class_id: Optional[int] = None
    section_id: Optional[int] = None
    guardian_phone: str = ""
    extra_time_pct: int = Field(0, ge=0, le=200)
    screen_reader_mode: bool = False
    # Teacher fields
    employee_id: Optional[str] = None
    designation: str = "Assistant Professor"


class DepartmentCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=2, max_length=120)
    head_name: str = ""


class ProgrammeCreate(BaseModel):
    department_id: int
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=120)
    duration_years: int = Field(4, ge=1, le=6)


class TermCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=120)
    start_date: str
    end_date: str
    is_current: bool = True


class ClassCreate(BaseModel):
    programme_id: int
    term_id: Optional[int] = None
    year_number: int = Field(..., ge=1, le=6)
    name: str = Field(..., min_length=1, max_length=80)


class SectionCreate(BaseModel):
    class_id: int
    name: str = Field(..., min_length=1, max_length=20)
    capacity: int = Field(60, ge=1, le=500)


class SubjectCreate(BaseModel):
    department_id: int
    programme_id: int
    class_id: int
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=120)
    credits: int = Field(3, ge=1, le=10)


class TeacherAssignmentCreate(BaseModel):
    teacher_user_id: int
    section_id: int
    subject_id: int
    term_id: Optional[int] = None


class WhatsAppGroupUpsert(BaseModel):
    section_id: int
    group_name: str = Field(..., min_length=2, max_length=120)
    group_id: str = Field(..., min_length=3, max_length=120)
    invite_link: str = ""
    webhook_url: str = ""
    api_mode: str = Field("demo_local", pattern="^(demo_local|cloud_api|webhook)$")
    is_active: bool = True


class InstitutionalPolicyUpdate(BaseModel):
    institution_name: str
    default_duration_minutes: int = Field(..., ge=1, le=360)
    default_per_question_seconds: int = Field(..., ge=0, le=600)
    default_allow_backward_nav: bool
    default_max_attempts: int = Field(..., ge=1, le=10)
    default_score_policy: str = Field(..., pattern="^(highest|latest|average)$")
    warning_threshold: int = Field(..., ge=1, le=20)
    violation_consequence: str = Field(..., pattern="^(auto_submit|flag_only|lock_and_flag)$")
    default_result_release_mode: str = Field(..., pattern="^(immediate|scheduled|manual)$")
    default_show_answer_key: str = Field(..., pattern="^(hidden|after_release|after_window_close)$")
    default_show_explanations: bool
    global_leaderboard_enabled: bool
    allow_admin_exports: bool
    allow_teacher_exports: bool
    allow_student_scorecard_pdf: bool
    retention_days: int = Field(..., ge=30, le=3650)
    auto_archive_after_days: int = Field(..., ge=7, le=3650)
    allow_accessibility_overrides: bool
    offline_sync_enabled: bool
    heartbeat_interval_seconds: int = Field(..., ge=3, le=60)
    require_fullscreen: bool
    block_clipboard_shortcuts: bool
    require_seb_or_kiosk: bool
    single_active_session: bool
    allowed_browser_families: str
    whatsapp_cloud_phone_id: str = ""
    whatsapp_cloud_token_masked: str = ""
    whatsapp_auto_publish: bool
    whatsapp_auto_results: bool


class QuestionInput(BaseModel):
    order_index: int = 0
    question_type: str = Field(..., pattern="^(mcq|true_false|multi_select|short_answer|long_answer|coding)$")
    difficulty: str = Field("medium", pattern="^(easy|medium|hard)$")
    topic: str = ""
    per_question_seconds: int = Field(0, ge=0, le=600)
    prompt: str = Field(..., min_length=2)
    options: List[str] = []
    correct_answer: Any = None
    explanation: str = ""
    marks: float = Field(1.0, gt=0)
    code_language: str = "python"
    starter_code: str = ""


class AssessmentCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=160)
    description: str = ""
    subject_id: int
    section_id: int
    term_id: Optional[int] = None
    assessment_date: str = ""
    start_time: str = ""
    window_start: str
    window_end: str
    duration_minutes: int = Field(30, ge=1, le=360)
    per_question_seconds: int = Field(0, ge=0, le=600)
    allow_backward_nav: bool = True
    shuffle_questions: bool = True
    shuffle_options: bool = True
    max_attempts: int = Field(1, ge=1, le=10)
    score_policy: str = Field("highest", pattern="^(highest|latest|average)$")
    warning_threshold: int = Field(3, ge=1, le=20)
    violation_consequence: str = Field("auto_submit", pattern="^(auto_submit|flag_only|lock_and_flag)$")
    result_release_mode: str = Field("manual", pattern="^(immediate|scheduled|manual)$")
    result_release_at: Optional[str] = None
    show_answer_key: str = Field("after_release", pattern="^(hidden|after_release|after_window_close)$")
    show_explanations: bool = True
    show_leaderboard: bool = True
    require_fullscreen: bool = True
    block_clipboard_shortcuts: bool = True
    require_seb_or_kiosk: bool = False
    offline_cache_allowed: bool = True
    pass_marks: float = Field(40.0, ge=0, le=100)
    is_open_access: bool = False
    material_ids: List[int] = []
    questions: List[QuestionInput] = Field(..., min_length=1)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    phone: str = ""
    guardian_phone: Optional[str] = None
    designation: Optional[str] = None
    screen_reader_mode: Optional[bool] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=120)


class AccommodationUpsert(BaseModel):
    student_user_id: int
    extra_time_pct: int = Field(0, ge=0, le=200)
    reduced_proctoring: bool = False
    screen_reader_mode: bool = False
    seb_exempt: bool = False
    notes: str = ""


class SubjectiveGradeItem(BaseModel):
    question_id: int
    marks_awarded: float = Field(..., ge=0)
    teacher_feedback: str = ""


class AttemptGradeRequest(BaseModel):
    grades: List[SubjectiveGradeItem]


class HeartbeatRequest(BaseModel):
    current_question_index: int = Field(..., ge=0)
    answers: Dict[str, Any] = {}
    offline_synced: bool = False


class ViolationReportRequest(BaseModel):
    event_type: str = Field(..., min_length=2, max_length=60)
    metadata: Dict[str, Any] = {}


class ResendWhatsAppRequest(BaseModel):
    event_type: str = Field("exam_published_qr", pattern="^(exam_published_qr|result_released|manual_reminder)$")
    custom_message: Optional[str] = None


class AdminTeacherCreate(BaseModel):
    employee_id: str = Field(..., min_length=2, max_length=30)
    username: Optional[str] = None
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = ""
    department_id: int
    designation: str = "Assistant Professor"
    password: str = Field("Teach@2026", min_length=6)
    assigned_section_id: Optional[int] = None
    assigned_subject_id: Optional[int] = None


class AdminTeacherUpdate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = ""
    department_id: int
    designation: str = "Assistant Professor"


class AdminStudentCreate(BaseModel):
    roll_number: str = Field(..., min_length=2, max_length=40)
    username: Optional[str] = None
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = ""
    department_id: int
    programme_id: int
    class_id: int
    section_id: int
    guardian_phone: str = ""
    extra_time_pct: int = Field(0, ge=0, le=200)
    reduced_proctoring: bool = False
    screen_reader_mode: bool = False
    password: str = Field("Pass@2026", min_length=6)


class AdminStudentUpdate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = ""
    department_id: int
    programme_id: int
    class_id: int
    section_id: int
    guardian_phone: str = ""
    extra_time_pct: int = Field(0, ge=0, le=200)
    reduced_proctoring: bool = False
    screen_reader_mode: bool = False


class PasswordResetRequest(BaseModel):
    new_password: str = Field(..., min_length=6, max_length=120)


class TextMaterialCreate(BaseModel):
    subject_id: Optional[int] = None
    title: str = Field(..., min_length=2, max_length=160)
    content: str = Field(..., min_length=20)


class AIGenerateRequest(BaseModel):
    material_ids: List[int] = []
    raw_notes: str = ""
    topic: str = ""
    num_questions: int = Field(5, ge=1, le=30)
    difficulty: str = Field("medium", pattern="^(easy|medium|hard|mixed)$")
    question_types: List[str] = Field(default_factory=lambda: ["mcq", "true_false"])
    marks_per_question: float = Field(2.0, gt=0)
    per_question_seconds: int = Field(45, ge=0, le=600)
    ai_provider: str = Field("auto", pattern="^(auto|gemini|openai)$")
    api_key: Optional[str] = None


class AttendanceItem(BaseModel):
    student_user_id: int
    status: str = Field(..., pattern="^(present|absent)$")


class AttendanceSaveRequest(BaseModel):
    records: List[AttendanceItem]
    finalize: bool = True
    correction_reason: str = ""


class ViolationReviewRequest(BaseModel):
    review_status: str = Field(..., pattern="^(confirmed|excused)$")
    review_notes: str = ""


class NetworkEventRequest(BaseModel):
    event_type: str = Field(..., pattern="^(disconnected|reconnected)$")
    offline_seconds: int = Field(0, ge=0)
