import { api, downloadFile, esc, openModal, toast } from "../api.js";

const ADMIN_SECTIONS = [
  { id: "overview", icon: "📊", label: "Dashboard & Analytics" },
  { id: "hierarchy", icon: "🏫", label: "Academic Management" },
  { id: "roster", icon: "👥", label: "Users & Excel Import" },
  { id: "whatsapp", icon: "💬", label: "WhatsApp & Logs" },
  { id: "policies", icon: "🛡️", label: "Assessment Policies" },
  { id: "audit", icon: "📋", label: "Activity & Reports" },
];

export async function renderAdminView(container, user, options = {}) {
  const { setPortalMenu, initialSection } = options;
  let activeTab = initialSection && ADMIN_SECTIONS.some((s) => s.id === initialSection) ? initialSection : "overview";
  const state = {
    analytics: null,
    hierarchy: null,
    groups: [],
    dispatches: [],
    policies: null,
    users: { teachers: [], students: [] },
    userSearch: "",
    userDeptFilter: "",
    userSecFilter: "",
    rosterLogs: [],
    lastImportReport: null,
    violations: [],
    activityLogs: [],
    retentionLogs: [],
  };

  async function loadAll() {
    const uParams = new URLSearchParams();
    if (state.userSearch) uParams.set("q", state.userSearch);
    if (state.userDeptFilter) uParams.set("department_id", state.userDeptFilter);
    if (state.userSecFilter) uParams.set("section_id", state.userSecFilter);

    const [analytics, hierarchy, waGroups, dispatches, policies, users, rosterLogs, violations, activityLogs, retentionLogs] =
      await Promise.all([
        api("/api/admin/analytics"),
        api("/api/admin/hierarchy"),
        api("/api/admin/whatsapp-groups"),
        api("/api/whatsapp/dispatches"),
        api("/api/admin/policies"),
        api(`/api/admin/users?${uParams.toString()}`),
        api("/api/admin/roster/logs"),
        api("/api/admin/violations"),
        api("/api/admin/activity-logs"),
        api("/api/admin/retention/logs"),
      ]);
    state.analytics = analytics;
    state.hierarchy = hierarchy;
    state.groups = waGroups.groups || [];
    state.dispatches = dispatches.dispatches || [];
    state.policies = policies;
    state.users = users;
    state.rosterLogs = rosterLogs.logs || [];
    state.violations = violations.violations || [];
    state.activityLogs = activityLogs.logs || [];
    state.retentionLogs = retentionLogs.logs || [];
  }

  function confirmAction(title, message, onConfirm) {
    openModal({
      title,
      bodyHtml: `<p style="margin:0;">${esc(message)}</p>`,
      footerHtml: `
        <button type="button" class="btn btn-outline" id="conf-cancel">Cancel</button>
        <button type="button" class="btn btn-danger" id="conf-ok">Confirm</button>
      `,
      onMount: ({ close }) => {
        document.getElementById("conf-cancel").onclick = close;
        document.getElementById("conf-ok").onclick = async () => {
          close();
          await onConfirm();
        };
      },
    });
  }

  function syncMenu() {
    if (!setPortalMenu) return;
    setPortalMenu(
      ADMIN_SECTIONS.map((s) => ({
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
    const curSec = ADMIN_SECTIONS.find((s) => s.id === activeTab) || ADMIN_SECTIONS[0];
    container.innerHTML = `
      <div class="ct-shell">
        <div class="ct-subnav">
          <div class="ct-subnav-left">
            <span class="ct-breadcrumb">Admin Console</span>
            <span class="ct-sep">/</span>
            <strong class="ct-current">${esc(curSec.icon)} ${esc(curSec.label)}</strong>
          </div>
          <div class="ct-tabs" role="tablist" aria-label="Administrator Sections">
            ${ADMIN_SECTIONS.map(
              (t) => `<button type="button" class="ct-tab ${activeTab === t.id ? "active" : ""}" data-tab="${t.id}">${esc(t.label)}</button>`
            ).join("")}
          </div>
        </div>
        <section id="admin-tab-body"></section>
      </div>
    `;

    container.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.onclick = () => {
        activeTab = btn.dataset.tab;
        render();
      };
    });

    const body = document.getElementById("admin-tab-body");
    if (activeTab === "overview") renderOverview(body);
    else if (activeTab === "hierarchy") renderHierarchy(body);
    else if (activeTab === "roster") renderRoster(body);
    else if (activeTab === "whatsapp") renderWhatsApp(body);
    else if (activeTab === "policies") renderPolicies(body);
    else renderAudit(body);
  }

  function renderOverview(el) {
    const t = state.analytics.totals;
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">College Assessment Control Center</h2>
            <p class="card-sub">Institution-wide metrics, assessments, and recent administrative activity</p>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm" id="exp-inst-csv">Export CSV</button>
            <button type="button" class="btn btn-outline btn-sm" id="exp-inst-xlsx">Export Excel (.xlsx)</button>
            <button type="button" class="btn btn-primary btn-sm" id="exp-inst-pdf">Export PDF Report</button>
          </div>
        </div>
        <div class="grid-4" style="grid-template-columns:repeat(auto-fit,minmax(175px,1fr));">
          <div class="kpi-card"><div class="kpi-label">Total Students</div><div class="kpi-value">${t.students}</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Teachers</div><div class="kpi-value">${t.teachers}</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Departments</div><div class="kpi-value">${t.departments}</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Classes</div><div class="kpi-value">${t.classes || 0}</div><div class="kpi-hint">${t.sections} sections · ${t.subjects} subjects</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Assessments</div><div class="kpi-value">${t.assessments}</div><div class="kpi-hint">${t.published_assessments} published</div></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header"><h3 class="card-title">Department Performance</h3></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Dept</th><th>Assessments</th><th>Attempts</th><th>Avg Score</th><th>Flagged</th></tr></thead>
              <tbody>
                ${state.analytics.department_performance
                  .map(
                    (d) => `<tr>
                    <td><strong>${esc(d.department_code)}</strong><div style="font-size:0.75rem;color:var(--text-muted);">${esc(d.department_name)}</div></td>
                    <td>${d.assessment_count}</td>
                    <td>${d.attempt_count}</td>
                    <td>${d.avg_percentage != null ? `${d.avg_percentage}%` : "—"}</td>
                    <td>${d.flagged_count > 0 ? `<span class="badge badge-red">${d.flagged_count}</span>` : `<span class="badge badge-green">0</span>`}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Recent Activities</h3></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
              <tbody>
                ${state.activityLogs
                  .slice(0, 10)
                  .map(
                    (l) => `<tr>
                    <td style="font-size:0.74rem;white-space:nowrap;">${esc(l.created_at)}</td>
                    <td>${esc(l.actor_name || l.actor_role)}</td>
                    <td class="mono" style="font-size:0.74rem;">${esc(l.action)}</td>
                    <td style="font-size:0.78rem;">${esc(l.details)}</td>
                  </tr>`
                  )
                  .join("") || `<tr><td colspan="4">No activities recorded yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;

    el.querySelector("#exp-inst-csv").onclick = () => downloadFile("/api/admin/exports/institutional?fmt=csv", "institutional.csv").catch((e) => toast(e.message, "danger"));
    el.querySelector("#exp-inst-xlsx").onclick = () => downloadFile("/api/admin/exports/institutional?fmt=xlsx", "institutional.xlsx").catch((e) => toast(e.message, "danger"));
    el.querySelector("#exp-inst-pdf").onclick = () => downloadFile("/api/admin/exports/institutional?fmt=pdf", "institutional.pdf").catch((e) => toast(e.message, "danger"));
  }

  function renderHierarchy(el) {
    const h = state.hierarchy;
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Academic Management</h2>
            <p class="card-sub">Create, edit, and delete Departments, Academic Years/Terms, Programmes, Classes, Sections, Subjects &amp; Teacher Assignments</p>
          </div>
        </div>
        <div class="grid-3">
          <form id="form-dept" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Department</h4>
            <div class="field"><label>Code</label><input name="code" required placeholder="MECH" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Name</label><input name="name" required placeholder="Mechanical Engineering" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Head Name</label><input name="head_name" placeholder="Dr. S. Iyer" /></div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Department</button>
          </form>

          <form id="form-prog" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Programme</h4>
            <div class="field"><label>Department</label>
              <select name="department_id" required>${h.departments.map((d) => `<option value="${d.id}">${esc(d.code)} - ${esc(d.name)}</option>`).join("")}</select>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Code</label><input name="code" required placeholder="MTECH-AI" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Name</label><input name="name" required placeholder="M.Tech AI" /></div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Programme</button>
          </form>

          <form id="form-term" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Academic Year / Term</h4>
            <div class="field"><label>Code</label><input name="code" required placeholder="2027-EVEN" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Name</label><input name="name" required placeholder="Even Semester 2026-27" /></div>
            <div class="grid-2" style="margin-top:0.5rem;">
              <div class="field"><label>Start</label><input name="start_date" type="date" required value="2027-01-10" /></div>
              <div class="field"><label>End</label><input name="end_date" type="date" required value="2027-05-20" /></div>
            </div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Term</button>
          </form>
        </div>

        <div class="grid-3" style="margin-top:1rem;">
          <form id="form-class" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Class / Year</h4>
            <div class="field"><label>Programme</label>
              <select name="programme_id" required>${h.programmes.map((p) => `<option value="${p.id}">${esc(p.code)}</option>`).join("")}</select>
            </div>
            <div class="grid-2" style="margin-top:0.5rem;">
              <div class="field"><label>Year</label><input name="year_number" type="number" min="1" max="6" value="3" required /></div>
              <div class="field"><label>Term</label><select name="term_id">${h.terms.map((t) => `<option value="${t.id}">${esc(t.code)}</option>`).join("")}</select></div>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Class Name</label><input name="name" required placeholder="B.Tech CSE Year 3" /></div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Class</button>
          </form>

          <form id="form-section" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Section</h4>
            <div class="field"><label>Class</label>
              <select name="class_id" required>${h.classes.map((c) => `<option value="${c.id}">${esc(c.programme_code)} · ${esc(c.name)}</option>`).join("")}</select>
            </div>
            <div class="grid-2" style="margin-top:0.5rem;">
              <div class="field"><label>Section</label><input name="name" required placeholder="C" /></div>
              <div class="field"><label>Capacity</label><input name="capacity" type="number" value="60" min="1" /></div>
            </div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Section</button>
          </form>

          <form id="form-subject" class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Add Subject</h4>
            <div class="field"><label>Class</label>
              <select name="class_id" required>${h.classes.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select>
            </div>
            <div class="grid-2" style="margin-top:0.5rem;">
              <div class="field"><label>Code</label><input name="code" required placeholder="CS205" /></div>
              <div class="field"><label>Credits</label><input name="credits" type="number" value="4" min="1" max="10" /></div>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Subject Name</label><input name="name" required placeholder="DBMS" /></div>
            <button class="btn btn-primary btn-sm" style="margin-top:0.7rem;" type="submit">Create Subject</button>
          </form>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header"><h3 class="card-title">Departments (${h.departments.length}) &amp; Subjects (${h.subjects.length})</h3></div>
          <div class="table-wrap" style="margin-bottom:0.9rem;">
            <table>
              <thead><tr><th>Code</th><th>Department</th><th>Head</th><th>Actions</th></tr></thead>
              <tbody>
                ${h.departments
                  .map(
                    (d) => `<tr>
                    <td class="mono"><strong>${esc(d.code)}</strong></td>
                    <td>${esc(d.name)}</td>
                    <td>${esc(d.head_name)}</td>
                    <td style="white-space:nowrap;">
                      <button type="button" class="btn btn-outline btn-sm edit-dept-btn" data-id="${d.id}" data-code="${esc(d.code)}" data-name="${esc(d.name)}" data-head="${esc(d.head_name)}">Edit</button>
                      <button type="button" class="btn btn-danger btn-sm del-dept-btn" data-id="${d.id}" data-code="${esc(d.code)}">Delete</button>
                    </td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Subject</th><th>Class</th><th>Credits</th><th>Action</th></tr></thead>
              <tbody>
                ${h.subjects
                  .map(
                    (s) => `<tr>
                    <td><strong>${esc(s.code)}</strong> · ${esc(s.name)}</td>
                    <td>${esc(s.class_name)}</td>
                    <td>${s.credits}</td>
                    <td><button type="button" class="btn btn-danger btn-sm del-subj-btn" data-id="${s.id}" data-code="${esc(s.code)}">Delete</button></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h3 class="card-title">Academic Years (${h.terms.length}), Classes (${h.classes.length}) &amp; Sections (${h.sections.length})</h3></div>
          <div class="table-wrap" style="margin-bottom:0.85rem;">
            <table>
              <thead><tr><th>Academic Year / Term</th><th>Dates</th><th>Action</th></tr></thead>
              <tbody>
                ${h.terms
                  .map(
                    (t) => `<tr>
                    <td><strong>${esc(t.code)}</strong> · ${esc(t.name)} ${t.is_current ? '<span class="badge badge-emerald">Current</span>' : ""}</td>
                    <td style="font-size:0.78rem;">${esc(t.start_date)} → ${esc(t.end_date)}</td>
                    <td><button type="button" class="btn btn-danger btn-sm del-term-btn" data-id="${t.id}" data-code="${esc(t.code)}">Delete</button></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
          <div class="table-wrap" style="margin-bottom:0.85rem;">
            <table>
              <thead><tr><th>Class / Year</th><th>Programme</th><th>Action</th></tr></thead>
              <tbody>
                ${h.classes
                  .map(
                    (c) => `<tr>
                    <td><strong>${esc(c.name)}</strong> (Year ${c.year_number})</td>
                    <td>${esc(c.programme_code)}</td>
                    <td><button type="button" class="btn btn-danger btn-sm del-class-btn" data-id="${c.id}" data-code="${esc(c.name)}">Delete</button></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Section</th><th>Class</th><th>Capacity</th><th>Action</th></tr></thead>
              <tbody>
                ${h.sections
                  .map(
                    (s) => `<tr>
                    <td><strong>Sec ${esc(s.name)}</strong></td>
                    <td>${esc(s.class_name)}</td>
                    <td>${s.capacity}</td>
                    <td><button type="button" class="btn btn-danger btn-sm del-sec-btn" data-id="${s.id}" data-code="${esc(s.class_name + ' - ' + s.name)}">Delete</button></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3 class="card-title">Assign Teachers to Subjects &amp; Classes</h3></div>
          <form id="form-assign" class="form-grid" style="margin-bottom:0.9rem;">
            <div class="field"><label>Teacher</label>
              <select name="teacher_user_id" required>${state.users.teachers.map((t) => `<option value="${t.id}">${esc(t.employee_id)} · ${esc(t.full_name)}</option>`).join("")}</select>
            </div>
            <div class="field"><label>Section</label>
              <select name="section_id" required>${h.sections.map((s) => `<option value="${s.id}">${esc(s.class_name)} - ${esc(s.name)}</option>`).join("")}</select>
            </div>
            <div class="field"><label>Subject</label>
              <select name="subject_id" required>${h.subjects.map((sub) => `<option value="${sub.id}">${esc(sub.code)} - ${esc(sub.name)}</option>`).join("")}</select>
            </div>
            <div class="field" style="justify-content:flex-end;"><button type="submit" class="btn btn-emerald btn-sm">Assign Teacher</button></div>
          </form>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Teacher</th><th>Subject</th><th>Class / Sec</th><th>Action</th></tr></thead>
              <tbody>
                ${h.assignments
                  .map(
                    (a) => `<tr>
                    <td>${esc(a.teacher_name)}</td>
                    <td><strong>${esc(a.subject_code)}</strong></td>
                    <td>${esc(a.class_name)} (${esc(a.section_name)})</td>
                    <td><button type="button" class="btn btn-outline btn-sm del-assign-btn" data-id="${a.id}">Remove</button></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
      </div>
    `;

    const bindForm = (id, url, buildBody) => {
      el.querySelector(id).onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          await api(url, { method: "POST", body: JSON.stringify(buildBody(fd)) });
          toast("Academic record created", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      };
    };

    bindForm("#form-dept", "/api/admin/departments", (fd) => ({ code: fd.get("code"), name: fd.get("name"), head_name: fd.get("head_name") }));
    bindForm("#form-prog", "/api/admin/programmes", (fd) => ({ department_id: Number(fd.get("department_id")), code: fd.get("code"), name: fd.get("name"), duration_years: 4 }));
    bindForm("#form-term", "/api/admin/terms", (fd) => ({ code: fd.get("code"), name: fd.get("name"), start_date: fd.get("start_date"), end_date: fd.get("end_date"), is_current: true }));
    bindForm("#form-class", "/api/admin/classes", (fd) => ({ programme_id: Number(fd.get("programme_id")), term_id: Number(fd.get("term_id")), year_number: Number(fd.get("year_number")), name: fd.get("name") }));
    bindForm("#form-section", "/api/admin/sections", (fd) => ({ class_id: Number(fd.get("class_id")), name: fd.get("name"), capacity: Number(fd.get("capacity")) }));
    bindForm("#form-subject", "/api/admin/subjects", (fd) => {
      const clsId = Number(fd.get("class_id"));
      const clsObj = h.classes.find((c) => c.id === clsId);
      const progObj = h.programmes.find((p) => p.id === (clsObj ? clsObj.programme_id : 0));
      return {
        department_id: progObj ? progObj.department_id : h.departments[0].id,
        programme_id: progObj ? progObj.id : h.programmes[0].id,
        class_id: clsId,
        code: fd.get("code"),
        name: fd.get("name"),
        credits: Number(fd.get("credits")),
      };
    });
    bindForm("#form-assign", "/api/admin/assignments", (fd) => ({
      teacher_user_id: Number(fd.get("teacher_user_id")),
      section_id: Number(fd.get("section_id")),
      subject_id: Number(fd.get("subject_id")),
    }));

    el.querySelectorAll(".edit-dept-btn").forEach((b) => {
      b.onclick = () => {
        openModal({
          title: `Edit Department — ${b.dataset.code}`,
          bodyHtml: `
            <form id="edit-dept-form" class="form-grid" style="grid-template-columns:1fr;">
              <div class="field"><label>Code</label><input name="code" value="${esc(b.dataset.code)}" required /></div>
              <div class="field"><label>Name</label><input name="name" value="${esc(b.dataset.name)}" required /></div>
              <div class="field"><label>Head Name</label><input name="head_name" value="${esc(b.dataset.head)}" /></div>
              <button type="submit" class="btn btn-primary btn-sm">Save Changes</button>
            </form>
          `,
          onMount: ({ close }) => {
            document.getElementById("edit-dept-form").onsubmit = async (e) => {
              e.preventDefault();
              const fd = new FormData(e.target);
              await api(`/api/admin/departments/${b.dataset.id}`, {
                method: "PUT",
                body: JSON.stringify({ code: fd.get("code"), name: fd.get("name"), head_name: fd.get("head_name") }),
              });
              close();
              toast("Department updated", "success");
              await loadAll();
              render();
            };
          },
        });
      };
    });

    el.querySelectorAll(".del-dept-btn").forEach((b) => {
      b.onclick = () => confirmAction("Delete Department?", `Delete ${b.dataset.code} and its child programmes/classes?`, async () => {
        try {
          await api(`/api/admin/departments/${b.dataset.id}`, { method: "DELETE" });
          toast("Department deleted", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
    el.querySelectorAll(".del-subj-btn").forEach((b) => {
      b.onclick = () => confirmAction("Delete Subject?", `Delete subject ${b.dataset.code}?`, async () => {
        try {
          await api(`/api/admin/subjects/${b.dataset.id}`, { method: "DELETE" });
          toast("Subject deleted", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
    el.querySelectorAll(".del-term-btn").forEach((b) => {
      b.onclick = () => confirmAction("Delete Academic Term?", `Delete term ${b.dataset.code}?`, async () => {
        try {
          await api(`/api/admin/terms/${b.dataset.id}`, { method: "DELETE" });
          toast("Academic term deleted", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
    el.querySelectorAll(".del-class-btn").forEach((b) => {
      b.onclick = () => confirmAction("Delete Class?", `Delete class ${b.dataset.code} and its sections?`, async () => {
        try {
          await api(`/api/admin/classes/${b.dataset.id}`, { method: "DELETE" });
          toast("Class deleted", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
    el.querySelectorAll(".del-sec-btn").forEach((b) => {
      b.onclick = () => confirmAction("Delete Section?", `Delete section ${b.dataset.code}?`, async () => {
        try {
          await api(`/api/admin/sections/${b.dataset.id}`, { method: "DELETE" });
          toast("Section deleted", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
    el.querySelectorAll(".del-assign-btn").forEach((b) => {
      b.onclick = () => confirmAction("Remove Assignment?", "Remove this teacher subject assignment?", async () => {
        try {
          await api(`/api/admin/assignments/${b.dataset.id}`, { method: "DELETE" });
          toast("Assignment removed", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      });
    });
  }

  function renderRoster(el) {
    const h = state.hierarchy;
    const rep = state.lastImportReport;
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Teacher &amp; Student Account Management + Excel Import</h2>
            <p class="card-sub">Add individually, import via Excel/CSV, edit, activate/deactivate, reset passwords, and filter records</p>
          </div>
          <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
            <button type="button" class="btn btn-primary btn-sm" id="add-stu-btn">+ Add Student</button>
            <button type="button" class="btn btn-emerald btn-sm" id="add-tea-btn">+ Add Teacher</button>
            <button type="button" class="btn btn-outline btn-sm" id="dl-stu-xlsx">Student Excel Template</button>
            <button type="button" class="btn btn-outline btn-sm" id="dl-tea-xlsx">Teacher Excel Template</button>
          </div>
        </div>

        <form id="roster-upload-form" class="form-grid" style="align-items:end;margin-bottom:1rem;padding:0.85rem;background:var(--bg-subtle);border-radius:10px;">
          <div class="field"><label>Import Type</label>
            <select name="roster_type" required><option value="student">Student Roster (.xlsx / .csv)</option><option value="teacher">Teacher Roster (.xlsx / .csv)</option></select>
          </div>
          <div class="field"><label>Select File</label><input type="file" name="file" accept=".csv,.xlsx" required /></div>
          <div class="field"><button type="submit" class="btn btn-primary">Import &amp; Provision</button></div>
        </form>

        ${
          rep
            ? `<div style="margin-bottom:1rem;padding:0.9rem;border:1px solid var(--border);border-radius:10px;background:var(--bg-subtle);">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
                  <div>
                    <strong>Import Summary (${esc(rep.filename)}):</strong>
                    <span class="badge badge-green">Provisioned: ${rep.inserted_rows}</span>
                    <span class="badge ${rep.error_rows ? "badge-red" : "badge-green"}">Errors: ${rep.error_rows}</span>
                  </div>
                  ${rep.provisioned.length ? `<button type="button" class="btn btn-emerald btn-sm" id="dl-creds-csv-btn">Download Usernames &amp; Passwords (.csv)</button>` : ""}
                </div>
                ${
                  rep.provisioned.length
                    ? `<div class="table-wrap" style="margin-top:0.7rem;">
                        <table>
                          <thead><tr><th>Row</th><th>Roll / Emp ID</th><th>Username</th><th>Email</th><th>Password</th></tr></thead>
                          <tbody>${rep.provisioned.map((p) => `<tr><td>${p.row}</td><td class="mono">${esc(p.identifier)}</td><td class="mono"><strong>${esc(p.username)}</strong></td><td>${esc(p.email)}</td><td class="mono"><strong>${esc(p.temp_password)}</strong></td></tr>`).join("")}</tbody>
                        </table>
                      </div>`
                    : ""
                }
                ${rep.errors.length ? `<div style="margin-top:0.5rem;color:var(--danger);font-size:0.8rem;">${rep.errors.map((e) => `Row ${e.row} (${esc(e.identifier)}): ${esc(e.errors.join("; "))}`).join("<br>")}</div>` : ""}
              </div>`
            : ""
        }

        <form id="user-filter-form" class="form-grid" style="align-items:end;">
          <div class="field"><label>Search Name, Email, Roll No, or Emp ID</label><input id="u-search-inp" value="${esc(state.userSearch)}" placeholder="Search..." /></div>
          <div class="field"><label>Filter Department</label>
            <select id="u-dept-sel">
              <option value="">All Departments</option>
              ${h.departments.map((d) => `<option value="${d.id}" ${String(d.id) === String(state.userDeptFilter) ? "selected" : ""}>${esc(d.code)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><label>Filter Section (Students)</label>
            <select id="u-sec-sel">
              <option value="">All Sections</option>
              ${h.sections.map((s) => `<option value="${s.id}" ${String(s.id) === String(state.userSecFilter) ? "selected" : ""}>${esc(s.class_name)} - ${esc(s.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><button type="submit" class="btn btn-outline">Apply Filter</button></div>
        </form>
      </div>

      <div class="card">
        <div class="card-header"><h3 class="card-title">Students (${state.users.students.length})</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Reg / Roll No &amp; Username</th><th>Name &amp; Email</th><th>Class / Section</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${state.users.students
                .map(
                  (s) => `<tr>
                  <td class="mono"><strong>${esc(s.roll_number)}</strong><div style="font-size:0.74rem;color:var(--primary);">user: ${esc(s.username)}</div></td>
                  <td>${esc(s.full_name)}<div style="font-size:0.75rem;color:var(--text-muted);">${esc(s.email)}</div></td>
                  <td>${esc(s.programme_code)} · ${esc(s.class_name)} (${esc(s.section_name)})</td>
                  <td><span class="badge ${s.is_active ? "badge-green" : "badge-red"}">${s.is_active ? "Active" : "Inactive"}</span></td>
                  <td style="white-space:nowrap;">
                    <button type="button" class="btn btn-outline btn-sm edit-stu-btn" data-id="${s.id}">Edit</button>
                    <button type="button" class="btn btn-outline btn-sm reset-pwd-btn" data-id="${s.id}" data-name="${esc(s.full_name)}">Reset Password</button>
                    <button type="button" class="btn btn-outline btn-sm toggle-user-btn" data-id="${s.id}">${s.is_active ? "Deactivate" : "Activate"}</button>
                  </td>
                </tr>`
                )
                .join("") || `<tr><td colspan="5">No matching students found.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3 class="card-title">Teachers (${state.users.teachers.length})</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Emp ID</th><th>Name &amp; Email</th><th>Dept &amp; Designation</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${state.users.teachers
                .map(
                  (t) => `<tr>
                  <td class="mono"><strong>${esc(t.employee_id)}</strong></td>
                  <td>${esc(t.full_name)}<div style="font-size:0.75rem;color:var(--text-muted);">${esc(t.email)}</div></td>
                  <td>${esc(t.department_code)} · ${esc(t.designation)}</td>
                  <td><span class="badge ${t.is_active ? "badge-green" : "badge-red"}">${t.is_active ? "Active" : "Inactive"}</span></td>
                  <td style="white-space:nowrap;">
                    <button type="button" class="btn btn-outline btn-sm edit-tea-btn" data-id="${t.id}">Edit</button>
                    <button type="button" class="btn btn-outline btn-sm reset-pwd-btn" data-id="${t.id}" data-name="${esc(t.full_name)}">Reset Password</button>
                    <button type="button" class="btn btn-outline btn-sm toggle-user-btn" data-id="${t.id}">${t.is_active ? "Deactivate" : "Activate"}</button>
                  </td>
                </tr>`
                )
                .join("") || `<tr><td colspan="5">No matching teachers found.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    el.querySelector("#dl-stu-xlsx").onclick = () => downloadFile("/api/admin/roster/template?roster_type=student&fmt=xlsx", "student_roster_template.xlsx");
    el.querySelector("#dl-tea-xlsx").onclick = () => downloadFile("/api/admin/roster/template?roster_type=teacher&fmt=xlsx", "teacher_roster_template.xlsx");

    const dlCredsBtn = el.querySelector("#dl-creds-csv-btn");
    if (dlCredsBtn && rep?.provisioned?.length) {
      dlCredsBtn.onclick = () => {
        const csvLines = ["Identifier,Username,Email,Password"];
        rep.provisioned.forEach((p) => {
          csvLines.push(`"${p.identifier}","${p.username}","${p.email}","${p.temp_password}"`);
        });
        const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "provisioned_credentials.csv";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      };
    }

    el.querySelector("#roster-upload-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const report = await api("/api/admin/roster/upload", { method: "POST", body: new FormData(e.target) });
        state.lastImportReport = report;
        toast(`Import complete: ${report.inserted_rows} added, ${report.error_rows} errors`, report.error_rows ? "warn" : "success");
        await loadAll();
        render();
      } catch (err) {
        toast(err.message, "danger");
      }
    };

    el.querySelector("#user-filter-form").onsubmit = async (e) => {
      e.preventDefault();
      state.userSearch = document.getElementById("u-search-inp").value.trim();
      state.userDeptFilter = document.getElementById("u-dept-sel").value;
      state.userSecFilter = document.getElementById("u-sec-sel").value;
      await loadAll();
      render();
    };

    el.querySelector("#add-stu-btn").onclick = () => openStudentFormModal(null);
    el.querySelector("#add-tea-btn").onclick = () => openTeacherFormModal(null);
    el.querySelectorAll(".edit-stu-btn").forEach((b) => {
      b.onclick = () => openStudentFormModal(state.users.students.find((s) => s.id === Number(b.dataset.id)));
    });
    el.querySelectorAll(".edit-tea-btn").forEach((b) => {
      b.onclick = () => openTeacherFormModal(state.users.teachers.find((t) => t.id === Number(b.dataset.id)));
    });
    el.querySelectorAll(".toggle-user-btn").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/admin/users/${b.dataset.id}/toggle-active`, { method: "POST" });
          toast("Account status updated", "success");
          await loadAll();
          render();
        } catch (err) {
          toast(err.message, "danger");
        }
      };
    });
    el.querySelectorAll(".reset-pwd-btn").forEach((b) => {
      b.onclick = () => {
        openModal({
          title: `Reset Password — ${b.dataset.name}`,
          bodyHtml: `
            <form id="reset-pwd-form" class="form-grid" style="grid-template-columns:1fr;">
              <div class="field"><label>New Password (min 6 chars)</label><input name="new_password" type="password" minlength="6" required /></div>
              <button type="submit" class="btn btn-primary btn-sm">Update Password</button>
            </form>
          `,
          onMount: ({ close }) => {
            document.getElementById("reset-pwd-form").onsubmit = async (e) => {
              e.preventDefault();
              const fd = new FormData(e.target);
              await api(`/api/admin/users/${b.dataset.id}/reset-password`, {
                method: "POST",
                body: JSON.stringify({ new_password: fd.get("new_password") }),
              });
              close();
              toast("Password reset successfully", "success");
            };
          },
        });
      };
    });
  }

  function openStudentFormModal(existing) {
    const h = state.hierarchy;
    openModal({
      title: existing ? `Edit Student — ${existing.roll_number}` : "Provision Student for Section (Username & Password)",
      bodyHtml: `
        <form id="stu-modal-form" class="form-grid">
          ${!existing ? `<div class="field"><label>Registration / Roll No *</label><input name="roll_number" required placeholder="CS2026-120" /></div>` : ""}
          ${!existing ? `<div class="field"><label>Login Username *</label><input name="username" required placeholder="e.g. aarav.secA or cs2026-120" /></div>` : ""}
          ${!existing ? `<div class="field"><label>Login Password *</label><input name="password" value="Pass@2026" minlength="6" required /></div>` : ""}
          <div class="field"><label>Full Name *</label><input name="full_name" required value="${esc(existing?.full_name || "")}" /></div>
          <div class="field"><label>Email *</label><input name="email" type="email" required value="${esc(existing?.email || "")}" /></div>
          <div class="field"><label>Phone</label><input name="phone" value="${esc(existing?.phone || "")}" /></div>
          <div class="field"><label>Department *</label><select name="department_id">${h.departments.map((d) => `<option value="${d.id}" ${existing?.department_id === d.id ? "selected" : ""}>${esc(d.code)}</option>`).join("")}</select></div>
          <div class="field"><label>Programme *</label><select name="programme_id">${h.programmes.map((p) => `<option value="${p.id}" ${existing?.programme_id === p.id ? "selected" : ""}>${esc(p.code)}</option>`).join("")}</select></div>
          <div class="field"><label>Class / Year *</label><select name="class_id">${h.classes.map((c) => `<option value="${c.id}" ${existing?.class_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
          <div class="field"><label>Particular Section *</label><select name="section_id">${h.sections.map((s) => `<option value="${s.id}" ${existing?.section_id === s.id ? "selected" : ""}>${esc(s.class_name)} - Section ${esc(s.name)}</option>`).join("")}</select></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary btn-sm">${existing ? "Save Student" : "Create Student & Provision Credentials"}</button></div>
        </form>
      `,
      onMount: ({ close }) => {
        document.getElementById("stu-modal-form").onsubmit = async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target);
          const payload = {
            roll_number: fd.get("roll_number"),
            username: fd.get("username"),
            full_name: fd.get("full_name"),
            email: fd.get("email"),
            phone: fd.get("phone"),
            department_id: Number(fd.get("department_id")),
            programme_id: Number(fd.get("programme_id")),
            class_id: Number(fd.get("class_id")),
            section_id: Number(fd.get("section_id")),
            password: fd.get("password"),
          };
          if (existing) {
            await api(`/api/admin/users/student/${existing.id}`, { method: "PUT", body: JSON.stringify(payload) });
            toast("Student updated", "success");
          } else {
            const res = await api("/api/admin/users/student", { method: "POST", body: JSON.stringify(payload) });
            toast(`Student provisioned! Username: ${res.username} | Password: ${payload.password}`, "success", 6500);
          }
          close();
          await loadAll();
          render();
        };
      },
    });
  }

  function openTeacherFormModal(existing) {
    const h = state.hierarchy;
    openModal({
      title: existing ? `Edit Teacher — ${existing.employee_id}` : "Add Teacher & Assign Class/Subject",
      bodyHtml: `
        <form id="tea-modal-form" class="form-grid">
          ${!existing ? `<div class="field"><label>Employee ID *</label><input name="employee_id" required placeholder="FAC-209" /></div>` : ""}
          ${!existing ? `<div class="field"><label>Login Username *</label><input name="username" required placeholder="e.g. prof.raj or fac-209" /></div>` : ""}
          ${!existing ? `<div class="field"><label>Initial Password *</label><input name="password" value="Teach@2026" minlength="6" required /></div>` : ""}
          <div class="field"><label>Full Name *</label><input name="full_name" required value="${esc(existing?.full_name || "")}" /></div>
          <div class="field"><label>Email *</label><input name="email" type="email" required value="${esc(existing?.email || "")}" /></div>
          <div class="field"><label>Phone</label><input name="phone" value="${esc(existing?.phone || "")}" /></div>
          <div class="field"><label>Department</label><select name="department_id">${h.departments.map((d) => `<option value="${d.id}" ${existing?.department_id === d.id ? "selected" : ""}>${esc(d.code)}</option>`).join("")}</select></div>
          <div class="field"><label>Designation</label><input name="designation" value="${esc(existing?.designation || "Assistant Professor")}" /></div>
          ${
            !existing
              ? `<div class="field"><label>Assign Class / Section (Optional)</label>
                   <select name="assigned_section_id">
                     <option value="">-- Assign Later --</option>
                     ${h.sections.map((s) => `<option value="${s.id}">${esc(s.class_name)} - Section ${esc(s.name)}</option>`).join("")}
                   </select>
                 </div>
                 <div class="field"><label>Assign Subject (Optional)</label>
                   <select name="assigned_subject_id">
                     <option value="">-- Assign Later --</option>
                     ${h.subjects.map((sub) => `<option value="${sub.id}">${esc(sub.code)} - ${esc(sub.name)}</option>`).join("")}
                   </select>
                 </div>`
              : ""
          }
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary btn-sm">${existing ? "Save Teacher" : "Create Teacher & Assign"}</button></div>
        </form>
      `,
      onMount: ({ close }) => {
        document.getElementById("tea-modal-form").onsubmit = async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target);
          const payload = {
            employee_id: fd.get("employee_id"),
            username: fd.get("username"),
            full_name: fd.get("full_name"),
            email: fd.get("email"),
            phone: fd.get("phone"),
            department_id: Number(fd.get("department_id")),
            designation: fd.get("designation"),
            password: fd.get("password"),
            assigned_section_id: fd.get("assigned_section_id") ? Number(fd.get("assigned_section_id")) : null,
            assigned_subject_id: fd.get("assigned_subject_id") ? Number(fd.get("assigned_subject_id")) : null,
          };
          if (existing) {
            await api(`/api/admin/users/teacher/${existing.id}`, { method: "PUT", body: JSON.stringify(payload) });
            toast("Teacher updated", "success");
          } else {
            const res = await api("/api/admin/users/teacher", { method: "POST", body: JSON.stringify(payload) });
            toast(`Teacher created! Username: ${res.username} | Password: ${payload.password}`, "success", 6500);
          }
          close();
          await loadAll();
          render();
        };
      },
    });
  }

  function renderWhatsApp(el) {
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div><h2 class="card-title">Class WhatsApp Group Mappings</h2><p class="card-sub">Map sections to WhatsApp groups for QR &amp; Result alerts</p></div>
        </div>
        <form id="form-wa-group" class="form-grid" style="margin-bottom:1rem;">
          <div class="field"><label>Section</label>
            <select name="section_id" required>${state.hierarchy.sections.map((s) => `<option value="${s.id}">${esc(s.class_name)} - Section ${esc(s.name)}</option>`).join("")}</select>
          </div>
          <div class="field"><label>Group Name</label><input name="group_name" required placeholder="CSE Year 2 - Section A Alerts" /></div>
          <div class="field"><label>Group ID</label><input name="group_id" required placeholder="120363042198001@g.us" /></div>
          <div class="field"><label>API Mode</label>
            <select name="api_mode"><option value="demo_local">Demo Local</option><option value="cloud_api">Cloud API</option><option value="webhook">Webhook</option></select>
          </div>
          <div class="field" style="justify-content:flex-end;"><button type="submit" class="btn btn-emerald">Save Mapping</button></div>
        </form>
        <div class="grid-2">
          ${state.dispatches
            .map(
              (d) => `
            <div style="border:1px solid var(--border);border-radius:10px;overflow:hidden;">
              <div class="wa-header"><span>${esc(d.recipient_group_name)} (${esc(d.event_type)})</span><span>${esc(d.delivery_status)}</span></div>
              <div style="padding:0.85rem;display:flex;gap:0.85rem;flex-wrap:wrap;">
                ${d.qr_image_url ? `<img src="${esc(d.qr_image_url)}" alt="Exam QR" style="width:92px;height:92px;border:1px solid var(--border);border-radius:6px;background:#fff;padding:4px;" />` : ""}
                <div class="wa-bubble" style="flex:1;min-width:190px;">${esc(d.message_text)}</div>
              </div>
            </div>`
            )
            .join("")}
        </div>
      </div>
    `;
    el.querySelector("#form-wa-group").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await api("/api/admin/whatsapp-groups", {
        method: "POST",
        body: JSON.stringify({
          section_id: Number(fd.get("section_id")),
          group_name: fd.get("group_name"),
          group_id: fd.get("group_id"),
          api_mode: fd.get("api_mode"),
          is_active: true,
        }),
      });
      toast("WhatsApp Group saved", "success");
      await loadAll();
      render();
    };
  }

  function renderPolicies(el) {
    const p = state.policies;
    el.innerHTML = `
      <form id="policy-form" class="card">
        <div class="card-header">
          <div><h2 class="card-title">Institutional Assessment &amp; Anti-Cheating Policies</h2><p class="card-sub">Default timers, warning thresholds, permissions, retention &amp; device rules</p></div>
          <button type="submit" class="btn btn-primary">Save Policies</button>
        </div>
        <div class="grid-3">
          <div class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Timers &amp; Attempts</h4>
            <div class="field"><label>Institution Name</label><input name="institution_name" value="${esc(p.institution_name)}" required /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Default Duration (min)</label><input name="default_duration_minutes" type="number" value="${p.default_duration_minutes}" min="1" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Per-Question Timer (sec)</label><input name="default_per_question_seconds" type="number" value="${p.default_per_question_seconds}" min="0" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Default Max Attempts</label><input name="default_max_attempts" type="number" value="${p.default_max_attempts}" min="1" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Score Policy</label>
              <select name="default_score_policy"><option value="highest" ${p.default_score_policy === "highest" ? "selected" : ""}>Highest</option><option value="latest" ${p.default_score_policy === "latest" ? "selected" : ""}>Latest</option><option value="average" ${p.default_score_policy === "average" ? "selected" : ""}>Average</option></select>
            </div>
            <label class="checkbox-row" style="margin-top:0.5rem;"><input type="checkbox" name="default_allow_backward_nav" ${p.default_allow_backward_nav ? "checked" : ""} /> Allow Backward Navigation</label>
          </div>

          <div class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Anti-Cheating &amp; Lockdown</h4>
            <div class="field"><label>Warning Threshold</label><input name="warning_threshold" type="number" value="${p.warning_threshold}" min="1" /></div>
            <div class="field" style="margin-top:0.5rem;"><label>Consequence on Exceeding</label>
              <select name="violation_consequence"><option value="auto_submit" ${p.violation_consequence === "auto_submit" ? "selected" : ""}>Auto-Submit &amp; Flag</option><option value="lock_and_flag" ${p.violation_consequence === "lock_and_flag" ? "selected" : ""}>Lock &amp; Flag</option><option value="flag_only" ${p.violation_consequence === "flag_only" ? "selected" : ""}>Flag for Teacher Review</option></select>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Allowed Browsers</label><input name="allowed_browser_families" value="${esc(p.allowed_browser_families)}" /></div>
            <label class="checkbox-row" style="margin-top:0.5rem;"><input type="checkbox" name="require_fullscreen" ${p.require_fullscreen ? "checked" : ""} /> Require Fullscreen</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="block_clipboard_shortcuts" ${p.block_clipboard_shortcuts ? "checked" : ""} /> Block Copy/Paste &amp; Shortcuts</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="require_seb_or_kiosk" ${p.require_seb_or_kiosk ? "checked" : ""} /> Require SEB / Kiosk</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="single_active_session" ${p.single_active_session ? "checked" : ""} /> Single Active Session Lock</label>
          </div>

          <div class="card" style="padding:0.9rem;">
            <h4 style="margin:0 0 0.6rem;">Results, Permissions &amp; Retention</h4>
            <div class="field"><label>Result Release Mode</label>
              <select name="default_result_release_mode"><option value="manual" ${p.default_result_release_mode === "manual" ? "selected" : ""}>Manual Teacher Release</option><option value="immediate" ${p.default_result_release_mode === "immediate" ? "selected" : ""}>Immediate</option><option value="scheduled" ${p.default_result_release_mode === "scheduled" ? "selected" : ""}>Scheduled</option></select>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Answer Key Visibility</label>
              <select name="default_show_answer_key"><option value="after_release" ${p.default_show_answer_key === "after_release" ? "selected" : ""}>After Release</option><option value="after_window_close" ${p.default_show_answer_key === "after_window_close" ? "selected" : ""}>After Window Close</option><option value="hidden" ${p.default_show_answer_key === "hidden" ? "selected" : ""}>Hidden</option></select>
            </div>
            <div class="grid-2" style="margin-top:0.5rem;">
              <div class="field"><label>Retention (d)</label><input name="retention_days" type="number" value="${p.retention_days}" min="30" /></div>
              <div class="field"><label>Archive (d)</label><input name="auto_archive_after_days" type="number" value="${p.auto_archive_after_days}" min="7" /></div>
            </div>
            <div class="field" style="margin-top:0.5rem;"><label>Heartbeat (sec)</label><input name="heartbeat_interval_seconds" type="number" value="${p.heartbeat_interval_seconds}" min="3" /></div>
            <label class="checkbox-row" style="margin-top:0.5rem;"><input type="checkbox" name="default_show_explanations" ${p.default_show_explanations ? "checked" : ""} /> Show Explanations</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="global_leaderboard_enabled" ${p.global_leaderboard_enabled ? "checked" : ""} /> Enable Leaderboards</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="allow_admin_exports" ${p.allow_admin_exports ? "checked" : ""} /> Allow Admin Exports</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="allow_teacher_exports" ${p.allow_teacher_exports ? "checked" : ""} /> Allow Teacher Exports</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="allow_student_scorecard_pdf" ${p.allow_student_scorecard_pdf ? "checked" : ""} /> Allow Student PDF Scorecards</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="allow_accessibility_overrides" ${p.allow_accessibility_overrides ? "checked" : ""} /> Accessibility Overrides</label>
            <label class="checkbox-row" style="margin-top:0.4rem;"><input type="checkbox" name="offline_sync_enabled" ${p.offline_sync_enabled ? "checked" : ""} /> Network Drop Resilience</label>
          </div>
        </div>
        <input type="hidden" name="whatsapp_cloud_phone_id" value="${esc(p.whatsapp_cloud_phone_id)}" />
        <input type="hidden" name="whatsapp_cloud_token_masked" value="${esc(p.whatsapp_cloud_token_masked)}" />
      </form>
    `;

    el.querySelector("#policy-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const bool = (k) => fd.get(k) === "on";
      await api("/api/admin/policies", {
        method: "PUT",
        body: JSON.stringify({
          institution_name: fd.get("institution_name"),
          default_duration_minutes: Number(fd.get("default_duration_minutes")),
          default_per_question_seconds: Number(fd.get("default_per_question_seconds")),
          default_allow_backward_nav: bool("default_allow_backward_nav"),
          default_max_attempts: Number(fd.get("default_max_attempts")),
          default_score_policy: fd.get("default_score_policy"),
          warning_threshold: Number(fd.get("warning_threshold")),
          violation_consequence: fd.get("violation_consequence"),
          default_result_release_mode: fd.get("default_result_release_mode"),
          default_show_answer_key: fd.get("default_show_answer_key"),
          default_show_explanations: bool("default_show_explanations"),
          global_leaderboard_enabled: bool("global_leaderboard_enabled"),
          allow_admin_exports: bool("allow_admin_exports"),
          allow_teacher_exports: bool("allow_teacher_exports"),
          allow_student_scorecard_pdf: bool("allow_student_scorecard_pdf"),
          retention_days: Number(fd.get("retention_days")),
          auto_archive_after_days: Number(fd.get("auto_archive_after_days")),
          allow_accessibility_overrides: bool("allow_accessibility_overrides"),
          offline_sync_enabled: bool("offline_sync_enabled"),
          heartbeat_interval_seconds: Number(fd.get("heartbeat_interval_seconds")),
          require_fullscreen: bool("require_fullscreen"),
          block_clipboard_shortcuts: bool("block_clipboard_shortcuts"),
          require_seb_or_kiosk: bool("require_seb_or_kiosk"),
          single_active_session: bool("single_active_session"),
          allowed_browser_families: fd.get("allowed_browser_families"),
          whatsapp_cloud_phone_id: fd.get("whatsapp_cloud_phone_id") || "",
          whatsapp_cloud_token_masked: fd.get("whatsapp_cloud_token_masked") || "",
          whatsapp_auto_publish: true,
          whatsapp_auto_results: true,
        }),
      });
      toast("Policies saved", "success");
      await loadAll();
      render();
    };
  }

  function renderAudit(el) {
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div><h2 class="card-title">System Activity Logs</h2><p class="card-sub">Audit trail for user provisioning, password resets, hierarchy edits, attendance &amp; exam releases</p></div>
          <button type="button" class="btn btn-primary btn-sm" id="run-retention-btn">Run Retention Sweep</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Timestamp</th><th>Actor</th><th>Role</th><th>Action</th><th>Details</th></tr></thead>
            <tbody>
              ${state.activityLogs
                .map(
                  (l) => `<tr><td>${esc(l.created_at)}</td><td>${esc(l.actor_name || "System")}</td><td>${esc(l.actor_role)}</td><td class="mono">${esc(l.action)}</td><td>${esc(l.details)}</td></tr>`
                )
                .join("") || `<tr><td colspan="5">No logs yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3 class="card-title">Browser Violation Events</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Student</th><th>Assessment</th><th>Event</th><th>Severity</th><th>Teacher Review</th></tr></thead>
            <tbody>
              ${state.violations
                .map(
                  (v) => `<tr>
                  <td>${esc(v.created_at)}</td>
                  <td>${esc(v.roll_number)} · ${esc(v.student_name)}</td>
                  <td>${esc(v.subject_code)} · ${esc(v.assessment_title)}</td>
                  <td class="mono">${esc(v.event_type)}</td>
                  <td><span class="badge ${v.severity.includes("critical") ? "badge-red" : "badge-amber"}">${esc(v.severity)}</span></td>
                  <td><span class="badge">${esc(v.review_status || "unreviewed")}</span></td>
                </tr>`
                )
                .join("") || `<tr><td colspan="6">No violation events logged.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
    el.querySelector("#run-retention-btn").onclick = async () => {
      const res = await api("/api/admin/retention/run", { method: "POST" });
      toast(`Retention sweep: ${res.newly_archived} archived, ${res.newly_purged_pii} purged`, "success");
      await loadAll();
      render();
    };
  }

  await loadAll();
  render();
}
