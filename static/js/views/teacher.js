import { api, downloadFile, esc, openModal, toast } from "../api.js";

const TEACHER_SECTIONS = [
  { id: "dashboard", icon: "🏠", label: "Dashboard" },
  { id: "assessments", icon: "📝", label: "Assessments & Attendance" },
  { id: "create", icon: "✨", label: "Create Assessment" },
  { id: "rules", icon: "⚙️", label: "Assessment Rules" },
  { id: "monitor", icon: "📊", label: "Live Monitor & Reports" },
  { id: "whatsapp", icon: "💬", label: "WhatsApp Dispatch" },
];

function getSavedTeacherRules() {
  try {
    return JSON.parse(localStorage.getItem("cr_teacher_rules") || "{}") || {};
  } catch (_) {
    return {};
  }
}

export async function renderTeacherView(container, user, options = {}) {
  const { setPortalMenu, initialSection } = options;
  let activeTab = initialSection && TEACHER_SECTIONS.some((s) => s.id === initialSection) ? initialSection : "dashboard";
  let assessmentFilter = "all";
  let assessmentSearch = "";
  const now = new Date();
  const savedRules = getSavedTeacherRules();

  const state = {
    dash: null,
    assignments: [],
    allSections: [],
    allSubjects: [],
    students: [],
    studentSearch: "",
    policyDefaults: {},
    assessments: [],
    materials: [],
    dispatches: [],
    selectedAssessmentId: null,
    monitorData: null,
    wizardStep: 1,
    wizard: {
      assignmentIdx: 0,
      section_id: null,
      subject_id: null,
      is_open_access: false,
      title: "",
      assessment_date: now.toISOString().slice(0, 10),
      start_time: now.toTimeString().slice(0, 5),
      window_start: new Date(now.getTime() - 10 * 60000).toISOString().slice(0, 16),
      window_end: new Date(now.getTime() + (Number(savedRules.window_days || 7)) * 86400000).toISOString().slice(0, 16),
      duration_minutes: Number(savedRules.duration_minutes || localStorage.getItem("cr_default_duration") || 30),
      per_question_seconds: 0,
      pass_marks: Number(savedRules.pass_marks || 40),
      description: "",
      selectedMaterialIds: [],
      rawNotes: "",
      aiCount: 5,
      aiDifficulty: "medium",
      aiMcq: true,
      aiTf: true,
      aiMarks: 2,
      aiPerQSec: 45,
      aiTopic: "",
      allow_backward_nav: savedRules.allow_backward_nav !== undefined ? savedRules.allow_backward_nav : true,
      shuffle_questions: savedRules.shuffle_questions !== undefined ? savedRules.shuffle_questions : true,
      shuffle_options: savedRules.shuffle_options !== undefined ? savedRules.shuffle_options : true,
      max_attempts: Number(savedRules.max_attempts || 1),
      score_policy: savedRules.score_policy || "highest",
      warning_threshold: Number(savedRules.warning_threshold || 3),
      violation_consequence: savedRules.violation_consequence || "auto_submit",
      result_release_mode: savedRules.result_release_mode || "manual",
      show_answer_key: savedRules.show_answer_key || "after_release",
      show_explanations: savedRules.show_explanations !== undefined ? savedRules.show_explanations : true,
      show_leaderboard: savedRules.show_leaderboard !== undefined ? savedRules.show_leaderboard : true,
      require_fullscreen: savedRules.require_fullscreen !== undefined ? savedRules.require_fullscreen : (localStorage.getItem("cr_default_fullscreen") !== "0"),
      block_clipboard_shortcuts: savedRules.block_clipboard_shortcuts !== undefined ? savedRules.block_clipboard_shortcuts : true,
      require_seb_or_kiosk: Boolean(savedRules.require_seb_or_kiosk),
    },
    builderQuestions: [],
  };

  async function loadAll() {
    const [dash, asg, list, mats, disp] = await Promise.all([
      api("/api/teacher/dashboard"),
      api("/api/teacher/assignments"),
      api("/api/teacher/assessments"),
      api("/api/teacher/materials"),
      api("/api/whatsapp/dispatches"),
    ]);
    state.dash = dash;
    state.assignments = asg.assignments || [];
    state.allSections = asg.all_sections || [];
    state.allSubjects = asg.all_subjects || [];
    if (!state.assignments.length) {
      state.wizard.is_open_access = true;
      if (!state.wizard.section_id && state.allSections.length) state.wizard.section_id = state.allSections[0].section_id;
      if (!state.wizard.subject_id && state.allSubjects.length) state.wizard.subject_id = state.allSubjects[0].subject_id;
    }
    state.students = asg.students || [];
    state.policyDefaults = asg.policy_defaults || {};
    state.assessments = list.assessments || [];
    state.materials = mats.materials || [];
    state.dispatches = disp.dispatches || [];
    if (!state.selectedAssessmentId && state.assessments.length) {
      state.selectedAssessmentId = state.assessments[0].id;
    }
    if (state.selectedAssessmentId) {
      state.monitorData = await api(`/api/teacher/assessments/${state.selectedAssessmentId}/monitor`).catch(() => null);
    }
  }

  function syncMenu() {
    if (!setPortalMenu) return;
    setPortalMenu(
      TEACHER_SECTIONS.map((s) => ({
        id: s.id,
        icon: s.icon,
        label: s.label,
        active: activeTab === s.id,
        onSelect: () => {
          activeTab = s.id;
          render();
        },
      }))
    );
  }

  function render() {
    syncMenu();
    const curSec = TEACHER_SECTIONS.find((s) => s.id === activeTab) || TEACHER_SECTIONS[0];
    container.innerHTML = `
      <div class="ct-shell">
        <div class="ct-subnav">
          <div class="ct-subnav-left">
            <span class="ct-breadcrumb">Faculty Console</span>
            <span class="ct-sep">/</span>
            <strong class="ct-current">${esc(curSec.icon)} ${esc(curSec.label)}</strong>
          </div>
          <div class="ct-tabs" role="tablist" aria-label="Teacher Sections">
            ${TEACHER_SECTIONS.map(
              (t) =>
                `<button type="button" class="ct-tab ${activeTab === t.id ? "active" : ""}" data-tab="${t.id}">${esc(t.label)}</button>`
            ).join("")}
          </div>
        </div>
        <section id="teacher-tab-body"></section>
      </div>
    `;

    container.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.onclick = () => {
        activeTab = btn.dataset.tab;
        render();
      };
    });

    const body = document.getElementById("teacher-tab-body");
    if (activeTab === "dashboard") renderDashboard(body);
    else if (activeTab === "assessments") renderAssessments(body);
    else if (activeTab === "create") renderCreateWizard(body);
    else if (activeTab === "rules") renderRules(body);
    else if (activeTab === "monitor") renderMonitor(body);
    else renderWhatsAppLog(body);
  }

  function renderDashboard(el) {
    const d = state.dash;
    const q = state.studentSearch.trim().toLowerCase();
    const filteredStudents = state.students.filter(
      (s) => !q || s.full_name.toLowerCase().includes(q) || s.roll_number.toLowerCase().includes(q)
    );
    const recentAssessments = state.assessments.slice(0, 4);

    el.innerHTML = `
      <div class="ct-hero">
        <div>
          <div class="ct-hero-kicker">Welcome back, ${esc(user.full_name)}</div>
          <h1 class="ct-hero-title">Daily Class Recap &amp; Assessment Studio</h1>
          <p class="ct-hero-sub">Create AI-assisted quizzes in minutes, share a PIN or QR code with any student, and monitor results live.</p>
        </div>
        <div class="ct-hero-actions">
          <button type="button" class="btn btn-primary" id="dash-new-exam">+ Create Assessment</button>
          <button type="button" class="btn btn-outline" id="dash-view-mon" style="background:rgba(255,255,255,0.12);color:#fff;border-color:rgba(255,255,255,0.28);">Live Monitor</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Active Assessments</div>
          <div class="kpi-value">${d.active_assessments}</div>
          <div class="kpi-sub">${d.upcoming_assessments} upcoming</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Completed</div>
          <div class="kpi-value">${d.completed_assessments}</div>
          <div class="kpi-sub">${state.assessments.length} total created</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Assigned Classes</div>
          <div class="kpi-value">${d.assigned_classes_count}</div>
          <div class="kpi-sub">${d.assigned_subjects_count} subjects</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Enrolled Students</div>
          <div class="kpi-value">${d.total_students}</div>
          <div class="kpi-sub">Open Access also supported</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Recent Assessments</h2>
            <p class="card-sub">Quick access to PINs, QR codes, attendance, and live results</p>
          </div>
          <button type="button" class="btn btn-outline btn-sm" id="dash-all-ass">View All (${state.assessments.length})</button>
        </div>
        <div class="ct-contest-grid">
          ${
            recentAssessments.length
              ? recentAssessments
                  .map(
                    (a) => `
                <div class="ct-contest-card">
                  <div class="ct-contest-top">
                    <span class="badge ${a.status === "published" ? "badge-emerald" : "badge-amber"}">${esc(a.status.toUpperCase())}</span>
                    <span class="mono ct-pin-pill">PIN: ${esc(a.assessment_pin || "DRAFT")}</span>
                  </div>
                  <h3 class="ct-contest-title">${esc(a.title)}</h3>
                  <div class="ct-contest-meta">
                    ${esc(a.subject_code)} · ${esc(a.class_name)} (Sec ${esc(a.section_name)}) · ${a.question_count} Qs · ${a.duration_minutes}m
                  </div>
                  <div class="ct-contest-actions">
                    ${
                      a.status === "published"
                        ? `<button type="button" class="btn btn-outline btn-sm d-qr-btn" data-id="${a.id}" data-code="${esc(a.access_code)}" data-pin="${esc(a.assessment_pin || "")}" data-title="${esc(a.title)}">QR &amp; PIN</button>`
                        : `<button type="button" class="btn btn-emerald btn-sm d-pub-btn" data-id="${a.id}">Publish</button>`
                    }
                    <button type="button" class="btn btn-primary btn-sm d-mon-btn" data-id="${a.id}">Monitor (${a.attempt_count})</button>
                  </div>
                </div>`
                  )
                  .join("")
              : `<div style="padding:1rem;color:var(--text-muted);">No assessments yet. Click <strong>+ Create Assessment</strong> above to publish your first quiz!</div>`
          }
        </div>
      </div>

      <div class="split-2">
        <div class="card">
          <div class="card-header">
            <div><h2 class="card-title">Assigned Classes &amp; Groups</h2><p class="card-sub">Your allocated classes and WhatsApp channels</p></div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Class &amp; Section</th><th>Subject</th><th>WhatsApp</th></tr></thead>
              <tbody>
                ${
                  state.assignments.length
                    ? state.assignments
                        .map(
                          (a) => `<tr>
                          <td>${esc(a.class_name)} (Sec ${esc(a.section_name)})</td>
                          <td><strong>${esc(a.subject_code)}</strong> — ${esc(a.subject_name)}</td>
                          <td>${a.whatsapp_group_name ? `<span class="badge badge-emerald">${esc(a.whatsapp_group_name)}</span>` : "—"}</td>
                        </tr>`
                        )
                        .join("")
                    : `<tr><td colspan="3">No assigned classes yet — you can still publish <strong>Open Access</strong> assessments for any student with PIN/QR.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h2 class="card-title">Recent Released Results</h2></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Assessment</th><th>Attempts</th><th>Avg</th><th>High / Low</th></tr></thead>
              <tbody>
                ${(d.recent_results || [])
                  .map(
                    (r) => `<tr>
                    <td><strong>${esc(r.title)}</strong><div style="font-size:0.74rem;color:var(--text-muted);">${esc(r.subject_code)} Sec ${esc(r.section_name)}</div></td>
                    <td>${r.attempt_count}</td>
                    <td>${r.avg_percentage != null ? `${r.avg_percentage}%` : "—"}</td>
                    <td>${r.max_percentage != null ? `${r.max_percentage}% / ${r.min_percentage}%` : "—"}</td>
                  </tr>`
                  )
                  .join("") || `<tr><td colspan="4">No released results yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div><h3 class="card-title">Student Roster</h3><p class="card-sub">Search students by roll number or name</p></div>
          <input id="stu-search-box" value="${esc(state.studentSearch)}" placeholder="Search roll no or name..." style="padding:0.45rem 0.7rem;border:1px solid var(--border-strong);border-radius:8px;width:100%;max-width:260px;" />
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Roll No</th><th>Name</th><th>Email</th><th>Accommodations</th></tr></thead>
            <tbody>
              ${filteredStudents
                .map(
                  (s) => `<tr>
                  <td class="mono"><strong>${esc(s.roll_number)}</strong></td>
                  <td>${esc(s.full_name)}</td>
                  <td>${esc(s.email)}</td>
                  <td>${s.extra_time_pct ? `<span class="badge badge-blue">+${s.extra_time_pct}% Time</span>` : "Standard"}</td>
                </tr>`
                )
                .join("") || `<tr><td colspan="4">No matching students.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    el.querySelector("#dash-new-exam").onclick = () => {
      activeTab = "create";
      render();
    };
    el.querySelector("#dash-view-mon").onclick = () => {
      activeTab = "monitor";
      render();
    };
    el.querySelector("#dash-all-ass").onclick = () => {
      activeTab = "assessments";
      render();
    };
    el.querySelectorAll(".d-qr-btn").forEach((b) => {
      b.onclick = () => showQrModal(Number(b.dataset.id), b.dataset.code, b.dataset.pin, b.dataset.title);
    });
    el.querySelectorAll(".d-pub-btn").forEach((b) => {
      b.onclick = () => publishAssessmentById(Number(b.dataset.id), b);
    });
    el.querySelectorAll(".d-mon-btn").forEach((b) => {
      b.onclick = async () => {
        state.selectedAssessmentId = Number(b.dataset.id);
        state.monitorData = await api(`/api/teacher/assessments/${state.selectedAssessmentId}/monitor`);
        activeTab = "monitor";
        render();
      };
    });
    el.querySelector("#stu-search-box").oninput = (e) => {
      state.studentSearch = e.target.value;
      renderDashboard(el);
    };
  }

  async function publishAssessmentById(id, btn) {
    if (btn) btn.disabled = true;
    try {
      const res = await api(`/api/teacher/assessments/${id}/publish?auto_share_whatsapp=true`, { method: "POST" });
      toast(`Published! PIN: ${res.assessment_pin}`, "success");
      await loadAll();
      render();
      showQrModal(res.assessment.id, res.assessment.access_code, res.assessment.assessment_pin, res.assessment.title);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function renderAssessments(el) {
    const q = assessmentSearch.trim().toLowerCase();
    const list = state.assessments.filter((a) => {
      if (assessmentFilter === "published" && a.status !== "published") return false;
      if (assessmentFilter === "draft" && a.status === "published") return false;
      if (assessmentFilter === "released" && !a.results_released) return false;
      if (q && !a.title.toLowerCase().includes(q) && !(a.subject_code || "").toLowerCase().includes(q)) return false;
      return true;
    });

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Assessments &amp; Attendance</h2>
            <p class="card-sub">Manage drafts, publish PIN + QR codes, mark attendance, and release scores</p>
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="goto-create-btn">+ Create Assessment</button>
        </div>

        <div class="ct-filter-bar">
          <div class="ct-filter-pills">
            ${[
              ["all", `All (${state.assessments.length})`],
              ["published", "Published"],
              ["draft", "Drafts"],
              ["released", "Results Released"],
            ]
              .map(
                ([fid, flabel]) =>
                  `<button type="button" class="ct-pill ${assessmentFilter === fid ? "active" : ""}" data-afilt="${fid}">${flabel}</button>`
              )
              .join("")}
          </div>
          <input id="ass-search-inp" value="${esc(assessmentSearch)}" placeholder="Search title or subject..." style="padding:0.45rem 0.75rem;border:1px solid var(--border-strong);border-radius:8px;min-width:210px;" />
        </div>

        <div style="display:flex;flex-direction:column;gap:0.85rem;">
          ${
            list
              .map(
                (a) => `
              <div class="ct-contest-row">
                <div style="flex:1;min-width:220px;">
                  <div style="display:flex;align-items:center;gap:0.45rem;flex-wrap:wrap;">
                    <strong style="font-size:1.02rem;">${esc(a.title)}</strong>
                    <span class="badge ${a.status === "published" ? "badge-emerald" : "badge-amber"}">${esc(a.status.toUpperCase())}</span>
                    ${a.is_open_access ? `<span class="badge badge-sky">Open Access</span>` : ""}
                    <span class="badge ${a.attendance_finalized ? "badge-emerald" : ""}">${a.attendance_finalized ? `Attendance: ${a.present_count} Present` : "Attendance Optional/Pending"}</span>
                    <span class="badge ${a.results_released ? "badge-blue" : ""}">${a.results_released ? "Results Released" : "Results Hidden"}</span>
                  </div>
                  <div style="font-size:0.83rem;color:var(--text-secondary);margin-top:0.35rem;">
                    ${esc(a.subject_code)} · ${esc(a.class_name)} (Sec ${esc(a.section_name)}) ·
                    ${a.question_count} Questions · ${a.duration_minutes} min · Attempts: ${a.attempt_count}
                  </div>
                  <div class="mono" style="font-size:0.78rem;color:var(--text-muted);margin-top:0.25rem;">
                    PIN: <strong>${esc(a.assessment_pin || "—")}</strong> · Code: <strong>${esc(a.access_code)}</strong>
                  </div>
                </div>
                <div style="display:flex;gap:0.45rem;flex-wrap:wrap;align-items:center;">
                  <button type="button" class="btn btn-outline btn-sm att-btn" data-id="${a.id}">Attendance</button>
                  ${
                    a.status !== "published"
                      ? `<button type="button" class="btn btn-emerald btn-sm pub-btn" data-id="${a.id}">Publish (PIN + QR)</button>`
                      : `<button type="button" class="btn btn-outline btn-sm qr-btn" data-id="${a.id}" data-code="${esc(a.access_code)}" data-pin="${esc(a.assessment_pin || "")}" data-title="${esc(a.title)}">PIN &amp; QR</button>`
                  }
                  <button type="button" class="btn btn-primary btn-sm mon-btn" data-id="${a.id}">Monitor</button>
                  ${
                    a.status === "published" && !a.results_released
                      ? `<button type="button" class="btn btn-emerald btn-sm rel-btn" data-id="${a.id}">Release Results</button>`
                      : ""
                  }
                  <button type="button" class="btn btn-danger btn-sm del-ass-btn" data-id="${a.id}" data-title="${esc(a.title)}">Delete</button>
                </div>
              </div>`
              )
              .join("") || `<p style="color:var(--text-muted);">No matching assessments found.</p>`
          }
        </div>
      </div>
    `;

    el.querySelector("#goto-create-btn").onclick = () => {
      activeTab = "create";
      render();
    };
    el.querySelectorAll("[data-afilt]").forEach((b) => {
      b.onclick = () => {
        assessmentFilter = b.dataset.afilt;
        renderAssessments(el);
      };
    });
    el.querySelector("#ass-search-inp").oninput = (e) => {
      assessmentSearch = e.target.value;
      renderAssessments(el);
    };
    el.querySelectorAll(".att-btn").forEach((btn) => {
      btn.onclick = () => openAttendanceModal(Number(btn.dataset.id));
    });
    el.querySelectorAll(".pub-btn").forEach((btn) => {
      btn.onclick = () => publishAssessmentById(Number(btn.dataset.id), btn);
    });
    el.querySelectorAll(".qr-btn").forEach((btn) => {
      btn.onclick = () => showQrModal(Number(btn.dataset.id), btn.dataset.code, btn.dataset.pin, btn.dataset.title);
    });
    el.querySelectorAll(".mon-btn").forEach((btn) => {
      btn.onclick = async () => {
        state.selectedAssessmentId = Number(btn.dataset.id);
        state.monitorData = await api(`/api/teacher/assessments/${state.selectedAssessmentId}/monitor`);
        activeTab = "monitor";
        render();
      };
    });
    el.querySelectorAll(".rel-btn").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await api(`/api/teacher/assessments/${btn.dataset.id}/release-results?auto_share_whatsapp=true`, { method: "POST" });
          toast("Results published & dispatched!", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          btn.disabled = false;
        }
      };
    });
    el.querySelectorAll(".del-ass-btn").forEach((btn) => {
      btn.onclick = () => {
        openModal({
          title: "Delete Assessment?",
          bodyHtml: `<p>Are you sure you want to permanently delete <strong>${esc(btn.dataset.title)}</strong>?</p>`,
          footerHtml: `
            <button type="button" class="btn btn-outline" id="del-a-cancel">Cancel</button>
            <button type="button" class="btn btn-danger" id="del-a-confirm">Delete</button>
          `,
          onMount: ({ close }) => {
            document.getElementById("del-a-cancel").onclick = close;
            document.getElementById("del-a-confirm").onclick = async () => {
              close();
              await api(`/api/teacher/assessments/${btn.dataset.id}`, { method: "DELETE" });
              toast("Assessment deleted", "success");
              await loadAll();
              render();
            };
          },
        });
      };
    });
  }

  async function openAttendanceModal(assessmentId) {
    const data = await api(`/api/teacher/assessments/${assessmentId}/attendance`);
    const isFinal = data.attendance_finalized;
    openModal({
      title: `Attendance — ${data.assessment.title}`,
      bodyHtml: `
        <p style="margin-top:0;font-size:0.84rem;color:var(--text-secondary);">
          Mark each student <strong>Present</strong> or <strong>Absent</strong>.
        </p>
        <form id="attendance-form">
          <div class="table-wrap" style="margin-bottom:0.85rem;">
            <table>
              <thead><tr><th>Roll No</th><th>Student</th><th>Status</th></tr></thead>
              <tbody>
                ${data.roster
                  .map(
                    (r) => `<tr>
                    <td class="mono">${esc(r.roll_number)}</td>
                    <td>${esc(r.full_name)}</td>
                    <td>
                      <select class="att-status-sel" data-uid="${r.student_user_id}" style="padding:0.35rem;border-radius:6px;border:1px solid var(--border-strong);">
                        <option value="present" ${r.attendance_status !== "absent" ? "selected" : ""}>Present</option>
                        <option value="absent" ${r.attendance_status === "absent" ? "selected" : ""}>Absent</option>
                      </select>
                    </td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
          ${
            isFinal
              ? `<div class="field" style="margin-bottom:0.85rem;">
                  <label>Authorized Correction Reason *</label>
                  <input id="att-correction-reason" required placeholder="e.g. Late arrival verified by invigilator" />
                </div>`
              : ""
          }
          <button type="submit" class="btn btn-emerald">${isFinal ? "Save Authorized Correction" : "Finalize Attendance"}</button>
        </form>
      `,
      onMount: ({ close }) => {
        document.getElementById("attendance-form").onsubmit = async (e) => {
          e.preventDefault();
          const records = Array.from(document.querySelectorAll(".att-status-sel")).map((s) => ({
            student_user_id: Number(s.dataset.uid),
            status: s.value,
          }));
          const reason = document.getElementById("att-correction-reason")?.value.trim() || "";
          try {
            const res = await api(`/api/teacher/assessments/${assessmentId}/attendance`, {
              method: "POST",
              body: JSON.stringify({ records, finalize: true, correction_reason: reason }),
            });
            toast(`Attendance finalized (${res.present} Present, ${res.absent} Absent)`, "success");
            close();
            await loadAll();
            render();
          } catch (err) {
            toast(err.message, "danger");
          }
        };
      },
    });
  }

  function showQrModal(assessmentId, accessCode, pin, title) {
    const joinUrl = `${window.location.origin}/?join=${accessCode}`;
    openModal({
      title: `Share Assessment PIN & QR — ${title}`,
      bodyHtml: `
        <div style="display:flex;gap:1.25rem;align-items:center;flex-wrap:wrap;">
          <div class="qr-frame">
            <img src="/api/assessments/${assessmentId}/qr.png" alt="Exam Access QR Code" />
            <span class="mono" style="font-size:0.9rem;font-weight:700;">PIN: ${esc(pin || "—")}</span>
          </div>
          <div style="flex:1;min-width:220px;">
            <p style="margin-top:0;font-size:0.85rem;color:var(--text-secondary);">Students can scan this QR code or enter the 6-digit PIN from any phone or computer.</p>
            <div class="field"><label>Direct Join Link</label><input id="qr-join-link" readonly value="${esc(joinUrl)}" /></div>
            <div style="display:flex;gap:0.5rem;margin-top:0.75rem;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary btn-sm" id="copy-join-url-btn">Copy Join Link</button>
              <button type="button" class="btn btn-emerald btn-sm" id="resend-wa-qr-btn">Send to WhatsApp</button>
            </div>
          </div>
        </div>
      `,
      onMount: () => {
        document.getElementById("copy-join-url-btn").onclick = async () => {
          await navigator.clipboard?.writeText(joinUrl).catch(() => {});
          toast("Join link copied", "success");
        };
        document.getElementById("resend-wa-qr-btn").onclick = async () => {
          await api(`/api/whatsapp/dispatches/${assessmentId}/resend`, {
            method: "POST",
            body: JSON.stringify({ event_type: "exam_published_qr" }),
          });
          toast("Dispatched to WhatsApp group", "success");
          await loadAll();
        };
      },
    });
  }

  function renderCreateWizard(el) {
    const w = state.wizard;
    const steps = [
      "1. Details & Class",
      "2. Upload & Generate",
      "3. Review & Publish",
    ];
    if (state.wizardStep > 3) state.wizardStep = 3;
    const totalMarks = state.builderQuestions.reduce((acc, q) => acc + (Number(q.marks) || 0), 0);

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Create Assessment (3 Simple Steps)</h2>
            <p class="card-sub">Rules use your saved defaults from <strong>Menu → Assessment Rules</strong></p>
          </div>
          <span class="badge badge-blue">Marks: ${totalMarks} · Questions: ${state.builderQuestions.length}</span>
        </div>

        <div class="pipeline-track" style="margin-bottom:1.15rem;">
          ${steps
            .map(
              (label, idx) => `
            <button type="button" class="pipeline-step ${state.wizardStep === idx + 1 ? "done" : ""}" style="cursor:pointer;text-align:left;" data-wstep="${idx + 1}">
              <div class="pipeline-step-num">Step ${idx + 1}</div>
              <div class="pipeline-step-title">${esc(label.slice(3))}</div>
            </button>`
            )
            .join("")}
        </div>

        <div id="wizard-step-body"></div>

        <div style="display:flex;justify-content:space-between;margin-top:1.2rem;padding-top:0.9rem;border-top:1px solid var(--border);gap:0.6rem;flex-wrap:wrap;">
          <button type="button" class="btn btn-outline" id="wiz-prev" ${state.wizardStep === 1 ? "disabled" : ""}>← Previous</button>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            ${
              state.wizardStep < 3
                ? `<button type="button" class="btn btn-primary" id="wiz-next">Next Step →</button>`
                : `<button type="button" class="btn btn-outline" id="wiz-save-draft" ${state.builderQuestions.length === 0 ? "disabled" : ""}>Save Draft</button>
                   <button type="button" class="btn btn-emerald" id="wiz-publish" ${state.builderQuestions.length === 0 ? "disabled" : ""}>Approve &amp; Publish (PIN + QR)</button>`
            }
          </div>
        </div>
      </div>
    `;

    const body = document.getElementById("wizard-step-body");
    if (state.wizardStep === 1) {
      body.innerHTML = `
        <div class="form-grid" style="margin-bottom:0.9rem;">
          <div class="field" style="grid-column:1/-1;"><label>Assessment Title *</label><input id="w-title" value="${esc(w.title)}" placeholder="e.g. Today's Class Recap Quiz" /></div>
          ${
            state.assignments.length
              ? `<div class="field" style="grid-column:1/-1;">
                  <label>Assigned Class, Section &amp; Subject</label>
                  <select id="w-asg">
                    ${state.assignments.map((a, i) => `<option value="${i}" ${w.assignmentIdx === i ? "selected" : ""}>${esc(a.subject_code)} - ${esc(a.subject_name)} · ${esc(a.class_name)} (Section ${esc(a.section_name)})</option>`).join("")}
                  </select>
                </div>`
              : `<div class="field">
                  <label>Class &amp; Section</label>
                  <select id="w-sec">
                    ${state.allSections.map((s) => `<option value="${s.section_id}" ${Number(w.section_id) === Number(s.section_id) ? "selected" : ""}>${esc(s.programme_code || "")} · ${esc(s.class_name)} (Section ${esc(s.section_name)})</option>`).join("")}
                  </select>
                </div>
                <div class="field">
                  <label>Subject</label>
                  <select id="w-sub">
                    ${state.allSubjects.map((sub) => `<option value="${sub.subject_id}" ${Number(w.subject_id) === Number(sub.subject_id) ? "selected" : ""}>${esc(sub.subject_code)} - ${esc(sub.subject_name)}</option>`).join("")}
                  </select>
                </div>`
          }
          <div class="field"><label>Date</label><input id="w-date" type="date" value="${esc(w.assessment_date)}" /></div>
          <div class="field"><label>Start Time</label><input id="w-time" type="time" value="${esc(w.start_time)}" /></div>
          <div class="field"><label>Duration (minutes)</label><input id="w-dur" type="number" min="1" value="${w.duration_minutes}" /></div>
          <div class="field"><label>Pass Percentage (%)</label><input id="w-pass" type="number" min="0" max="100" value="${w.pass_marks}" /></div>
          <div class="field" style="grid-column:1/-1;"><label>Instructions</label><textarea id="w-desc" rows="2" placeholder="Answer all questions within the allotted time.">${esc(w.description)}</textarea></div>
        </div>
        <label class="toggle-item">
          <input type="checkbox" id="w-open-access" ${w.is_open_access ? "checked" : ""} />
          <div>
            <strong>Open Access (Any student with PIN or QR code can join)</strong>
            <div style="font-size:0.78rem;color:var(--text-muted);">Share the generated PIN or QR code so any signed-in student can join immediately.</div>
          </div>
        </label>
      `;
      const asgEl = body.querySelector("#w-asg");
      if (asgEl) asgEl.onchange = (e) => { w.assignmentIdx = Number(e.target.value); };
      const secEl = body.querySelector("#w-sec");
      if (secEl) secEl.onchange = (e) => { w.section_id = Number(e.target.value); };
      const subEl = body.querySelector("#w-sub");
      if (subEl) subEl.onchange = (e) => { w.subject_id = Number(e.target.value); };
      body.querySelector("#w-open-access").onchange = (e) => { w.is_open_access = e.target.checked; };
      const sync1 = () => {
        w.title = body.querySelector("#w-title").value;
        w.assessment_date = body.querySelector("#w-date").value;
        w.start_time = body.querySelector("#w-time").value;
        w.duration_minutes = Number(body.querySelector("#w-dur").value) || 30;
        w.pass_marks = Number(body.querySelector("#w-pass").value) || 40;
        w.description = body.querySelector("#w-desc").value;
      };
      body.querySelectorAll("input,textarea").forEach((inp) => (inp.oninput = sync1));
    } else if (state.wizardStep === 2) {
      const savedAiKey = localStorage.getItem("classrecap_ai_key") || localStorage.getItem("cr_ai_custom_key") || "";
      body.innerHTML = `
        <div class="split-2" style="margin-bottom:1rem;">
          <form id="mat-upload-form" class="card" style="padding:0.95rem;background:var(--bg-subtle);">
            <h4 style="margin:0 0 0.55rem;">1. Upload Document (PPTX, Word, Excel, PDF, CSV, TXT)</h4>
            <div class="field"><label>Title (Optional)</label><input name="title" placeholder="Today's Lecture Slides / Sheet" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Select File</label><input type="file" name="file" accept=".pptx,.ppt,.pdf,.docx,.doc,.xlsx,.xls,.csv,.txt,.md" required /></div>
            <button type="submit" class="btn btn-primary btn-sm" style="margin-top:0.7rem;" id="upload-mat-btn">Upload &amp; Select File</button>
          </form>

          <div class="card" style="padding:0.95rem;background:var(--bg-subtle);">
            <h4 style="margin:0 0 0.55rem;">Or Paste Topic / Class Notes</h4>
            <div class="field"><label>Lecture Summary / Concepts</label><textarea id="ai-notes" rows="4" placeholder="Paste key concepts, definitions, or notes from today's class...">${esc(w.rawNotes)}</textarea></div>
          </div>
        </div>

        ${
          state.materials.length
            ? `<div class="table-wrap" style="margin-bottom:1rem;">
                <table>
                  <thead><tr><th>Use</th><th>Uploaded Material</th><th>Type</th><th>Words</th><th>Action</th></tr></thead>
                  <tbody>
                    ${state.materials
                      .map(
                        (m) => `<tr>
                        <td><input type="checkbox" class="mat-check" value="${m.id}" ${w.selectedMaterialIds.includes(m.id) ? "checked" : ""} /></td>
                        <td><strong>${esc(m.title)}</strong><div style="font-size:0.75rem;color:var(--text-muted);">${esc(m.extracted_text.slice(0, 90))}…</div></td>
                        <td><span class="badge">${esc(m.file_type.toUpperCase())}</span></td>
                        <td>${m.word_count}</td>
                        <td><button type="button" class="btn btn-danger btn-sm del-mat-btn" data-id="${m.id}">Delete</button></td>
                      </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
            : ""
        }

        <div class="card" style="padding:0.95rem;background:var(--bg-subtle);">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.7rem;">
            <h4 style="margin:0;">2. Smart Assessment AI</h4>
            <span class="badge badge-sky">Conceptual &amp; Document-Grounded</span>
          </div>
          <div class="form-grid">
            <div class="field"><label>Questions</label><input id="ai-cnt" type="number" min="1" max="30" value="${w.aiCount}" /></div>
            <div class="field"><label>Difficulty</label>
              <select id="ai-diff">
                <option value="easy" ${w.aiDifficulty === "easy" ? "selected" : ""}>Easy</option>
                <option value="medium" ${w.aiDifficulty === "medium" ? "selected" : ""}>Medium</option>
                <option value="hard" ${w.aiDifficulty === "hard" ? "selected" : ""}>Hard</option>
                <option value="mixed" ${w.aiDifficulty === "mixed" ? "selected" : ""}>Mixed</option>
              </select>
            </div>
            <div class="field"><label>Marks / Q</label><input id="ai-marks" type="number" min="0.5" step="0.5" value="${w.aiMarks}" /></div>
            <div class="field"><label>Topic Focus (Optional)</label><input id="ai-topic" value="${esc(w.aiTopic)}" placeholder="e.g. AVL Trees, Normalization" /></div>
            <div class="field">
              <label>Types</label>
              <div style="display:flex;gap:0.4rem;">
                <label class="checkbox-row" style="flex:1;"><input type="checkbox" id="ai-mcq" ${w.aiMcq ? "checked" : ""} /> MCQ</label>
                <label class="checkbox-row" style="flex:1;"><input type="checkbox" id="ai-tf" ${w.aiTf ? "checked" : ""} /> T/F</label>
              </div>
            </div>
            <div class="field" style="grid-column:1/-1;">
              <label>Assessment AI API Key (Optional — Claude or OpenRouter)</label>
              <input id="ai-key" type="password" value="${esc(savedAiKey)}" placeholder="sk-ant-... or sk-or-..." />
            </div>
          </div>
          <div style="display:flex;gap:0.6rem;margin-top:0.9rem;flex-wrap:wrap;">
            <button type="button" class="btn btn-primary" id="run-ai-gen-btn">✨ Generate Questions &amp; Review</button>
            <button type="button" class="btn btn-outline" id="append-ai-gen-btn">+ Append More Questions</button>
          </div>
        </div>

        <!-- ChatGPT / Gemini Assistant Bridge (Zero API Key Needed) -->
        <div class="card" style="padding:1rem;margin-top:1rem;border:1px solid #bae6fd;background:linear-gradient(135deg,#f0f9ff 0%,#ecfdf5 100%);">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.6rem;">
            <div>
              <h4 style="margin:0;color:#0f172a;">3. Use ChatGPT or Google Gemini Directly (Free &amp; Best Quality)</h4>
              <p style="margin:0.2rem 0 0;font-size:0.8rem;color:var(--text-secondary);">
                Click below to copy a pre-built assessment prompt (with your uploaded document) &amp; open ChatGPT or Gemini. Then paste the reply or upload the Word/TXT file it creates!
              </p>
            </div>
          </div>

          <div style="display:flex;gap:0.55rem;flex-wrap:wrap;margin-bottom:0.85rem;">
            <button type="button" class="btn btn-primary btn-sm" id="open-chatgpt-btn">📋 Copy Prompt &amp; Open ChatGPT ↗</button>
            <button type="button" class="btn btn-emerald btn-sm" id="open-gemini-btn">📋 Copy Prompt &amp; Open Gemini ↗</button>
            <button type="button" class="btn btn-outline btn-sm" id="copy-prompt-only-btn">Copy Pre-Built Prompt</button>
          </div>

          <div class="split-2">
            <div class="field">
              <label>Paste ChatGPT / Gemini Response (Text or JSON)</label>
              <textarea id="ai-import-text" rows="5" placeholder="Paste the questions from ChatGPT or Gemini here:&#10;Q1. Which concept...?&#10;A) Option 1&#10;B) Option 2&#10;C) Option 3&#10;D) Option 4&#10;Answer: B&#10;Explanation: ..."></textarea>
              <button type="button" class="btn btn-primary btn-sm" id="import-ai-text-btn" style="margin-top:0.5rem;align-self:flex-start;">✨ Auto-Import Pasted Questions →</button>
            </div>

            <form id="ai-import-file-form" class="field">
              <label>Or Upload Word (.docx) / .txt / .json / .pdf from ChatGPT or Gemini</label>
              <input type="file" name="file" accept=".docx,.doc,.txt,.json,.pdf,.md" required />
              <p style="font-size:0.75rem;color:var(--text-muted);margin:0.35rem 0 0;">
                Ask ChatGPT/Gemini to give you a downloadable Word (.docx) or text file, then upload it here to import all questions automatically.
              </p>
              <button type="submit" class="btn btn-emerald btn-sm" id="import-ai-file-btn" style="margin-top:0.5rem;align-self:flex-start;">📄 Upload &amp; Import Questions →</button>
            </form>
          </div>
        </div>
      `;

      const buildExternalAiPrompt = () => {
        const cnt = Number(body.querySelector("#ai-cnt").value) || w.aiCount || 5;
        const diff = body.querySelector("#ai-diff").value || w.aiDifficulty || "medium";
        const top = body.querySelector("#ai-topic").value.trim() || w.aiTopic || "";
        const mcqOn = body.querySelector("#ai-mcq").checked;
        const tfOn = body.querySelector("#ai-tf").checked;
        const typesStr = [mcqOn ? "MCQ (4 plausible, closely related options)" : "", tfOn ? "True/False" : ""].filter(Boolean).join(" and ") || "MCQ";
        const notesTxt = (body.querySelector("#ai-notes").value || "").trim();
        const selectedDocs = state.materials.filter((m) => w.selectedMaterialIds.includes(m.id));
        const matBlock = [
          notesTxt ? `Topic / Class Notes:\n${notesTxt}` : "",
          selectedDocs.length ? selectedDocs.map((m) => `[${m.title}]\n${m.extracted_text}`).join("\n\n") : "",
        ]
          .filter(Boolean)
          .join("\n\n")
          .slice(0, 6000);

        return (
          `From the uploaded document${top ? ` (Focus Topic: ${top})` : ""}, generate ${cnt} ${diff}-level assessment questions.\n` +
          `Question Types: ${typesStr}\n` +
          `Rules:\n` +
          `- Write meaningful, conceptual questions with 4 closely related, confusing options (especially Option D). Never use "None of the above".\n` +
          `- Output in this exact format (or give me a downloadable Word .docx file in this exact format):\n\n` +
          `Q1. <Question text>\nA) <Option 1>\nB) <Option 2>\nC) <Option 3>\nD) <Option 4>\nAnswer: <A/B/C/D>\nExplanation: <Short explanation>` +
          (matBlock ? `\n\nCONTENT FROM WEBSITE:\n${matBlock}` : "\n\n(Attach your PPT / PDF / Word / Excel document in ChatGPT/Gemini and send this prompt.)")
        );
      };

      const copyAndOpen = async (targetUrl, label) => {
        const promptText = buildExternalAiPrompt();
        await navigator.clipboard?.writeText(promptText).catch(() => {});
        toast(`Pre-built prompt copied! Paste (Ctrl/Cmd+V) in ${label}, then paste the reply or upload its Word file back here.`, "success", 7000);
        if (targetUrl) {
          window.open(targetUrl, "_blank", "noopener");
        }
      };

      body.querySelector("#open-chatgpt-btn").onclick = () => {
        const shortQ = encodeURIComponent(buildExternalAiPrompt().slice(0, 1500));
        copyAndOpen(`https://chatgpt.com/?q=${shortQ}`, "ChatGPT");
      };
      body.querySelector("#open-gemini-btn").onclick = () => copyAndOpen("https://gemini.google.com/app", "Google Gemini");
      body.querySelector("#copy-prompt-only-btn").onclick = () => copyAndOpen(null, "ChatGPT or Gemini");

      body.querySelector("#import-ai-text-btn").onclick = async () => {
        const rawText = body.querySelector("#ai-import-text").value.trim();
        if (!rawText) return toast("Please paste the ChatGPT or Gemini questions first.", "warn");
        const marks = Number(body.querySelector("#ai-marks").value) || 2;
        const top = body.querySelector("#ai-topic").value.trim();
        const btn = body.querySelector("#import-ai-text-btn");
        btn.disabled = true;
        try {
          const res = await api("/api/teacher/ai/import-text", {
            method: "POST",
            body: JSON.stringify({
              raw_text: rawText,
              marks_per_question: marks,
              per_question_seconds: w.aiPerQSec,
              topic: top,
            }),
          });
          state.builderQuestions = res.questions;
          toast(`Imported ${res.count} questions! Review and publish below.`, "success");
          state.wizardStep = 3;
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          btn.disabled = false;
        }
      };

      body.querySelector("#ai-import-file-form").onsubmit = async (e) => {
        e.preventDefault();
        const fileObj = e.target.querySelector('input[type="file"]')?.files?.[0];
        if (!fileObj) return toast("Please choose a Word/TXT/JSON/PDF file first.", "warn");
        if (fileObj.size > 20 * 1024 * 1024) {
          return toast("File exceeds 20 MB limit. Please upload a smaller file.", "warn", 6000);
        }
        const btn = body.querySelector("#import-ai-file-btn");
        btn.disabled = true;
        const fd = new FormData(e.target);
        fd.append("marks_per_question", String(Number(body.querySelector("#ai-marks").value) || 2));
        fd.append("topic", body.querySelector("#ai-topic").value.trim());
        try {
          const res = await api("/api/teacher/ai/import-file", { method: "POST", body: fd });
          state.builderQuestions = res.questions;
          toast(`Imported ${res.count} questions from ${fileObj.name}!`, "success");
          state.wizardStep = 3;
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          btn.disabled = false;
        }
      };

      body.querySelector("#ai-notes").oninput = (e) => { w.rawNotes = e.target.value; };
      body.querySelector("#mat-upload-form").onsubmit = async (e) => {
        e.preventDefault();
        const fileObj = e.target.querySelector('input[type="file"]')?.files?.[0];
        if (!fileObj) return toast("Please choose a file first", "warn");
        if (fileObj.size > 20 * 1024 * 1024) {
          return toast("File exceeds 20 MB limit. Please upload a smaller file or paste notes.", "warn", 6000);
        }
        const upBtn = body.querySelector("#upload-mat-btn");
        upBtn.disabled = true;
        const fd = new FormData(e.target);
        const asg = state.assignments[w.assignmentIdx];
        if (asg) fd.append("subject_id", String(asg.subject_id));
        else if (w.subject_id) fd.append("subject_id", String(w.subject_id));
        try {
          const res = await api("/api/teacher/materials/upload", { method: "POST", body: fd });
          w.selectedMaterialIds = [res.material.id];
          toast(`Uploaded & extracted ${res.material.word_count} words from ${res.material.filename}`, "success");
          await loadAll();
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          upBtn.disabled = false;
        }
      };

      body.querySelectorAll(".mat-check").forEach((cb) => {
        cb.onchange = () => {
          const id = Number(cb.value);
          if (cb.checked && !w.selectedMaterialIds.includes(id)) w.selectedMaterialIds.push(id);
          if (!cb.checked) w.selectedMaterialIds = w.selectedMaterialIds.filter((x) => x !== id);
        };
      });
      body.querySelectorAll(".del-mat-btn").forEach((b) => {
        b.onclick = async () => {
          const id = Number(b.dataset.id);
          await api(`/api/teacher/materials/${id}`, { method: "DELETE" });
          w.selectedMaterialIds = w.selectedMaterialIds.filter((x) => x !== id);
          toast("Material deleted", "success");
          await loadAll();
          renderCreateWizard(el);
        };
      });

      const runGen = async (replace) => {
        w.aiCount = Number(body.querySelector("#ai-cnt").value) || 5;
        w.aiDifficulty = body.querySelector("#ai-diff").value;
        w.aiMarks = Number(body.querySelector("#ai-marks").value) || 2;
        w.aiTopic = body.querySelector("#ai-topic").value;
        w.aiMcq = body.querySelector("#ai-mcq").checked;
        w.aiTf = body.querySelector("#ai-tf").checked;
        w.rawNotes = body.querySelector("#ai-notes").value;
        const aiKey = body.querySelector("#ai-key").value.trim();
        if (aiKey) localStorage.setItem("classrecap_ai_key", aiKey);

        if (!w.selectedMaterialIds.length && !w.rawNotes.trim()) {
          return toast("Please upload/select a document or paste class notes first.", "warn");
        }
        const qtypes = [];
        if (w.aiMcq) qtypes.push("mcq");
        if (w.aiTf) qtypes.push("true_false");
        const genBtn = body.querySelector(replace ? "#run-ai-gen-btn" : "#append-ai-gen-btn");
        genBtn.disabled = true;
        try {
          const res = await api("/api/teacher/ai/generate-questions", {
            method: "POST",
            body: JSON.stringify({
              material_ids: w.selectedMaterialIds,
              raw_notes: w.rawNotes,
              topic: w.aiTopic,
              num_questions: w.aiCount,
              difficulty: w.aiDifficulty,
              question_types: qtypes.length ? qtypes : ["mcq"],
              marks_per_question: w.aiMarks,
              per_question_seconds: w.aiPerQSec,
              ai_provider: "auto",
              api_key: aiKey || null,
            }),
          });
          if (replace) state.builderQuestions = res.questions;
          else state.builderQuestions = [...state.builderQuestions, ...res.questions];
          w.selectedMaterialIds = [];
          await loadAll();
          toast(`Generated ${res.questions.length} questions (${res.engine})`, "success");
          state.wizardStep = 3;
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          genBtn.disabled = false;
        }
      };
      body.querySelector("#run-ai-gen-btn").onclick = () => runGen(true);
      body.querySelector("#append-ai-gen-btn").onclick = () => runGen(false);
    } else {
      const diffBadge = (d) =>
        d === "easy" ? "badge-emerald" : d === "hard" ? "badge-danger" : "badge-amber";
      body.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.85rem;flex-wrap:wrap;gap:0.5rem;">
          <strong>Review &amp; Edit Questions (${state.builderQuestions.length} · ${totalMarks} Marks)</strong>
          <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="mcq">+ MCQ</button>
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="true_false">+ True/False</button>
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="short_answer">+ Short Answer</button>
          </div>
        </div>
        ${
          state.builderQuestions.length === 0
            ? `<div style="padding:1.25rem;border:1px dashed var(--border-strong);border-radius:var(--radius-md);text-align:center;color:var(--text-muted);">
                No questions yet. Go back to <strong>Step 2</strong> to generate questions from your uploaded file, or click <strong>+ MCQ</strong> above.
              </div>`
            : `<div style="display:flex;flex-direction:column;gap:0.85rem;">
                ${state.builderQuestions
                  .map(
                    (q, i) => `
                  <div class="ct-problem-card" data-qidx="${i}">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.6rem;flex-wrap:wrap;gap:0.4rem;">
                      <div style="display:flex;align-items:center;gap:0.45rem;flex-wrap:wrap;">
                        <strong style="font-size:0.95rem;">Question #${i + 1}</strong>
                        <span class="badge badge-blue">${esc(q.question_type.toUpperCase())}</span>
                        <span class="badge ${diffBadge(q.difficulty || "medium")}">${esc((q.difficulty || "medium").toUpperCase())}</span>
                        <span class="badge">${q.marks} Marks</span>
                      </div>
                      <button type="button" class="btn btn-danger btn-sm remove-q-btn" data-idx="${i}">Remove</button>
                    </div>
                    <div class="form-grid">
                      <div class="field" style="grid-column:1/-1;"><label>Question Prompt</label><textarea class="q-prompt" rows="2">${esc(q.prompt)}</textarea></div>
                      ${
                        q.question_type === "mcq" || q.question_type === "multi_select"
                          ? `<div class="field"><label>Options (comma-separated)</label><input class="q-options" value="${esc((q.options || []).join(", "))}" /></div>`
                          : ""
                      }
                      <div class="field"><label>Correct Answer</label>
                        ${
                          q.question_type === "true_false"
                            ? `<select class="q-correct"><option value="True" ${q.correct_answer === "True" ? "selected" : ""}>True</option><option value="False" ${q.correct_answer === "False" ? "selected" : ""}>False</option></select>`
                            : `<input class="q-correct" value="${esc(Array.isArray(q.correct_answer) ? q.correct_answer.join(", ") : q.correct_answer || "")}" />`
                        }
                      </div>
                      <div class="field"><label>Marks</label><input type="number" class="q-marks" value="${q.marks}" min="0.5" step="0.5" /></div>
                      <div class="field"><label>Difficulty</label>
                        <select class="q-diff">
                          <option value="easy" ${q.difficulty === "easy" ? "selected" : ""}>Easy</option>
                          <option value="medium" ${q.difficulty === "medium" ? "selected" : ""}>Medium</option>
                          <option value="hard" ${q.difficulty === "hard" ? "selected" : ""}>Hard</option>
                        </select>
                      </div>
                      <div class="field" style="grid-column:1/-1;"><label>Explanation</label><input class="q-exp" value="${esc(q.explanation || "")}" /></div>
                    </div>
                  </div>`
                  )
                  .join("")}
              </div>`
        }
      `;
      const sync3 = () => {
        body.querySelectorAll("[data-qidx]").forEach((card) => {
          const q = state.builderQuestions[Number(card.dataset.qidx)];
          q.prompt = card.querySelector(".q-prompt").value;
          q.marks = Number(card.querySelector(".q-marks").value) || 1;
          q.difficulty = card.querySelector(".q-diff").value;
          q.explanation = card.querySelector(".q-exp").value;
          const optsEl = card.querySelector(".q-options");
          if (optsEl) q.options = optsEl.value.split(",").map((s) => s.trim()).filter(Boolean);
          q.correct_answer = card.querySelector(".q-correct").value;
        });
      };
      body.querySelectorAll("input,textarea,select").forEach((inp) => (inp.oninput = sync3));
      body.querySelectorAll(".add-q-btn").forEach((b) => {
        b.onclick = () => {
          sync3();
          const t = b.dataset.type;
          state.builderQuestions.push({
            question_type: t,
            difficulty: "medium",
            per_question_seconds: w.aiPerQSec,
            prompt: "",
            options: t === "true_false" ? ["True", "False"] : t === "mcq" ? ["Option A", "Option B", "Option C", "Option D"] : [],
            correct_answer: t === "true_false" ? "True" : "Option A",
            explanation: "",
            marks: 2,
          });
          renderCreateWizard(el);
        };
      });
      body.querySelectorAll(".remove-q-btn").forEach((b) => {
        b.onclick = () => {
          sync3();
          state.builderQuestions.splice(Number(b.dataset.idx), 1);
          renderCreateWizard(el);
        };
      });
    }

    el.querySelectorAll("[data-wstep]").forEach((b) => {
      b.onclick = () => {
        state.wizardStep = Number(b.dataset.wstep);
        renderCreateWizard(el);
      };
    });
    el.querySelector("#wiz-prev").onclick = () => {
      if (state.wizardStep > 1) {
        state.wizardStep -= 1;
        renderCreateWizard(el);
      }
    };
    const nextBtn = el.querySelector("#wiz-next");
    if (nextBtn) {
      nextBtn.onclick = () => {
        if (state.wizardStep === 1 && !w.title.trim()) {
          return toast("Please enter an Assessment Title before proceeding", "warn");
        }
        state.wizardStep += 1;
        renderCreateWizard(el);
      };
    }

    const submitWizard = async (publishNow) => {
      if (!w.title.trim()) return toast("Assessment Title is required", "warn");
      if (!state.builderQuestions.length) return toast("Add or generate at least 1 question first", "warn");
      let subjectId = w.subject_id;
      let sectionId = w.section_id;
      let termId = null;
      if (state.assignments.length) {
        const asg = state.assignments[w.assignmentIdx] || state.assignments[0];
        subjectId = asg.subject_id;
        sectionId = asg.section_id;
        termId = asg.term_id;
      } else {
        if (!sectionId && state.allSections.length) sectionId = state.allSections[0].section_id;
        if (!subjectId && state.allSubjects.length) subjectId = state.allSubjects[0].subject_id;
        const secObj = state.allSections.find((s) => Number(s.section_id) === Number(sectionId));
        termId = secObj ? secObj.term_id : 1;
      }
      if (!sectionId || !subjectId) {
        return toast("Please select a Class/Section and Subject in Step 1.", "warn");
      }
      const wsDate = new Date(w.window_start);
      const weDate = new Date(w.window_end);
      const payload = {
        title: w.title.trim(),
        description: w.description,
        subject_id: Number(subjectId),
        section_id: Number(sectionId),
        term_id: Number(termId || 1),
        is_open_access: Boolean(w.is_open_access || !state.assignments.length),
        assessment_date: w.assessment_date,
        start_time: w.start_time,
        window_start: Number.isNaN(wsDate.getTime()) ? new Date(Date.now() - 600000).toISOString() : wsDate.toISOString(),
        window_end: Number.isNaN(weDate.getTime()) ? new Date(Date.now() + 7 * 86400000).toISOString() : weDate.toISOString(),
        duration_minutes: w.duration_minutes,
        per_question_seconds: w.per_question_seconds,
        allow_backward_nav: w.allow_backward_nav,
        shuffle_questions: w.shuffle_questions,
        shuffle_options: w.shuffle_options,
        max_attempts: w.max_attempts,
        score_policy: w.score_policy,
        warning_threshold: w.warning_threshold,
        violation_consequence: w.violation_consequence,
        result_release_mode: w.result_release_mode,
        show_answer_key: w.show_answer_key,
        show_explanations: w.show_explanations,
        show_leaderboard: w.show_leaderboard,
        require_fullscreen: w.require_fullscreen,
        block_clipboard_shortcuts: w.block_clipboard_shortcuts,
        require_seb_or_kiosk: w.require_seb_or_kiosk,
        offline_cache_allowed: true,
        pass_marks: w.pass_marks,
        material_ids: w.selectedMaterialIds,
        questions: state.builderQuestions.map((q, idx) => ({ ...q, order_index: idx })),
      };
      try {
        const created = await api("/api/teacher/assessments", { method: "POST", body: JSON.stringify(payload) });
        if (publishNow) {
          const pub = await api(`/api/teacher/assessments/${created.id}/publish?auto_share_whatsapp=true`, { method: "POST" });
          toast(`Assessment Published! PIN: ${pub.assessment_pin}`, "success");
          state.builderQuestions = [];
          state.wizardStep = 1;
          w.title = "";
          await loadAll();
          activeTab = "assessments";
          render();
          showQrModal(pub.assessment.id, pub.assessment.access_code, pub.assessment_pin, pub.assessment.title);
        } else {
          toast("Saved as Draft", "success");
          state.builderQuestions = [];
          state.wizardStep = 1;
          w.title = "";
          await loadAll();
          activeTab = "assessments";
          render();
        }
      } catch (err) {
        toast(err.message, "danger");
      }
    };
    const draftBtn = el.querySelector("#wiz-save-draft");
    const pubBtn = el.querySelector("#wiz-publish");
    if (draftBtn) draftBtn.onclick = () => submitWizard(false);
    if (pubBtn) pubBtn.onclick = () => submitWizard(true);
  }

  function renderRules(el) {
    const w = state.wizard;
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Default Assessment Rules &amp; Proctoring</h2>
            <p class="card-sub">Configure your default exam rules once — applied automatically to every new assessment</p>
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="save-rules-btn">Save Default Rules</button>
        </div>

        <div class="form-grid">
          <div class="field"><label>Default Duration (minutes)</label><input id="r-dur" type="number" min="1" value="${w.duration_minutes}" /></div>
          <div class="field"><label>Default Pass (%)</label><input id="r-pass" type="number" min="0" max="100" value="${w.pass_marks}" /></div>
          <div class="field"><label>Max Attempts</label><input id="r-att" type="number" min="1" max="10" value="${w.max_attempts}" /></div>
          <div class="field"><label>Warning Threshold</label><input id="r-wt" type="number" min="1" max="20" value="${w.warning_threshold}" /></div>
          <div class="field"><label>Violation Consequence</label>
            <select id="r-vc">
              <option value="auto_submit" ${w.violation_consequence === "auto_submit" ? "selected" : ""}>Auto-Submit &amp; Flag</option>
              <option value="flag_only" ${w.violation_consequence === "flag_only" ? "selected" : ""}>Flag for Review</option>
            </select>
          </div>
          <div class="field"><label>Result Visibility</label>
            <select id="r-rel">
              <option value="manual" ${w.result_release_mode === "manual" ? "selected" : ""}>Hidden Until Teacher Releases</option>
              <option value="immediate" ${w.result_release_mode === "immediate" ? "selected" : ""}>Immediate Auto-Release</option>
            </select>
          </div>
        </div>

        <div class="form-grid" style="margin-top:1rem;">
          <label class="checkbox-row"><input type="checkbox" id="r-back" ${w.allow_backward_nav ? "checked" : ""} /> Allow Backward Navigation</label>
          <label class="checkbox-row"><input type="checkbox" id="r-sq" ${w.shuffle_questions ? "checked" : ""} /> Random Question Order</label>
          <label class="checkbox-row"><input type="checkbox" id="r-so" ${w.shuffle_options ? "checked" : ""} /> Random Option Order</label>
          <label class="checkbox-row"><input type="checkbox" id="r-fs" ${w.require_fullscreen ? "checked" : ""} /> Require Fullscreen</label>
          <label class="checkbox-row"><input type="checkbox" id="r-seb" ${w.require_seb_or_kiosk ? "checked" : ""} /> Require SEB / Kiosk</label>
        </div>
      </div>
    `;

    el.querySelector("#save-rules-btn").onclick = () => {
      w.duration_minutes = Number(el.querySelector("#r-dur").value) || 30;
      w.pass_marks = Number(el.querySelector("#r-pass").value) || 40;
      w.max_attempts = Number(el.querySelector("#r-att").value) || 1;
      w.warning_threshold = Number(el.querySelector("#r-wt").value) || 3;
      w.violation_consequence = el.querySelector("#r-vc").value;
      w.result_release_mode = el.querySelector("#r-rel").value;
      w.allow_backward_nav = el.querySelector("#r-back").checked;
      w.shuffle_questions = el.querySelector("#r-sq").checked;
      w.shuffle_options = el.querySelector("#r-so").checked;
      w.require_fullscreen = el.querySelector("#r-fs").checked;
      w.require_seb_or_kiosk = el.querySelector("#r-seb").checked;
      localStorage.setItem(
        "cr_teacher_rules",
        JSON.stringify({
          duration_minutes: w.duration_minutes,
          pass_marks: w.pass_marks,
          max_attempts: w.max_attempts,
          warning_threshold: w.warning_threshold,
          violation_consequence: w.violation_consequence,
          result_release_mode: w.result_release_mode,
          allow_backward_nav: w.allow_backward_nav,
          shuffle_questions: w.shuffle_questions,
          shuffle_options: w.shuffle_options,
          require_fullscreen: w.require_fullscreen,
          require_seb_or_kiosk: w.require_seb_or_kiosk,
        })
      );
      toast("Default assessment rules saved", "success");
    };
  }

  function renderMonitor(el) {
    const m = state.monitorData;
    const lc = m?.live_counts || {};
    const rs = m?.report_summary || {};
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Live Monitor &amp; Reports</h2>
            <p class="card-sub">Track active attempts, network status, violations, grading &amp; Excel/PDF exports</p>
          </div>
          <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;">
            <select id="monitor-assess-select" style="padding:0.45rem;border-radius:8px;border:1px solid var(--border-strong);">
              ${state.assessments.map((a) => `<option value="${a.id}" ${a.id === state.selectedAssessmentId ? "selected" : ""}>${esc(a.title)}</option>`).join("")}
            </select>
            ${
              m
                ? `<button type="button" class="btn btn-outline btn-sm" id="mon-refresh-btn">Refresh</button>
                   <button type="button" class="btn btn-outline btn-sm" id="mon-xlsx">Excel (.xlsx)</button>
                   <button type="button" class="btn btn-primary btn-sm" id="mon-pdf">PDF Report</button>
                   ${!m.assessment.results_released ? `<button type="button" class="btn btn-emerald btn-sm" id="mon-release-btn">Release Results</button>` : `<span class="badge badge-emerald">Released</span>`}`
                : ""
            }
          </div>
        </div>

        ${
          m
            ? `<div class="kpi-grid" style="margin-bottom:1rem;">
                <div class="kpi-card"><div class="kpi-label">Joined / Attending</div><div class="kpi-value">${lc.joined_students} / ${lc.currently_attending}</div></div>
                <div class="kpi-card"><div class="kpi-label">Submitted</div><div class="kpi-value">${lc.submitted_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Disconnected</div><div class="kpi-value">${lc.disconnected_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Avg / High / Low</div><div class="kpi-value">${rs.avg_percentage}%</div><div class="kpi-sub">${rs.highest_percentage}% / ${rs.lowest_percentage}%</div></div>
              </div>

              <div class="table-wrap">
                <table>
                  <thead><tr><th>Roll / Student</th><th>Attendance</th><th>Session</th><th>Network</th><th>Progress</th><th>Score</th><th>Violations</th><th>Action</th></tr></thead>
                  <tbody>
                    ${m.student_progress
                      .map(
                        (sp) => `<tr>
                        <td><strong>${esc(sp.roll_number)}</strong><div style="font-size:0.75rem;color:var(--text-muted);">${esc(sp.student_name)}</div></td>
                        <td><span class="badge ${sp.attendance_status === "present" ? "badge-emerald" : sp.attendance_status === "absent" ? "badge-danger" : "badge-amber"}">${esc(sp.attendance_status)}</span></td>
                        <td><span class="badge badge-blue">${esc(sp.attempt_status)}</span></td>
                        <td><span class="badge ${sp.connection_status === "disconnected" ? "badge-amber" : "badge-emerald"}">${esc(sp.connection_status)}</span></td>
                        <td>${sp.attempt_id ? `Q${sp.current_question}/${sp.total_questions}` : "—"}</td>
                        <td>${sp.percentage != null ? `${sp.percentage}%` : "—"}</td>
                        <td>${sp.violation_count > 0 ? `<span class="badge badge-amber">${sp.violation_count}</span>` : "0"}</td>
                        <td>${sp.attempt_id ? `<button type="button" class="btn btn-outline btn-sm grade-att-btn" data-att="${sp.attempt_id}">Grade</button>` : "—"}</td>
                      </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
            : `<p>Select an assessment to monitor.</p>`
        }
      </div>

      ${
        m
          ? `<div class="split-2">
              <div class="card">
                <div class="card-header"><h3 class="card-title">Browser Violations (${m.violations.length})</h3></div>
                <div class="table-wrap">
                  <table>
                    <thead><tr><th>Student</th><th>Event</th><th>Status</th><th>Review</th></tr></thead>
                    <tbody>
                      ${m.violations
                        .map(
                          (v) => `<tr>
                          <td>${esc(v.roll_number)}<div style="font-size:0.73rem;color:var(--text-muted);">${esc(v.created_at)}</div></td>
                          <td class="mono">${esc(v.event_type)}</td>
                          <td><span class="badge ${v.review_status === "excused" ? "badge-emerald" : v.review_status === "confirmed" ? "badge-danger" : "badge-amber"}">${esc(v.review_status || "unreviewed")}</span></td>
                          <td style="white-space:nowrap;">
                            <button type="button" class="btn btn-outline btn-sm rev-viol-btn" data-vid="${v.id}" data-stat="excused">Excuse</button>
                            <button type="button" class="btn btn-danger btn-sm rev-viol-btn" data-vid="${v.id}" data-stat="confirmed">Confirm</button>
                          </td>
                        </tr>`
                        )
                        .join("") || `<tr><td colspan="4">No browser violations recorded.</td></tr>`}
                    </tbody>
                  </table>
                </div>
              </div>

              <div class="card">
                <div class="card-header"><h3 class="card-title">Network Disconnections (${m.network_events.length})</h3></div>
                <div class="table-wrap">
                  <table>
                    <thead><tr><th>Time</th><th>Student</th><th>Event</th><th>Duration</th></tr></thead>
                    <tbody>
                      ${m.network_events
                        .map(
                          (ne) => `<tr>
                          <td style="font-size:0.75rem;">${esc(ne.created_at)}</td>
                          <td>${esc(ne.roll_number)} · ${esc(ne.student_name)}</td>
                          <td><span class="badge ${ne.event_type === "disconnected" ? "badge-amber" : "badge-emerald"}">${esc(ne.event_type)}</span></td>
                          <td>${ne.offline_seconds}s</td>
                        </tr>`
                        )
                        .join("") || `<tr><td colspan="4">No network interruptions logged.</td></tr>`}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>`
          : ""
      }
    `;

    const sel = el.querySelector("#monitor-assess-select");
    if (sel) {
      sel.onchange = async () => {
        state.selectedAssessmentId = Number(sel.value);
        state.monitorData = await api(`/api/teacher/assessments/${state.selectedAssessmentId}/monitor`);
        render();
      };
    }
    if (m) {
      el.querySelector("#mon-refresh-btn").onclick = async () => {
        state.monitorData = await api(`/api/teacher/assessments/${state.selectedAssessmentId}/monitor`);
        render();
      };
      el.querySelector("#mon-xlsx").onclick = () => downloadFile(`/api/teacher/assessments/${m.assessment.id}/export?fmt=xlsx`, "report.xlsx");
      el.querySelector("#mon-pdf").onclick = () => downloadFile(`/api/teacher/assessments/${m.assessment.id}/export?fmt=pdf`, "report.pdf");
      const relBtn = el.querySelector("#mon-release-btn");
      if (relBtn) {
        relBtn.onclick = async () => {
          await api(`/api/teacher/assessments/${m.assessment.id}/release-results?auto_share_whatsapp=true`, { method: "POST" });
          toast("Results released!", "success");
          await loadAll();
          render();
        };
      }
      el.querySelectorAll(".grade-att-btn").forEach((b) => {
        b.onclick = () => openGradingModal(m.assessment.id, Number(b.dataset.att));
      });
      el.querySelectorAll(".rev-viol-btn").forEach((b) => {
        b.onclick = async () => {
          await api(`/api/teacher/assessments/${m.assessment.id}/violations/${b.dataset.vid}/review`, {
            method: "POST",
            body: JSON.stringify({ review_status: b.dataset.stat, review_notes: `Reviewed by ${user.full_name}` }),
          });
          toast(`Violation marked as ${b.dataset.stat}`, "success");
          state.monitorData = await api(`/api/teacher/assessments/${m.assessment.id}/monitor`);
          render();
        };
      });
    }
  }

  async function openGradingModal(assessmentId, attemptId) {
    const data = await api(`/api/teacher/assessments/${assessmentId}/attempts/${attemptId}/grade`);
    openModal({
      title: `Evaluate Attempt #${data.attempt.attempt_number} — ${data.attempt.student_name}`,
      bodyHtml: `
        <form id="grading-form" style="display:flex;flex-direction:column;gap:0.85rem;">
          ${data.items
            .map(
              (item, idx) => `
            <div style="border:1px solid var(--border);border-radius:8px;padding:0.75rem;background:var(--bg-subtle);">
              <strong>Q${idx + 1} (${esc(item.question_type)} · ${item.marks}m)</strong>
              <p style="margin:0.35rem 0;">${esc(item.prompt)}</p>
              <div style="font-size:0.82rem;"><strong>Student Answer:</strong> <span class="mono">${esc(JSON.stringify(item.student_answer))}</span></div>
              <div style="font-size:0.82rem;color:var(--text-muted);"><strong>Key:</strong> ${esc(JSON.stringify(item.correct_answer))}</div>
              <div class="form-grid" style="margin-top:0.5rem;">
                <div class="field"><label>Marks Awarded</label><input type="number" step="0.5" min="0" max="${item.marks}" class="g-marks" data-qid="${item.question_id}" value="${item.marks_awarded || 0}" /></div>
                <div class="field"><label>Feedback</label><input type="text" class="g-fb" data-qid="${item.question_id}" value="${esc(item.teacher_feedback || "")}" /></div>
              </div>
            </div>`
            )
            .join("")}
          <button type="submit" class="btn btn-primary">Save Evaluation</button>
        </form>
      `,
      onMount: ({ close }) => {
        document.getElementById("grading-form").onsubmit = async (e) => {
          e.preventDefault();
          const grades = Array.from(document.querySelectorAll(".g-marks")).map((inp) => ({
            question_id: Number(inp.dataset.qid),
            marks_awarded: Number(inp.value) || 0,
            teacher_feedback: document.querySelector(`.g-fb[data-qid="${inp.dataset.qid}"]`).value,
          }));
          await api(`/api/teacher/assessments/${assessmentId}/attempts/${attemptId}/grade`, {
            method: "POST",
            body: JSON.stringify({ grades }),
          });
          toast("Grades saved", "success");
          close();
          await loadAll();
          render();
        };
      },
    });
  }

  function renderWhatsAppLog(el) {
    el.innerHTML = `
      <div class="card">
        <div class="card-header"><h2 class="card-title">WhatsApp Dispatch Log</h2></div>
        <div class="split-2">
          ${state.dispatches
            .map(
              (d) => `
            <div style="border:1px solid var(--border);border-radius:10px;overflow:hidden;">
              <div class="wa-header"><span>${esc(d.recipient_group_name)} · ${esc(d.event_type)}</span><span>${esc(d.delivery_status)}</span></div>
              <div style="padding:0.85rem;display:flex;gap:0.85rem;flex-wrap:wrap;">
                ${d.qr_image_url ? `<img src="${esc(d.qr_image_url)}" alt="Exam QR" style="width:92px;height:92px;border:1px solid var(--border);border-radius:6px;background:#fff;padding:4px;" />` : ""}
                <div class="wa-bubble" style="flex:1;min-width:190px;">${esc(d.message_text)}</div>
              </div>
            </div>`
            )
            .join("") || `<p>No dispatches yet.</p>`}
        </div>
      </div>
    `;
  }

  await loadAll();
  render();

  const syncTimer = setInterval(async () => {
    if (!container.isConnected) {
      clearInterval(syncTimer);
      return;
    }
    if (document.visibilityState !== "visible" || activeTab === "create") return;
    if (document.getElementById("app-dialog")?.open) return;
    try {
      await loadAll();
      render();
    } catch (_) {}
  }, 15000);
}
