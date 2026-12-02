import { api, esc, setToken, toast } from "../api.js";
import { GOOGLE_LOGO_SVG, promptGoogleAccount } from "../firebase_auth.js";

export async function renderSignupView(root, { prefill = null, onBackToLogin, onAuthenticated }) {
  let hierarchy = { departments: [], programmes: [], classes: [], sections: [], firebase_config: null };
  try {
    hierarchy = await api("/api/auth/public-hierarchy");
  } catch (_) {}

  const prefilledRole = prefill?.selected_role === "teacher" ? "teacher" : prefill?.selected_role === "student" ? "student" : "";
  const hasGooglePrefill = Boolean(prefill?.google_uid || prefill?.id_token);

  const state = {
    step: prefilledRole || hasGooglePrefill ? 2 : 1,
    role: prefilledRole || "student",
    authProvider: hasGooglePrefill ? "google_firebase" : "local",
    fullName: prefill?.full_name || "",
    email: prefill?.email || "",
    googleUid: prefill?.google_uid || "",
    idToken: prefill?.id_token || "",
    firebaseApiKey: prefill?.firebase_api_key || "",
    departmentId: hierarchy.departments[0]?.id || "",
    programmeId: hierarchy.programmes[0]?.id || "",
    classId: hierarchy.classes[0]?.id || "",
    sectionId: hierarchy.sections[0]?.id || "",
  };

  function render() {
    if (state.step === 1) {
      root.innerHTML = `
        <div style="min-height:100vh;display:grid;place-items:center;padding:1.5rem;background:linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#0f172a 100%);">
          <div class="card" style="width:100%;max-width:520px;padding:2rem 1.85rem;box-shadow:var(--shadow-lg);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;margin-bottom:1.25rem;">
              <div>
                <h1 style="margin:0;font-size:1.45rem;">Create Account</h1>
                <p class="card-sub">Step 1 of 2 — Choose your role to continue</p>
              </div>
              <button type="button" class="btn btn-outline btn-sm" id="back-to-login-btn">← Back to Login</button>
            </div>

            <div class="grid-2" style="gap:0.85rem;">
              <button type="button" class="role-choice-card" data-pick-role="student" style="padding:1.35rem 1rem;">
                <span class="role-choice-title" style="font-size:1.05rem;">Student</span>
                <span class="role-choice-sub">Join classes, attend exams &amp; view results</span>
              </button>
              <button type="button" class="role-choice-card" data-pick-role="teacher" style="padding:1.35rem 1rem;">
                <span class="role-choice-title" style="font-size:1.05rem;">Teacher</span>
                <span class="role-choice-sub">Create assessments, mark attendance &amp; grade</span>
              </button>
            </div>
          </div>
        </div>
      `;

      document.getElementById("back-to-login-btn").onclick = onBackToLogin;
      root.querySelectorAll("[data-pick-role]").forEach((btn) => {
        btn.onclick = () => {
          state.role = btn.dataset.pickRole;
          state.step = 2;
          render();
        };
      });
      return;
    }

    const filteredProgs = hierarchy.programmes.filter((p) => String(p.department_id) === String(state.departmentId));
    if (filteredProgs.length && !filteredProgs.some((p) => String(p.id) === String(state.programmeId))) {
      state.programmeId = filteredProgs[0].id;
    }
    const filteredClasses = hierarchy.classes.filter((c) => String(c.programme_id) === String(state.programmeId));
    if (filteredClasses.length && !filteredClasses.some((c) => String(c.id) === String(state.classId))) {
      state.classId = filteredClasses[0].id;
    }
    const filteredSections = hierarchy.sections.filter((s) => String(s.class_id) === String(state.classId));
    if (filteredSections.length && !filteredSections.some((s) => String(s.id) === String(state.sectionId))) {
      state.sectionId = filteredSections[0].id;
    }

    const isGoogle = state.authProvider === "google_firebase";
    const roleLabel = state.role === "teacher" ? "Teacher" : "Student";

    root.innerHTML = `
      <div style="min-height:100vh;display:grid;place-items:center;padding:1.5rem;background:linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#0f172a 100%);">
        <div class="card" style="width:100%;max-width:620px;padding:1.85rem;box-shadow:var(--shadow-lg);">
          <div class="card-header" style="margin-bottom:0.9rem;">
            <div>
              <h1 style="margin:0;font-size:1.4rem;">${esc(roleLabel)} Sign Up</h1>
              <p class="card-sub">Step 2 of 2 — Enter your details or sign up with Google</p>
            </div>
            <div style="display:flex;gap:0.45rem;">
              <button type="button" class="btn btn-outline btn-sm" id="change-role-btn">← Change Role</button>
              <button type="button" class="btn btn-outline btn-sm" id="back-to-login-btn">Login</button>
            </div>
          </div>

          ${
            !isGoogle
              ? `<button type="button" class="btn btn-google" id="signup-google-btn" style="width:100%;margin-bottom:0.85rem;">
                  ${GOOGLE_LOGO_SVG} Sign Up with Google Account
                </button>
                <div class="auth-divider">or fill details with Email &amp; Password</div>`
              : `<div class="badge badge-green" style="display:flex;justify-content:space-between;padding:0.55rem 0.75rem;border-radius:8px;margin-bottom:0.85rem;">
                  <span>Google Verified: <strong>${esc(state.email)}</strong></span>
                  <button type="button" id="switch-local-signup" style="background:none;border:none;color:var(--primary);cursor:pointer;font-weight:700;">Use Password instead</button>
                </div>`
          }

          <form id="signup-form" style="display:flex;flex-direction:column;gap:0.85rem;margin-top:0.5rem;">
            <div class="form-grid">
              <div class="field">
                <label for="su-name">Full Name *</label>
                <input id="su-name" name="full_name" required value="${esc(state.fullName)}" placeholder="Enter full name" />
              </div>
              <div class="field">
                <label for="su-email">${isGoogle ? "Google Email *" : "Email Address *"}</label>
                <input id="su-email" name="email" type="email" required value="${esc(state.email)}" ${isGoogle ? "readonly" : ""} placeholder="name@gmail.com or name@aurelia.edu" />
              </div>
              ${
                !isGoogle
                  ? `<div class="field">
                      <label for="su-password">Password (min 6 chars) *</label>
                      <input id="su-password" name="password" type="password" minlength="6" required placeholder="Create password" />
                    </div>`
                  : ""
              }
              <div class="field">
                <label for="su-phone">Mobile Number</label>
                <input id="su-phone" name="phone" placeholder="+91-9876543210" />
              </div>
            </div>

            ${renderRoleSpecificFields(filteredProgs, filteredClasses, filteredSections)}

            <button type="submit" class="btn btn-primary" id="su-submit-btn">
              Complete ${esc(roleLabel)} Sign Up
            </button>
          </form>
        </div>
      </div>
    `;

    document.getElementById("back-to-login-btn").onclick = onBackToLogin;
    document.getElementById("change-role-btn").onclick = () => {
      state.step = 1;
      render();
    };

    const gBtn = document.getElementById("signup-google-btn");
    if (gBtn) {
      gBtn.onclick = async () => {
        try {
          const g = await promptGoogleAccount({ serverFirebaseConfig: hierarchy.firebase_config });
          state.authProvider = "google_firebase";
          state.email = g.email;
          state.fullName = g.full_name;
          state.googleUid = g.google_uid;
          state.idToken = g.id_token || "";
          state.firebaseApiKey = g.firebase_api_key || "";
          render();
        } catch (err) {
          if (err.message !== "cancelled") toast(err.message, "danger");
        }
      };
    }

    const switchLocal = document.getElementById("switch-local-signup");
    if (switchLocal) {
      switchLocal.onclick = () => {
        state.authProvider = "local";
        state.googleUid = "";
        state.idToken = "";
        render();
      };
    }

    const deptSel = document.getElementById("su-dept");
    const progSel = document.getElementById("su-prog");
    const clsSel = document.getElementById("su-class");
    if (deptSel) {
      deptSel.onchange = () => {
        state.departmentId = deptSel.value;
        render();
      };
    }
    if (progSel) {
      progSel.onchange = () => {
        state.programmeId = progSel.value;
        render();
      };
    }
    if (clsSel) {
      clsSel.onchange = () => {
        state.classId = clsSel.value;
        render();
      };
    }

    document.getElementById("signup-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const submitBtn = document.getElementById("su-submit-btn");
      submitBtn.disabled = true;
      try {
        const body = {
          role: state.role,
          auth_provider: state.authProvider,
          full_name: fd.get("full_name"),
          email: fd.get("email"),
          password: fd.get("password") || null,
          phone: fd.get("phone") || "",
          google_uid: state.googleUid || null,
          id_token: state.idToken || null,
          firebase_api_key: state.firebaseApiKey || null,
          roll_number: fd.get("roll_number") || null,
          department_id: fd.get("department_id") ? Number(fd.get("department_id")) : null,
          programme_id: fd.get("programme_id") ? Number(fd.get("programme_id")) : null,
          class_id: fd.get("class_id") ? Number(fd.get("class_id")) : null,
          section_id: fd.get("section_id") ? Number(fd.get("section_id")) : null,
          guardian_phone: fd.get("guardian_phone") || "",
          extra_time_pct: Number(fd.get("extra_time_pct") || 0),
          screen_reader_mode: fd.get("screen_reader_mode") === "on",
          employee_id: fd.get("employee_id") || null,
          designation: fd.get("designation") || "Assistant Professor",
        };
        const res = await api("/api/auth/signup", { method: "POST", body: JSON.stringify(body) });
        setToken(res.access_token);
        toast(`Welcome, ${res.user.full_name}! Account created.`, "success");
        onAuthenticated(res.user);
      } catch (err) {
        toast(err.message, "danger");
      } finally {
        submitBtn.disabled = false;
      }
    };
  }

  function renderRoleSpecificFields(progs, classes, sections) {
    if (state.role === "student") {
      return `
        <div class="form-grid" style="padding:0.85rem;border:1px solid var(--border);border-radius:10px;background:var(--bg-subtle);">
          <div class="field"><label>Registration / Roll Number *</label><input name="roll_number" required placeholder="e.g. CS2026-205" /></div>
          <div class="field"><label>Department *</label>
            <select id="su-dept" name="department_id" required>
              ${hierarchy.departments.map((d) => `<option value="${d.id}" ${String(d.id) === String(state.departmentId) ? "selected" : ""}>${esc(d.code)} — ${esc(d.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><label>Programme *</label>
            <select id="su-prog" name="programme_id" required>
              ${progs.map((p) => `<option value="${p.id}" ${String(p.id) === String(state.programmeId) ? "selected" : ""}>${esc(p.code)} — ${esc(p.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><label>Class / Year *</label>
            <select id="su-class" name="class_id" required>
              ${classes.map((c) => `<option value="${c.id}" ${String(c.id) === String(state.classId) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><label>Section *</label>
            <select name="section_id" required>
              ${sections.map((s) => `<option value="${s.id}" ${String(s.id) === String(state.sectionId) ? "selected" : ""}>Section ${esc(s.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field"><label>Guardian Phone</label><input name="guardian_phone" placeholder="+91-9876500000" /></div>
        </div>
      `;
    }
    return `
      <div class="form-grid" style="padding:0.85rem;border:1px solid var(--border);border-radius:10px;background:var(--bg-subtle);">
        <div class="field"><label>Employee ID *</label><input name="employee_id" required placeholder="e.g. FAC-305" /></div>
        <div class="field"><label>Department *</label>
          <select name="department_id" required>
            ${hierarchy.departments.map((d) => `<option value="${d.id}">${esc(d.code)} — ${esc(d.name)}</option>`).join("")}
          </select>
        </div>
        <div class="field"><label>Designation</label><input name="designation" value="Assistant Professor" /></div>
      </div>
    `;
  }

  render();
}
