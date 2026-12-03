import { api, downloadFile, esc, openModal, toast } from "../api.js";

const TEACHER_TABS = [
  { id: "dashboard", label: "Dashboard & Classes" },
  { id: "assessments", label: "Assessments & Attendance" },
  { id: "create", label: "Create Assessment (AI Wizard)" },
  { id: "monitor", label: "Live Monitor & Reports" },
  { id: "whatsapp", label: "WhatsApp Dispatch Log" },
];

export async function renderTeacherView(container, user) {
  let activeTab = "dashboard";
  const now = new Date();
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
      window_end: new Date(now.getTime() + 7 * 86400000).toISOString().slice(0, 16),
      duration_minutes: 30,
      per_question_seconds: 0,
      pass_marks: 40,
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
      allow_backward_nav: true,
      shuffle_questions: true,
      shuffle_options: true,
      max_attempts: 1,
      score_policy: "highest",
      warning_threshold: 3,
      violation_consequence: "auto_submit",
      result_release_mode: "manual",
      show_answer_key: "after_release",
      show_explanations: true,
      show_leaderboard: true,
      require_fullscreen: true,
      block_clipboard_shortcuts: true,
      require_seb_or_kiosk: false,
    },
    builderQuestions: [
      {
        question_type: "mcq",
        difficulty: "easy",
        topic: "Core Concepts",
        per_question_seconds: 45,
        prompt: "Which data structure operates on FIFO (First-In First-Out) ordering?",
        options: ["Stack", "Queue", "Binary Tree", "Graph"],
        correct_answer: "Queue",
        explanation: "A Queue enqueues at the rear and dequeues from the front (FIFO).",
        marks: 2,
      },
      {
        question_type: "true_false",
        difficulty: "easy",
        topic: "Core Concepts",
        per_question_seconds: 30,
        prompt: "True or False: Searching in a balanced AVL tree takes O(log n) worst-case time.",
        options: ["True", "False"],
        correct_answer: "True",
        explanation: "AVL trees maintain height O(log n), ensuring O(log n) search.",
        marks: 1,
      },
    ],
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
      if (!state.wizard.section_id && state.allSections.length) {
        state.wizard.section_id = state.allSections[0].section_id;
      }
      if (!state.wizard.subject_id && state.allSubjects.length) {
        state.wizard.subject_id = state.allSubjects[0].subject_id;
      }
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

  function render() {
    container.innerHTML = `
      <div class="workspace">
        <aside class="sidebar" aria-label="Teacher Navigation">
          <div class="nav-section-label">Teacher Portal</div>
          <div class="nav-list">
            ${TEACHER_TABS.map(
              (t) => `<button type="button" class="nav-item ${activeTab === t.id ? "active" : ""}" data-tab="${t.id}">${esc(t.label)}</button>`
            ).join("")}
          </div>
          <div style="margin-top:1rem;padding-top:0.75rem;border-top:1px solid var(--border);font-size:0.76rem;color:var(--text-muted);">
            Faculty<br><strong style="color:var(--text-primary);">${esc(user.full_name)}</strong>
          </div>
        </aside>
        <section class="main-content" id="teacher-tab-body"></section>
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
    else if (activeTab === "monitor") renderMonitor(body);
    else renderWhatsAppLog(body);
  }

  function renderDashboard(el) {
    const d = state.dash;
    const q = state.studentSearch.trim().toLowerCase();
    const filteredStudents = state.students.filter(
      (s) => !q || s.full_name.toLowerCase().includes(q) || s.roll_number.toLowerCase().includes(q)
    );

    el.innerHTML = `
      <div class="grid-4" style="grid-template-columns:repeat(auto-fit,minmax(165px,1fr));">
        <div class="kpi-card"><div class="kpi-label">Assigned Classes</div><div class="kpi-value">${d.assigned_classes_count}</div></div>
        <div class="kpi-card"><div class="kpi-label">Assigned Subjects</div><div class="kpi-value">${d.assigned_subjects_count}</div></div>
        <div class="kpi-card"><div class="kpi-label">Total Students</div><div class="kpi-value">${d.total_students}</div></div>
        <div class="kpi-card"><div class="kpi-label">Active / Upcoming</div><div class="kpi-value">${d.active_assessments} / ${d.upcoming_assessments}</div></div>
        <div class="kpi-card"><div class="kpi-label">Completed</div><div class="kpi-value">${d.completed_assessments}</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div><h2 class="card-title">Assigned Classes &amp; Subjects</h2><p class="card-sub">Classes allocated to you for assessments and attendance</p></div>
            <button type="button" class="btn btn-primary btn-sm" id="dash-new-exam">+ New AI Assessment</button>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Class &amp; Section</th><th>Subject</th><th>WhatsApp Group</th></tr></thead>
              <tbody>
                ${state.assignments
                  .map(
                    (a) => `<tr>
                    <td>${esc(a.class_name)} (Sec ${esc(a.section_name)})</td>
                    <td><strong>${esc(a.subject_code)}</strong> — ${esc(a.subject_name)}</td>
                    <td>${a.whatsapp_group_name ? `<span class="badge badge-green">${esc(a.whatsapp_group_name)}</span>` : "—"}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Recent Released Results</h3></div>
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
          <div><h3 class="card-title">Class Roster &amp; Student Search</h3><p class="card-sub">Search students by registration number or name</p></div>
          <input id="stu-search-box" value="${esc(state.studentSearch)}" placeholder="Search registration no or name..." style="padding:0.45rem 0.7rem;border:1px solid var(--border-strong);border-radius:6px;width:100%;max-width:280px;" />
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Reg / Roll No</th><th>Name</th><th>Email</th><th>Accommodations</th></tr></thead>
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
    el.querySelector("#stu-search-box").oninput = (e) => {
      state.studentSearch = e.target.value;
      renderDashboard(el);
    };
  }

  function renderAssessments(el) {
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Assessments, Attendance, PINs &amp; QR Codes</h2>
            <p class="card-sub">Mark per-assessment attendance, publish to generate PIN + QR, monitor live, and release results</p>
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="goto-create-btn">+ 7-Step Assessment Wizard</button>
        </div>
        <div style="display:flex;flex-direction:column;gap:0.9rem;">
          ${state.assessments
            .map(
              (a) => `
            <div class="card" style="padding:1rem;background:var(--bg-subtle);">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap;">
                <div>
                  <div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                    <strong style="font-size:1rem;">${esc(a.title)}</strong>
                    <span class="badge ${a.status === "published" ? "badge-green" : "badge-amber"}">${esc(a.status.toUpperCase())}</span>
                    <span class="badge ${a.attendance_finalized ? "badge-green" : "badge-amber"}">${a.attendance_finalized ? `Attendance Finalized (${a.present_count} Present)` : "Attendance Pending"}</span>
                    <span class="badge ${a.results_released ? "badge-blue" : ""}">${a.results_released ? "Results Released" : "Results Hidden"}</span>
                  </div>
                  <div style="font-size:0.82rem;color:var(--text-secondary);margin-top:0.35rem;">
                    ${esc(a.subject_code)} · ${esc(a.class_name)} (Sec ${esc(a.section_name)}) ·
                    ${a.question_count} Questions · ${a.duration_minutes} min · Attempts: ${a.attempt_count}
                  </div>
                  <div class="mono" style="font-size:0.78rem;color:var(--text-muted);margin-top:0.25rem;">
                    PIN: <strong>${esc(a.assessment_pin || "—")}</strong> · QR Code: <strong>${esc(a.access_code)}</strong>
                  </div>
                </div>
                <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
                  <button type="button" class="btn btn-outline btn-sm att-btn" data-id="${a.id}">Mark Attendance</button>
                  ${
                    a.status !== "published"
                      ? `<button type="button" class="btn btn-emerald btn-sm pub-btn" data-id="${a.id}">Publish (PIN + QR)</button>`
                      : `<button type="button" class="btn btn-outline btn-sm qr-btn" data-id="${a.id}" data-code="${esc(a.access_code)}" data-pin="${esc(a.assessment_pin || "")}" data-title="${esc(a.title)}">View PIN &amp; QR</button>`
                  }
                  <button type="button" class="btn btn-primary btn-sm mon-btn" data-id="${a.id}">Live Monitor &amp; Grade</button>
                  ${
                    a.status === "published" && !a.results_released
                      ? `<button type="button" class="btn btn-emerald btn-sm rel-btn" data-id="${a.id}">Release Results</button>`
                      : ""
                  }
                  <button type="button" class="btn btn-danger btn-sm del-ass-btn" data-id="${a.id}" data-title="${esc(a.title)}">Delete</button>
                </div>
              </div>
            </div>`
            )
            .join("") || `<p>No assessments created yet.</p>`}
        </div>
      </div>
    `;

    el.querySelector("#goto-create-btn").onclick = () => {
      activeTab = "create";
      render();
    };
    el.querySelectorAll(".att-btn").forEach((btn) => {
      btn.onclick = () => openAttendanceModal(Number(btn.dataset.id));
    });
    el.querySelectorAll(".pub-btn").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const res = await api(`/api/teacher/assessments/${btn.dataset.id}/publish?auto_share_whatsapp=true`, { method: "POST" });
          toast(`Published! PIN: ${res.assessment_pin}`, "success");
          await loadAll();
          render();
          showQrModal(res.assessment.id, res.assessment.access_code, res.assessment.assessment_pin, res.assessment.title);
        } catch (err) {
          toast(err.message, "danger");
        } finally {
          btn.disabled = false;
        }
      };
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
      title: `Attendance Management — ${data.assessment.title}`,
      bodyHtml: `
        <p style="margin-top:0;font-size:0.84rem;color:var(--text-secondary);">
          Mark each assigned student <strong>Present</strong> or <strong>Absent</strong>. Absent students are blocked only from this assessment (their general account stays active).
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
                  <label>Authorized Correction Reason * (Attendance already finalized)</label>
                  <input id="att-correction-reason" required placeholder="e.g. Late arrival verified by invigilator" />
                </div>`
              : ""
          }
          <button type="submit" class="btn btn-emerald">${isFinal ? "Save Authorized Correction" : "Review &amp; Finalize Attendance"}</button>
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
      title: `Assessment PIN & QR Code — ${title}`,
      bodyHtml: `
        <div style="display:flex;gap:1.25rem;align-items:center;flex-wrap:wrap;">
          <div class="qr-frame">
            <img src="/api/assessments/${assessmentId}/qr.png" alt="Exam Access QR Code" />
            <span class="mono" style="font-size:0.85rem;font-weight:700;">PIN: ${esc(pin || "—")}</span>
          </div>
          <div style="flex:1;min-width:220px;">
            <div style="font-size:1.15rem;margin-bottom:0.5rem;">Unique Assessment PIN: <strong class="mono badge badge-blue" style="font-size:1rem;">${esc(pin || "—")}</strong></div>
            <div class="field"><label>QR Join URL (Code: ${esc(accessCode)})</label><input readonly value="${esc(joinUrl)}" class="mono" /></div>
            <div style="display:flex;gap:0.5rem;margin-top:0.75rem;flex-wrap:wrap;">
              <button type="button" class="btn btn-outline btn-sm" id="copy-join-url-btn">Copy Link</button>
              <button type="button" class="btn btn-emerald btn-sm" id="resend-wa-qr-btn">Resend to WhatsApp Group</button>
            </div>
          </div>
        </div>
      `,
      onMount: () => {
        document.getElementById("copy-join-url-btn").onclick = async () => {
          await navigator.clipboard?.writeText(joinUrl).catch(() => {});
          toast("Link copied", "success");
        };
        document.getElementById("resend-wa-qr-btn").onclick = async () => {
          await api(`/api/whatsapp/dispatches/${assessmentId}/resend`, {
            method: "POST",
            body: JSON.stringify({ event_type: "exam_published_qr" }),
          });
          toast("Dispatched to class WhatsApp group", "success");
          await loadAll();
        };
      },
    });
  }

  function renderCreateWizard(el) {
    const w = state.wizard;
    const steps = [
      "1. Class & Subject",
      "2. Schedule & Info",
      "3. Teaching Material",
      "4. AI Questions",
      "5. Review & Edit",
      "6. Rules & Draft",
      "7. Preview & Publish",
    ];
    const totalMarks = state.builderQuestions.reduce((acc, q) => acc + (Number(q.marks) || 0), 0);

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">7-Step Smart Assessment Creation &amp; AI Question Generator</h2>
            <p class="card-sub">Upload PPTX/PDF/DOCX/Notes, generate material-grounded questions with AI, review &amp; edit every item before publishing</p>
          </div>
          <span class="badge badge-blue">Total Marks: ${totalMarks} · Questions: ${state.builderQuestions.length}</span>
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

        <div style="display:flex;justify-content:space-between;margin-top:1.2rem;padding-top:0.9rem;border-top:1px solid var(--border);">
          <button type="button" class="btn btn-outline" id="wiz-prev" ${state.wizardStep === 1 ? "disabled" : ""}>← Previous Step</button>
          <div style="display:flex;gap:0.5rem;">
            ${
              state.wizardStep < 7
                ? `<button type="button" class="btn btn-primary" id="wiz-next">Next Step →</button>`
                : `<button type="button" class="btn btn-outline" id="wiz-save-draft">Save as Draft</button>
                   <button type="button" class="btn btn-emerald" id="wiz-publish">Approve &amp; Publish (Generate PIN + QR)</button>`
            }
          </div>
        </div>
      </div>
    `;

    const body = document.getElementById("wizard-step-body");
    if (state.wizardStep === 1) {
      if (state.assignments.length) {
        body.innerHTML = `
          <div class="field">
            <label>Select Assigned Class, Section &amp; Subject</label>
            <select id="w-asg">
              ${state.assignments.map((a, i) => `<option value="${i}" ${w.assignmentIdx === i ? "selected" : ""}>${esc(a.subject_code)} - ${esc(a.subject_name)} · ${esc(a.class_name)} (Section ${esc(a.section_name)})</option>`).join("")}
            </select>
          </div>
          <label class="toggle-item" style="margin-top:0.85rem;">
            <input type="checkbox" id="w-open-access" ${w.is_open_access ? "checked" : ""} />
            <div>
              <strong>Open Access (Allow any student with PIN or QR code to join)</strong>
              <div style="font-size:0.78rem;color:var(--text-muted);">Recommended if students from other sections or newly registered devices will join via QR/PIN.</div>
            </div>
          </label>
        `;
        body.querySelector("#w-asg").onchange = (e) => { w.assignmentIdx = Number(e.target.value); };
        body.querySelector("#w-open-access").onchange = (e) => { w.is_open_access = e.target.checked; };
      } else {
        body.innerHTML = `
          <div style="padding:0.75rem 0.9rem;border-radius:var(--radius-sm);background:var(--sky-soft);border:1px solid #bae6fd;margin-bottom:0.9rem;font-size:0.85rem;">
            <strong>Open Access Mode Active:</strong> You don't have Admin-assigned sections yet, so you can publish directly to any class/subject below and share the generated PIN or QR code with any student.
          </div>
          <div class="form-grid">
            <div class="field">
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
            </div>
          </div>
          <label class="toggle-item" style="margin-top:0.85rem;">
            <input type="checkbox" id="w-open-access" ${w.is_open_access ? "checked" : ""} />
            <div>
              <strong>Open Access (Allow any student with PIN or QR code to join)</strong>
              <div style="font-size:0.78rem;color:var(--text-muted);">Any signed-in student who enters the generated PIN or scans the QR code can join and take this assessment.</div>
            </div>
          </label>
        `;
        body.querySelector("#w-sec").onchange = (e) => { w.section_id = Number(e.target.value); };
        body.querySelector("#w-sub").onchange = (e) => { w.subject_id = Number(e.target.value); };
        body.querySelector("#w-open-access").onchange = (e) => { w.is_open_access = e.target.checked; };
      }
    } else if (state.wizardStep === 2) {
      body.innerHTML = `
        <div class="form-grid">
          <div class="field" style="grid-column:1/-1;"><label>Assessment Title *</label><input id="w-title" value="${esc(w.title)}" placeholder="e.g. CS201 Unit 3 Assessment" /></div>
          <div class="field"><label>Assessment Date</label><input id="w-date" type="date" value="${esc(w.assessment_date)}" /></div>
          <div class="field"><label>Start Time</label><input id="w-time" type="time" value="${esc(w.start_time)}" /></div>
          <div class="field"><label>Overall Duration (min)</label><input id="w-dur" type="number" min="1" value="${w.duration_minutes}" /></div>
          <div class="field"><label>Pass Percentage (%)</label><input id="w-pass" type="number" min="0" max="100" value="${w.pass_marks}" /></div>
          <div class="field" style="grid-column:1/-1;"><label>Instructions</label><textarea id="w-desc" rows="3" placeholder="Answer all questions within the allotted time.">${esc(w.description)}</textarea></div>
        </div>
      `;
      const sync2 = () => {
        w.title = body.querySelector("#w-title").value;
        w.assessment_date = body.querySelector("#w-date").value;
        w.start_time = body.querySelector("#w-time").value;
        w.duration_minutes = Number(body.querySelector("#w-dur").value) || 30;
        w.pass_marks = Number(body.querySelector("#w-pass").value) || 40;
        w.description = body.querySelector("#w-desc").value;
      };
      body.querySelectorAll("input,textarea").forEach((inp) => inp.oninput = sync2);
    } else if (state.wizardStep === 3) {
      body.innerHTML = `
        <div class="grid-2">
          <form id="mat-upload-form" class="card" style="padding:0.9rem;background:var(--bg-subtle);">
            <h4 style="margin:0 0 0.6rem;">Upload Lesson Material (PPTX / PDF / DOCX / TXT)</h4>
            <div class="field"><label>Material Title</label><input name="title" placeholder="Lecture 5 Slides" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Choose File</label><input type="file" name="file" accept=".pptx,.ppt,.pdf,.docx,.doc,.txt,.md" required /></div>
            <button type="submit" class="btn btn-primary btn-sm" style="margin-top:0.7rem;">Upload &amp; Extract Text</button>
          </form>

          <form id="mat-notes-form" class="card" style="padding:0.9rem;background:var(--bg-subtle);">
            <h4 style="margin:0 0 0.6rem;">Or Paste Teaching Notes</h4>
            <div class="field"><label>Title</label><input name="title" required placeholder="Topic Notes" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Lecture Text</label><textarea name="content" rows="4" required placeholder="Paste key definitions, theorems, or notes..."></textarea></div>
            <button type="submit" class="btn btn-emerald btn-sm" style="margin-top:0.7rem;">Save Text Material</button>
          </form>
        </div>

        <div class="table-wrap" style="margin-top:0.9rem;">
          <table>
            <thead><tr><th>Use for AI</th><th>Title</th><th>File</th><th>Words</th><th>Preview</th></tr></thead>
            <tbody>
              ${state.materials
                .map(
                  (m) => `<tr>
                  <td><input type="checkbox" class="mat-check" value="${m.id}" ${w.selectedMaterialIds.includes(m.id) ? "checked" : ""} /></td>
                  <td><strong>${esc(m.title)}</strong></td>
                  <td><span class="badge">${esc(m.file_type.toUpperCase())}</span> ${esc(m.filename)}</td>
                  <td>${m.word_count}</td>
                  <td style="font-size:0.76rem;color:var(--text-muted);">${esc(m.extracted_text.slice(0, 110))}…</td>
                </tr>`
                )
                .join("") || `<tr><td colspan="5">No materials uploaded yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      `;
      body.querySelector("#mat-upload-form").onsubmit = async (e) => {
        e.preventDefault();
        const fileInput = e.target.querySelector('input[type="file"]');
        const fileObj = fileInput?.files?.[0];
        if (fileObj && fileObj.size > 4.2 * 1024 * 1024) {
          return toast("File exceeds 4.2 MB limit. Please upload a smaller PDF/PPTX/DOCX or paste lecture notes.", "warn", 6000);
        }
        const fd = new FormData(e.target);
        const asg = state.assignments[w.assignmentIdx];
        if (asg) fd.append("subject_id", String(asg.subject_id));
        try {
          const res = await api("/api/teacher/materials/upload", { method: "POST", body: fd });
          w.selectedMaterialIds.push(res.material.id);
          toast(`Uploaded & extracted ${res.material.word_count} words`, "success");
          await loadAll();
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        }
      };
      body.querySelector("#mat-notes-form").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const asg = state.assignments[w.assignmentIdx];
        try {
          const res = await api("/api/teacher/materials/text", {
            method: "POST",
            body: JSON.stringify({ subject_id: asg?.subject_id || null, title: fd.get("title"), content: fd.get("content") }),
          });
          w.selectedMaterialIds.push(res.material.id);
          toast("Lecture notes saved", "success");
          await loadAll();
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        }
      };
      body.querySelectorAll(".mat-check").forEach((cb) => {
        cb.onchange = () => {
          const id = Number(cb.value);
          if (cb.checked && !w.selectedMaterialIds.includes(id)) w.selectedMaterialIds.push(id);
          if (!cb.checked) w.selectedMaterialIds = w.selectedMaterialIds.filter((x) => x !== id);
        };
      });
    } else if (state.wizardStep === 4) {
      const savedAiKey = localStorage.getItem("classrecap_ai_key") || "";
      const savedAiProv = localStorage.getItem("classrecap_ai_provider") || "auto";
      body.innerHTML = `
        <div class="badge badge-amber" style="display:block;padding:0.65rem;border-radius:8px;margin-bottom:0.9rem;">
          Teacher Approval Policy: AI generates draft questions from your selected materials. Review and edit in Step 5 before publishing.
        </div>
        <div class="form-grid">
          <div class="field"><label>Number of Questions</label><input id="ai-cnt" type="number" min="1" max="30" value="${w.aiCount}" /></div>
          <div class="field"><label>Difficulty</label>
            <select id="ai-diff">
              <option value="easy" ${w.aiDifficulty === "easy" ? "selected" : ""}>Easy</option>
              <option value="medium" ${w.aiDifficulty === "medium" ? "selected" : ""}>Medium</option>
              <option value="hard" ${w.aiDifficulty === "hard" ? "selected" : ""}>Hard</option>
              <option value="mixed" ${w.aiDifficulty === "mixed" ? "selected" : ""}>Mixed (Easy/Med/Hard)</option>
            </select>
          </div>
          <div class="field"><label>Marks per Question</label><input id="ai-marks" type="number" min="0.5" step="0.5" value="${w.aiMarks}" /></div>
          <div class="field"><label>Individual Question Timer (sec)</label><input id="ai-sec" type="number" min="0" value="${w.aiPerQSec}" /></div>
          <div class="field"><label>Topic Focus (Optional)</label><input id="ai-topic" value="${esc(w.aiTopic)}" placeholder="e.g. AVL trees, Dijkstra" /></div>
          <div class="field">
            <label>Question Types</label>
            <div style="display:flex;gap:0.5rem;">
              <label class="checkbox-row" style="flex:1;"><input type="checkbox" id="ai-mcq" ${w.aiMcq ? "checked" : ""} /> MCQ</label>
              <label class="checkbox-row" style="flex:1;"><input type="checkbox" id="ai-tf" ${w.aiTf ? "checked" : ""} /> True/False</label>
            </div>
          </div>
          <div class="field"><label>AI Engine</label>
            <select id="ai-provider">
              <option value="auto" ${savedAiProv === "auto" ? "selected" : ""}>Auto (Gemini / OpenAI if key set)</option>
              <option value="gemini" ${savedAiProv === "gemini" ? "selected" : ""}>Google Gemini API</option>
              <option value="openai" ${savedAiProv === "openai" ? "selected" : ""}>OpenAI API</option>
            </select>
          </div>
          <div class="field"><label>Gemini or OpenAI API Key (Optional)</label><input id="ai-key" type="password" value="${esc(savedAiKey)}" placeholder="AIza... or sk-..." /></div>
          <div class="field" style="grid-column:1/-1;"><label>Quick Class Recap Notes (Optional if no file uploaded)</label><textarea id="ai-notes" rows="3" placeholder="Paste today's class summary or key points here...">${esc(w.rawNotes)}</textarea></div>
        </div>
        <div style="display:flex;gap:0.6rem;margin-top:1rem;flex-wrap:wrap;">
          <button type="button" class="btn btn-primary" id="run-ai-gen-btn">Generate Draft Questions</button>
          <button type="button" class="btn btn-outline" id="replace-ai-gen-btn">Regenerate &amp; Replace Existing</button>
        </div>
      `;
      const runGen = async (replace) => {
        w.aiCount = Number(body.querySelector("#ai-cnt").value) || 5;
        w.aiDifficulty = body.querySelector("#ai-diff").value;
        w.aiMarks = Number(body.querySelector("#ai-marks").value) || 2;
        w.aiPerQSec = Number(body.querySelector("#ai-sec").value) || 0;
        w.aiTopic = body.querySelector("#ai-topic").value;
        w.aiMcq = body.querySelector("#ai-mcq").checked;
        w.aiTf = body.querySelector("#ai-tf").checked;
        w.rawNotes = body.querySelector("#ai-notes").value;
        const aiProv = body.querySelector("#ai-provider").value;
        const aiKey = body.querySelector("#ai-key").value.trim();
        localStorage.setItem("classrecap_ai_provider", aiProv);
        if (aiKey) localStorage.setItem("classrecap_ai_key", aiKey);

        const qtypes = [];
        if (w.aiMcq) qtypes.push("mcq");
        if (w.aiTf) qtypes.push("true_false");
        const matIds = w.selectedMaterialIds.length ? w.selectedMaterialIds : state.materials.slice(0, 1).map((m) => m.id);
        try {
          const res = await api("/api/teacher/ai/generate-questions", {
            method: "POST",
            body: JSON.stringify({
              material_ids: matIds,
              raw_notes: w.rawNotes,
              topic: w.aiTopic,
              num_questions: w.aiCount,
              difficulty: w.aiDifficulty,
              question_types: qtypes.length ? qtypes : ["mcq"],
              marks_per_question: w.aiMarks,
              per_question_seconds: w.aiPerQSec,
              ai_provider: aiProv,
              api_key: aiKey || null,
            }),
          });
          if (replace) state.builderQuestions = res.questions;
          else state.builderQuestions = [...state.builderQuestions, ...res.questions];
          toast(`Generated ${res.questions.length} grounded draft questions (${res.engine}). Please review in Step 5.`, "success");
          state.wizardStep = 5;
          renderCreateWizard(el);
        } catch (err) {
          toast(err.message, "danger");
        }
      };
      body.querySelector("#run-ai-gen-btn").onclick = () => runGen(false);
      body.querySelector("#replace-ai-gen-btn").onclick = () => runGen(true);
    } else if (state.wizardStep === 5) {
      body.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.8rem;flex-wrap:wrap;gap:0.5rem;">
          <strong>Review, Edit, or Add Questions (${state.builderQuestions.length})</strong>
          <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="mcq">+ MCQ</button>
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="true_false">+ True/False</button>
            <button type="button" class="btn btn-outline btn-sm add-q-btn" data-type="short_answer">+ Short Answer</button>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:0.75rem;">
          ${state.builderQuestions
            .map(
              (q, i) => `
            <div class="card" style="padding:0.9rem;background:var(--bg-subtle);" data-qidx="${i}">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.5rem;">
                <div>
                  <strong>Q${i + 1}</strong>
                  <span class="badge badge-blue">${esc(q.question_type)}</span>
                  <span class="badge">${esc(q.difficulty || "medium")}</span>
                </div>
                <button type="button" class="btn btn-outline btn-sm remove-q-btn" data-idx="${i}">Delete</button>
              </div>
              <div class="form-grid">
                <div class="field" style="grid-column:1/-1;"><label>Question Text</label><textarea class="q-prompt" rows="2">${esc(q.prompt)}</textarea></div>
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
                <div class="field"><label>Timer (sec, 0=none)</label><input type="number" class="q-sec" value="${q.per_question_seconds || 0}" min="0" /></div>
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
        </div>
      `;
      const sync5 = () => {
        body.querySelectorAll("[data-qidx]").forEach((card) => {
          const q = state.builderQuestions[Number(card.dataset.qidx)];
          q.prompt = card.querySelector(".q-prompt").value;
          q.marks = Number(card.querySelector(".q-marks").value) || 1;
          q.per_question_seconds = Number(card.querySelector(".q-sec").value) || 0;
          q.difficulty = card.querySelector(".q-diff").value;
          q.explanation = card.querySelector(".q-exp").value;
          const optsEl = card.querySelector(".q-options");
          if (optsEl) q.options = optsEl.value.split(",").map((s) => s.trim()).filter(Boolean);
          q.correct_answer = card.querySelector(".q-correct").value;
        });
      };
      body.querySelectorAll("input,textarea,select").forEach((inp) => inp.oninput = sync5);
      body.querySelectorAll(".add-q-btn").forEach((b) => {
        b.onclick = () => {
          sync5();
          const t = b.dataset.type;
          state.builderQuestions.push({
            question_type: t,
            difficulty: "medium",
            per_question_seconds: w.aiPerQSec,
            prompt: `New ${t} question`,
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
          sync5();
          if (state.builderQuestions.length <= 1) return toast("At least 1 question is required", "warn");
          state.builderQuestions.splice(Number(b.dataset.idx), 1);
          renderCreateWizard(el);
        };
      });
    } else if (state.wizardStep === 6) {
      body.innerHTML = `
        <div class="form-grid">
          <div class="field"><label>Window Start</label><input id="w-ws" type="datetime-local" value="${esc(w.window_start)}" /></div>
          <div class="field"><label>Window End</label><input id="w-we" type="datetime-local" value="${esc(w.window_end)}" /></div>
          <div class="field"><label>Max Attempts</label><input id="w-att" type="number" min="1" max="10" value="${w.max_attempts}" /></div>
          <div class="field"><label>Warning Threshold</label><input id="w-wt" type="number" min="1" max="20" value="${w.warning_threshold}" /></div>
          <div class="field"><label>Violation Consequence</label>
            <select id="w-vc">
              <option value="auto_submit" ${w.violation_consequence === "auto_submit" ? "selected" : ""}>Auto-Submit &amp; Flag</option>
              <option value="flag_only" ${w.violation_consequence === "flag_only" ? "selected" : ""}>Flag for Review</option>
            </select>
          </div>
          <div class="field"><label>Result Visibility</label>
            <select id="w-rel">
              <option value="manual" ${w.result_release_mode === "manual" ? "selected" : ""}>Hidden Until Teacher Releases</option>
              <option value="immediate" ${w.result_release_mode === "immediate" ? "selected" : ""}>Immediate Auto-Release</option>
            </select>
          </div>
        </div>
        <div class="grid-3" style="margin-top:0.85rem;">
          <label class="checkbox-row"><input type="checkbox" id="w-back" ${w.allow_backward_nav ? "checked" : ""} /> Allow Backward Navigation</label>
          <label class="checkbox-row"><input type="checkbox" id="w-sq" ${w.shuffle_questions ? "checked" : ""} /> Random Question Order</label>
          <label class="checkbox-row"><input type="checkbox" id="w-so" ${w.shuffle_options ? "checked" : ""} /> Random Option Order</label>
          <label class="checkbox-row"><input type="checkbox" id="w-fs" ${w.require_fullscreen ? "checked" : ""} /> Require Fullscreen</label>
          <label class="checkbox-row"><input type="checkbox" id="w-seb" ${w.require_seb_or_kiosk ? "checked" : ""} /> Require SEB / Kiosk</label>
        </div>
      `;
      const sync6 = () => {
        w.window_start = body.querySelector("#w-ws").value;
        w.window_end = body.querySelector("#w-we").value;
        w.max_attempts = Number(body.querySelector("#w-att").value) || 1;
        w.warning_threshold = Number(body.querySelector("#w-wt").value) || 3;
        w.violation_consequence = body.querySelector("#w-vc").value;
        w.result_release_mode = body.querySelector("#w-rel").value;
        w.allow_backward_nav = body.querySelector("#w-back").checked;
        w.shuffle_questions = body.querySelector("#w-sq").checked;
        w.shuffle_options = body.querySelector("#w-so").checked;
        w.require_fullscreen = body.querySelector("#w-fs").checked;
        w.require_seb_or_kiosk = body.querySelector("#w-seb").checked;
      };
      body.querySelectorAll("input,select").forEach((inp) => inp.onchange = sync6);
    } else {
      const asg = state.assignments[w.assignmentIdx];
      body.innerHTML = `
        <div style="background:var(--bg-subtle);border:1px solid var(--border);border-radius:10px;padding:1rem;">
          <h3 style="margin-top:0;">Complete Question Paper Preview</h3>
          <div><strong>Title:</strong> ${esc(w.title || "(Untitled Assessment)")} · <strong>Subject:</strong> ${esc(asg?.subject_code || "")} · <strong>Section:</strong> ${esc(asg?.class_name || "")} (${esc(asg?.section_name || "")})</div>
          <div style="margin-top:0.35rem;"><strong>Duration:</strong> ${w.duration_minutes} min · <strong>Questions:</strong> ${state.builderQuestions.length} · <strong>Total Marks:</strong> ${totalMarks}</div>
          <div style="margin-top:0.85rem;display:flex;flex-direction:column;gap:0.5rem;">
            ${state.builderQuestions
              .map(
                (q, i) => `
              <div style="padding:0.65rem;background:#fff;border:1px solid var(--border);border-radius:8px;">
                <strong>Q${i + 1} (${esc(q.question_type)} · ${esc(q.difficulty)} · ${q.marks}m):</strong> ${esc(q.prompt)}
                <div style="font-size:0.78rem;color:var(--emerald);margin-top:0.2rem;">Key: ${esc(q.correct_answer)}</div>
              </div>`
              )
              .join("")}
          </div>
        </div>
      `;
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
        if (state.wizardStep === 2 && !w.title.trim()) {
          return toast("Please enter an Assessment Title before proceeding", "warn");
        }
        state.wizardStep += 1;
        renderCreateWizard(el);
      };
    }

    const submitWizard = async (publishNow) => {
      if (!w.title.trim()) return toast("Assessment Title is required", "warn");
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
          await loadAll();
          activeTab = "assessments";
          render();
          showQrModal(pub.assessment.id, pub.assessment.access_code, pub.assessment_pin, pub.assessment.title);
        } else {
          toast("Saved as Draft", "success");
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

  function renderMonitor(el) {
    const m = state.monitorData;
    const lc = m?.live_counts || {};
    const rs = m?.report_summary || {};
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Live Assessment Monitoring, Network Status &amp; Reports</h2>
            <p class="card-sub">Real-time attendance, active sessions, network disconnections, fair violation review, grading &amp; Excel/PDF exports</p>
          </div>
          <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;">
            <select id="monitor-assess-select" style="padding:0.45rem;border-radius:6px;border:1px solid var(--border-strong);">
              ${state.assessments.map((a) => `<option value="${a.id}" ${a.id === state.selectedAssessmentId ? "selected" : ""}>${esc(a.title)}</option>`).join("")}
            </select>
            ${
              m
                ? `<button type="button" class="btn btn-outline btn-sm" id="mon-refresh-btn">Refresh</button>
                   <button type="button" class="btn btn-outline btn-sm" id="mon-xlsx">Excel (.xlsx)</button>
                   <button type="button" class="btn btn-primary btn-sm" id="mon-pdf">PDF Report</button>
                   ${!m.assessment.results_released ? `<button type="button" class="btn btn-emerald btn-sm" id="mon-release-btn">Release Results</button>` : `<span class="badge badge-green">Released</span>`}`
                : ""
            }
          </div>
        </div>

        ${
          m
            ? `<div class="grid-4" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin-bottom:1rem;">
                <div class="kpi-card"><div class="kpi-label">Assigned</div><div class="kpi-value">${lc.total_assigned}</div></div>
                <div class="kpi-card"><div class="kpi-label">Present / Absent</div><div class="kpi-value">${lc.present_students} / ${lc.absent_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Joined</div><div class="kpi-value">${lc.joined_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Attending</div><div class="kpi-value">${lc.currently_attending}</div></div>
                <div class="kpi-card"><div class="kpi-label">Submitted</div><div class="kpi-value">${lc.submitted_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Not Joined</div><div class="kpi-value">${lc.not_joined_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Disconnected</div><div class="kpi-value">${lc.disconnected_students}</div></div>
                <div class="kpi-card"><div class="kpi-label">Avg / High / Low</div><div class="kpi-value" style="font-size:1.15rem;">${rs.avg_percentage}%</div><div class="kpi-hint">${rs.highest_percentage}% / ${rs.lowest_percentage}%</div></div>
              </div>

              <div class="table-wrap">
                <table>
                  <thead><tr><th>Roll / Student</th><th>Attendance</th><th>Session Status</th><th>Network</th><th>Progress</th><th>Score</th><th>Violations</th><th>Action</th></tr></thead>
                  <tbody>
                    ${m.student_progress
                      .map(
                        (sp) => `<tr>
                        <td><strong>${esc(sp.roll_number)}</strong><div style="font-size:0.75rem;color:var(--text-muted);">${esc(sp.student_name)}</div></td>
                        <td><span class="badge ${sp.attendance_status === "present" ? "badge-green" : sp.attendance_status === "absent" ? "badge-red" : "badge-amber"}">${esc(sp.attendance_status)}</span></td>
                        <td><span class="badge badge-blue">${esc(sp.attempt_status)}</span></td>
                        <td><span class="badge ${sp.connection_status === "disconnected" ? "badge-amber" : "badge-green"}">${esc(sp.connection_status)}</span></td>
                        <td>${sp.attempt_id ? `Q${sp.current_question}/${sp.total_questions}` : "—"}</td>
                        <td>${sp.percentage != null ? `${sp.percentage}%` : "—"}</td>
                        <td>${sp.violation_count > 0 ? `<span class="badge badge-amber">${sp.violation_count}</span>` : "0"}</td>
                        <td>${sp.attempt_id ? `<button type="button" class="btn btn-outline btn-sm grade-att-btn" data-att="${sp.attempt_id}">Grade / Review</button>` : "—"}</td>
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
          ? `<div class="grid-2">
              <div class="card">
                <div class="card-header"><h3 class="card-title">Browser Violation Events (${m.violations.length})</h3><p class="card-sub">Fair review: confirm or excuse technical/accidental events</p></div>
                <div class="table-wrap">
                  <table>
                    <thead><tr><th>Student</th><th>Event</th><th>Status</th><th>Review</th></tr></thead>
                    <tbody>
                      ${m.violations
                        .map(
                          (v) => `<tr>
                          <td>${esc(v.roll_number)}<div style="font-size:0.73rem;color:var(--text-muted);">${esc(v.created_at)}</div></td>
                          <td class="mono">${esc(v.event_type)}</td>
                          <td><span class="badge ${v.review_status === "excused" ? "badge-green" : v.review_status === "confirmed" ? "badge-red" : "badge-amber"}">${esc(v.review_status || "unreviewed")}</span></td>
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
                <div class="card-header"><h3 class="card-title">Network Disconnection Log (${m.network_events.length})</h3><p class="card-sub">Recorded separately from cheating so genuine drops are handled fairly</p></div>
                <div class="table-wrap">
                  <table>
                    <thead><tr><th>Time</th><th>Student</th><th>Event</th><th>Offline Duration</th></tr></thead>
                    <tbody>
                      ${m.network_events
                        .map(
                          (ne) => `<tr>
                          <td style="font-size:0.75rem;">${esc(ne.created_at)}</td>
                          <td>${esc(ne.roll_number)} · ${esc(ne.student_name)}</td>
                          <td><span class="badge ${ne.event_type === "disconnected" ? "badge-amber" : "badge-green"}">${esc(ne.event_type)}</span></td>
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
              <div class="grid-2" style="margin-top:0.5rem;">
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
        <div class="card-header"><h2 class="card-title">WhatsApp Group Dispatch Log</h2></div>
        <div class="grid-2">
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
}
