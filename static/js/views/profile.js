import { api, downloadFile, esc, toast } from "../api.js";

function applyDisplayPreferences() {
  const hc = localStorage.getItem("cr_high_contrast") === "1";
  const fontScale = localStorage.getItem("cr_font_scale") || "100";
  document.body.classList.toggle("high-contrast", hc);
  document.documentElement.style.fontSize = `${fontScale}%`;
}

export async function renderProfileView(container, initialUser, { onBack, onUserUpdated, onLogout }) {
  applyDisplayPreferences();

  let data;
  try {
    data = await api("/api/auth/profile");
  } catch (err) {
    toast(err.message || "Could not load profile", "danger");
    onBack?.();
    return;
  }

  let user = data.user || initialUser;
  let stats = data.stats || {};
  const role = user.role;
  const initials = (user.full_name || user.username || "U")
    .split(/\s+/)
    .map((p) => p[0] || "")
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const tp = user.teacher_profile || {};
  const sp = user.student_profile || {};

  function render() {
    const hcEnabled = localStorage.getItem("cr_high_contrast") === "1";
    const fontScale = localStorage.getItem("cr_font_scale") || "100";
    const aiProvider = localStorage.getItem("cr_ai_provider") || "auto";
    const aiCustomKey = localStorage.getItem("cr_ai_custom_key") || "";
    const defaultDuration = localStorage.getItem("cr_default_duration") || "30";
    const defaultFullscreen = localStorage.getItem("cr_default_fullscreen") !== "0";

    container.innerHTML = `
      <div class="main-panel" style="max-width:1120px;margin:0 auto;width:100%;">
        <div class="card" style="background:linear-gradient(135deg,#0f172a 0%,#1e3a5f 100%);color:#fff;border:none;">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;">
            <div style="display:flex;align-items:center;gap:1rem;flex-wrap:wrap;">
              <div style="width:62px;height:62px;border-radius:18px;background:linear-gradient(135deg,#0ea5e9,#059669);display:flex;align-items:center;justify-content:center;font-family:'Merienda',cursive;font-weight:700;font-size:1.35rem;color:#fff;flex-shrink:0;">
                ${esc(initials)}
              </div>
              <div>
                <div style="display:flex;align-items:center;gap:0.55rem;flex-wrap:wrap;">
                  <h1 style="margin:0;font-size:1.3rem;">${esc(user.full_name)}</h1>
                  <span class="role-pill ${esc(role)}">${esc(role.replace("_", " "))}</span>
                </div>
                <div style="font-size:0.85rem;color:#cbd5e1;margin-top:0.2rem;">
                  @${esc(user.username || "-")} · ${esc(user.email)}
                </div>
              </div>
            </div>
            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
              <button type="button" class="btn btn-outline btn-sm" id="prof-back-btn" style="background:rgba(255,255,255,0.12);color:#fff;border-color:rgba(255,255,255,0.28);">← Back to Dashboard</button>
              <button type="button" class="btn btn-danger btn-sm" id="prof-logout-btn">Sign Out</button>
            </div>
          </div>
        </div>

        ${renderRoleKpis(role, stats, sp, tp)}

        <div class="split-2">
          <!-- Feature 1: Edit Personal Details -->
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">1. Personal &amp; Contact Details</h2>
                <p class="card-sub">Keep your display name and contact info up to date</p>
              </div>
            </div>
            <form id="prof-edit-form" style="display:flex;flex-direction:column;gap:0.75rem;">
              <div class="field">
                <label>Full Name</label>
                <input type="text" id="pe-name" value="${esc(user.full_name || "")}" required />
              </div>
              ${
                role === "teacher"
                  ? `
                <div class="field">
                  <label>Designation</label>
                  <input type="text" id="pe-designation" value="${esc(tp.designation || "")}" placeholder="Assistant Professor" />
                </div>`
                  : role === "student"
                    ? `
                <div class="field">
                  <label>Guardian / Parent Phone</label>
                  <input type="text" id="pe-guardian" value="${esc(sp.guardian_phone || "")}" placeholder="+91 ..." />
                </div>`
                    : ""
              }
              <button type="submit" class="btn btn-primary">Save Profile Details</button>
            </form>
          </div>

          <!-- Feature 2: Change Password -->
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">2. Password &amp; Account Security</h2>
                <p class="card-sub">Update your login password anytime</p>
              </div>
              <span class="badge ${user.google_uid ? "badge-emerald" : "badge-blue"}">
                ${user.google_uid ? "Google Linked" : "Local Account"}
              </span>
            </div>
            <form id="prof-pw-form" style="display:flex;flex-direction:column;gap:0.75rem;">
              <div class="field">
                <label>Current Password</label>
                <input type="password" id="pw-cur" required autocomplete="current-password" />
              </div>
              <div class="field">
                <label>New Password (min 6 chars)</label>
                <input type="password" id="pw-new" required minlength="6" autocomplete="new-password" />
              </div>
              <div class="field">
                <label>Confirm New Password</label>
                <input type="password" id="pw-conf" required minlength="6" autocomplete="new-password" />
              </div>
              <button type="submit" class="btn btn-outline">Update Password</button>
            </form>
          </div>
        </div>

        <div class="split-2">
          <!-- Feature 3: Appearance & Accessibility -->
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">3. Display &amp; Accessibility Preferences</h2>
                <p class="card-sub">Customize readability across phone, tablet, and desktop</p>
              </div>
            </div>
            <div style="display:flex;flex-direction:column;gap:0.85rem;">
              <label class="toggle-item">
                <input type="checkbox" id="pref-hc" ${hcEnabled ? "checked" : ""} />
                <div>
                  <strong>High-Contrast Mode</strong>
                  <div style="font-size:0.78rem;color:var(--text-muted);">Boosts text contrast and button borders.</div>
                </div>
              </label>
              <div class="field">
                <label>Interface Text Size</label>
                <select id="pref-font">
                  <option value="95" ${fontScale === "95" ? "selected" : ""}>Compact (95%)</option>
                  <option value="100" ${fontScale === "100" ? "selected" : ""}>Standard (100%)</option>
                  <option value="110" ${fontScale === "110" ? "selected" : ""}>Large (110%)</option>
                  <option value="120" ${fontScale === "120" ? "selected" : ""}>Extra Large (120%)</option>
                </select>
              </div>
              ${
                role === "student"
                  ? `
                <label class="toggle-item">
                  <input type="checkbox" id="pref-sr" ${sp.screen_reader_mode ? "checked" : ""} />
                  <div>
                    <strong>Screen Reader &amp; Accessible Exam Mode</strong>
                    <div style="font-size:0.78rem;color:var(--text-muted);">Synced to your student profile for assessments.</div>
                  </div>
                </label>`
                  : ""
              }
            </div>
          </div>

          <!-- Feature 4 & 5+: Role-Specific Power Tools -->
          <div class="card">
            ${renderRolePowerPanel(role, stats, { aiProvider, aiCustomKey, defaultDuration, defaultFullscreen })}
          </div>
        </div>

        <!-- Feature 6: Session & Device Diagnostics -->
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Account &amp; Device Overview</h2>
              <p class="card-sub">Verified identity, status, and quick device checks</p>
            </div>
            <span class="badge badge-emerald">Active Session</span>
          </div>
          <div class="form-grid">
            <div class="kpi-card">
              <div class="kpi-label">Role</div>
              <div style="font-weight:700;margin-top:0.2rem;">${esc(role.replace("_", " ").toUpperCase())}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Username</div>
              <div style="font-weight:700;margin-top:0.2rem;">${esc(user.username || "-")}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Account Status</div>
              <div style="font-weight:700;margin-top:0.2rem;color:var(--emerald);">${esc(user.status || "active")}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Network</div>
              <div style="font-weight:700;margin-top:0.2rem;">${navigator.onLine ? "Online" : "Offline"}</div>
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("prof-back-btn").onclick = () => onBack?.();
    document.getElementById("prof-logout-btn").onclick = () => onLogout?.();

    document.getElementById("prof-edit-form").onsubmit = async (e) => {
      e.preventDefault();
      const body = { full_name: document.getElementById("pe-name").value.trim() };
      const phoneEl = document.getElementById("pe-phone");
      if (phoneEl) body.phone = phoneEl.value.trim();
      const desEl = document.getElementById("pe-designation");
      if (desEl) body.designation = desEl.value.trim();
      const gEl = document.getElementById("pe-guardian");
      if (gEl) body.guardian_phone = gEl.value.trim();
      try {
        const res = await api("/api/auth/profile", { method: "PUT", body: JSON.stringify(body) });
        user = res.user;
        onUserUpdated?.(user);
        toast("Profile updated", "success");
        render();
      } catch (err) {
        toast(err.message, "danger");
      }
    };

    document.getElementById("prof-pw-form").onsubmit = async (e) => {
      e.preventDefault();
      const cur = document.getElementById("pw-cur").value;
      const nw = document.getElementById("pw-new").value;
      const cf = document.getElementById("pw-conf").value;
      if (nw !== cf) return toast("New passwords do not match", "warn");
      try {
        await api("/api/auth/change-password", {
          method: "POST",
          body: JSON.stringify({ current_password: cur, new_password: nw }),
        });
        toast("Password changed successfully", "success");
        document.getElementById("prof-pw-form").reset();
      } catch (err) {
        toast(err.message, "danger");
      }
    };

    document.getElementById("pref-hc").onchange = (e) => {
      localStorage.setItem("cr_high_contrast", e.target.checked ? "1" : "0");
      applyDisplayPreferences();
      toast(e.target.checked ? "High-contrast enabled" : "High-contrast disabled", "info");
    };
    document.getElementById("pref-font").onchange = (e) => {
      localStorage.setItem("cr_font_scale", e.target.value);
      applyDisplayPreferences();
      toast(`Text size set to ${e.target.value}%`, "info");
    };
    const srEl = document.getElementById("pref-sr");
    if (srEl) {
      srEl.onchange = async (e) => {
        try {
          const res = await api("/api/auth/profile", {
            method: "PUT",
            body: JSON.stringify({ screen_reader_mode: e.target.checked }),
          });
          user = res.user;
          onUserUpdated?.(user);
          toast("Accessibility mode saved", "success");
        } catch (err) {
          toast(err.message, "danger");
        }
      };
    }

    if (role === "admin_teacher") {
      const syncBtn = document.getElementById("prof-sync-mongo");
      if (syncBtn) {
        syncBtn.onclick = async () => {
          syncBtn.disabled = true;
          try {
            const res = await api("/api/admin/sync-mongodb", { method: "POST" });
            stats.mongo_health = res.health;
            toast(res.sync?.synced ? "MongoDB Atlas sync complete" : "MongoDB sync checked", "success");
            render();
          } catch (err) {
            toast(err.message, "danger");
          } finally {
            syncBtn.disabled = false;
          }
        };
      }
      const xlsxBtn = document.getElementById("prof-exp-xlsx");
      if (xlsxBtn) xlsxBtn.onclick = () => downloadFile("/api/admin/exports/institutional?fmt=xlsx", "institutional_report.xlsx");
      const pdfBtn = document.getElementById("prof-exp-pdf");
      if (pdfBtn) pdfBtn.onclick = () => downloadFile("/api/admin/exports/institutional?fmt=pdf", "institutional_report.pdf");
    } else if (role === "teacher") {
      const savePrefBtn = document.getElementById("prof-save-tprefs");
      if (savePrefBtn) {
        savePrefBtn.onclick = () => {
          localStorage.setItem("cr_ai_provider", document.getElementById("tp-ai-prov").value);
          localStorage.setItem("cr_ai_custom_key", document.getElementById("tp-ai-key").value.trim());
          localStorage.setItem("cr_default_duration", document.getElementById("tp-dur").value);
          localStorage.setItem("cr_default_fullscreen", document.getElementById("tp-fs").checked ? "1" : "0");
          toast("Teacher defaults saved on this device", "success");
        };
      }
    } else if (role === "student") {
      const clrBtn = document.getElementById("prof-clear-cache");
      if (clrBtn) {
        clrBtn.onclick = async () => {
          try {
            if ("indexedDB" in window) {
              indexedDB.deleteDatabase("AureliaOfflineExamDB");
            }
            toast("Offline exam cache cleared", "success");
          } catch {
            toast("Could not clear IndexedDB cache", "warn");
          }
        };
      }
    }
  }

  render();
}

function renderRoleKpis(role, stats, sp, tp) {
  if (role === "admin_teacher") {
    return `
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Departments</div><div class="kpi-value">${stats.departments ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Teachers</div><div class="kpi-value">${stats.teachers ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Students</div><div class="kpi-value">${stats.students ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Assessments</div><div class="kpi-value">${stats.assessments ?? 0}</div></div>
      </div>`;
  }
  if (role === "teacher") {
    return `
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Assigned Classes</div><div class="kpi-value">${stats.assigned_classes ?? 0}</div><div class="kpi-sub">${esc(tp.department_code || "Faculty")}</div></div>
        <div class="kpi-card"><div class="kpi-label">Assessments</div><div class="kpi-value">${stats.assessments_total ?? 0}</div><div class="kpi-sub">${stats.assessments_published ?? 0} published</div></div>
        <div class="kpi-card"><div class="kpi-label">Materials</div><div class="kpi-value">${stats.materials_total ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Released Results</div><div class="kpi-value">${stats.results_released ?? 0}</div></div>
      </div>`;
  }
  return `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">Roll Number</div><div class="kpi-value" style="font-size:1.15rem;">${esc(sp.roll_number || "-")}</div><div class="kpi-sub">${esc(sp.class_name || "")} ${sp.section_name ? `Sec ${esc(sp.section_name)}` : ""}</div></div>
      <div class="kpi-card"><div class="kpi-label">Completed Exams</div><div class="kpi-value">${stats.attempts_total ?? 0}</div></div>
      <div class="kpi-card"><div class="kpi-label">Average Score</div><div class="kpi-value">${stats.average_pct ?? 0}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Best Score</div><div class="kpi-value">${stats.best_pct ?? 0}%</div><div class="kpi-sub">Present: ${stats.attendance_present ?? 0}</div></div>
    </div>`;
}

function renderRolePowerPanel(role, stats, prefs) {
  if (role === "admin_teacher") {
    const mh = stats.mongo_health || {};
    const statusText = mh.status || "unknown";
    return `
      <div class="card-header">
        <div>
          <h2 class="card-title">4. Cloud Sync &amp; Quick Reports</h2>
          <p class="card-sub">Manage MongoDB Atlas persistence and institutional exports</p>
        </div>
        <span class="badge ${statusText === "connected" ? "badge-emerald" : "badge-amber"}">${esc(statusText)}</span>
      </div>
      <div style="display:flex;flex-direction:column;gap:0.75rem;">
        <button type="button" class="btn btn-primary" id="prof-sync-mongo">Sync All Tables to MongoDB Atlas</button>
        <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
          <button type="button" class="btn btn-outline btn-sm" id="prof-exp-xlsx">Download Excel Report (.xlsx)</button>
          <button type="button" class="btn btn-outline btn-sm" id="prof-exp-pdf">Download PDF Report (.pdf)</button>
        </div>
      </div>`;
  }
  if (role === "teacher") {
    return `
      <div class="card-header">
        <div>
          <h2 class="card-title">4. AI Generator &amp; Exam Defaults</h2>
          <p class="card-sub">Saved locally on this device for fast quiz creation</p>
        </div>
      </div>
      <div style="display:flex;flex-direction:column;gap:0.7rem;">
        <div class="field">
          <label>Preferred AI Provider</label>
          <select id="tp-ai-prov">
            <option value="auto" ${prefs.aiProvider === "auto" ? "selected" : ""}>Auto (Gemini → OpenAI → Local)</option>
            <option value="gemini" ${prefs.aiProvider === "gemini" ? "selected" : ""}>Google Gemini</option>
            <option value="openai" ${prefs.aiProvider === "openai" ? "selected" : ""}>OpenAI</option>
          </select>
        </div>
        <div class="field">
          <label>Optional Personal AI API Key (stored in browser only)</label>
          <input type="password" id="tp-ai-key" value="${esc(prefs.aiCustomKey)}" placeholder="Optional..." />
        </div>
        <div class="field">
          <label>Default Assessment Duration (minutes)</label>
          <input type="number" id="tp-dur" min="5" max="240" value="${esc(prefs.defaultDuration)}" />
        </div>
        <label class="toggle-item">
          <input type="checkbox" id="tp-fs" ${prefs.defaultFullscreen ? "checked" : ""} />
          <span>Require Fullscreen Proctoring by default</span>
        </label>
        <button type="button" class="btn btn-primary" id="prof-save-tprefs">Save Teacher Defaults</button>
      </div>`;
  }
  return `
    <div class="card-header">
      <div>
        <h2 class="card-title">4. Exam Device &amp; Offline Storage</h2>
        <p class="card-sub">Keep your device ready for low-connectivity classroom exams</p>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:0.75rem;">
      <p style="font-size:0.85rem;color:var(--text-muted);margin:0;">
        Your in-progress exam answers are automatically cached offline so temporary Wi-Fi drops never lose your work.
      </p>
      <button type="button" class="btn btn-outline" id="prof-clear-cache">Clear Local Offline Exam Cache</button>
    </div>`;
}
