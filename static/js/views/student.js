import { api, downloadFile, esc, isSebSimulated, openModal, setSebSimulated, toast } from "../api.js";
import { cacheExamBundle, clearPendingAnswers, getPendingAnswers, queuePendingAnswers } from "../idb.js";
import { createProctorMonitor, detectDeviceEnvironment } from "../proctor.js";

function formatClock(totalSeconds) {
  const sec = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export async function renderStudentView(container, user, { pendingJoinCode, clearPendingJoinCode }) {
  let dashboard = null;
  let activeExam = null; // { attempt, assessment, accommodations, policy, questions, answers, currentIndex }
  let resultView = null;
  let globalTimerId = null;
  let heartbeatTimerId = null;
  let proctorHandle = null;
  let simulatedOffline = false;

  async function loadDashboard() {
    dashboard = await api("/api/student/dashboard");
    if (dashboard.profile?.screen_reader_mode) {
      document.body.classList.add("high-contrast");
    }
  }

  function stopExamLoops() {
    if (globalTimerId) clearInterval(globalTimerId);
    if (heartbeatTimerId) clearInterval(heartbeatTimerId);
    globalTimerId = null;
    heartbeatTimerId = null;
    if (proctorHandle) {
      proctorHandle.stop();
      proctorHandle = null;
    }
  }

  function render() {
    if (activeExam) {
      renderExamRunner();
      return;
    }
    if (resultView) {
      renderResultScreen();
      return;
    }
    renderDashboard();
  }

  function renderDashboard() {
    const p = dashboard.profile;
    const env = detectDeviceEnvironment();
    container.innerHTML = `
      <div class="workspace" style="grid-template-columns:1fr;max-width:1240px;">
        <section class="main-content">
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Student Examination Portal — ${esc(user.full_name)} (${esc(p.roll_number)})</h2>
                <p class="card-sub">${esc(p.programme_code)} · ${esc(p.class_name)} (Section ${esc(p.section_name)})</p>
              </div>
              <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;">
                <span class="badge ${env.isOnline ? "badge-green" : "badge-amber"}">${env.isOnline ? "Online" : "Offline"}</span>
                <span class="badge ${env.isSeb ? "badge-green" : "badge-blue"}">Browser: ${esc(env.browser)}</span>
                <label class="checkbox-row" style="padding:0.28rem 0.55rem;font-size:0.76rem;">
                  <input type="checkbox" id="toggle-seb-sim" ${isSebSimulated() ? "checked" : ""} /> Simulate SEB/Kiosk Header
                </label>
                <label class="checkbox-row" style="padding:0.28rem 0.55rem;font-size:0.76rem;">
                  <input type="checkbox" id="toggle-hc-mode" ${document.body.classList.contains("high-contrast") ? "checked" : ""} /> High-Contrast Accessibility
                </label>
              </div>
            </div>

            ${
              p.extra_time_pct || p.reduced_proctoring || p.screen_reader_mode
                ? `<div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.9rem;">
                    <span class="badge badge-blue">Institutional Accommodations Active:</span>
                    ${p.extra_time_pct ? `<span class="badge badge-green">+${p.extra_time_pct}% Extra Time</span>` : ""}
                    ${p.reduced_proctoring ? `<span class="badge badge-amber">Reduced Proctoring Sensitivity</span>` : ""}
                    ${p.screen_reader_mode ? `<span class="badge badge-green">Screen-Reader ARIA Live Mode</span>` : ""}
                  </div>`
                : ""
            }

            <form id="qr-join-form" style="display:flex;gap:0.6rem;flex-wrap:wrap;align-items:end;background:var(--bg-subtle);padding:0.85rem;border-radius:10px;border:1px solid var(--border);">
              <div class="field" style="flex:1;min-width:220px;">
                <label for="qr-code-input">Join via Assessment PIN or QR Code</label>
                <input id="qr-code-input" value="${esc(pendingJoinCode || "")}" placeholder="Enter 6-digit PIN (e.g. 482910) or QR code (e.g. EX-CS201A)" class="mono" required />
              </div>
              <button type="submit" class="btn btn-primary">Verify Attendance &amp; Join</button>
            </form>
          </div>

          <div class="card">
            <div class="card-header">
              <div>
                <h3 class="card-title">Scheduled &amp; Completed Assessments</h3>
                <p class="card-sub">Enrolled section assessments, attempt limits, and released scorecards</p>
              </div>
            </div>
            <div style="display:flex;flex-direction:column;gap:0.85rem;">
              ${dashboard.assessments
                .map((a) => {
                  const canStart = a.in_progress_attempt_id || a.attempts_used < a.max_attempts;
                  return `
                  <div class="card" style="padding:1rem;background:var(--bg-subtle);">
                    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;flex-wrap:wrap;">
                      <div>
                        <div style="display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                          <strong>${esc(a.title)}</strong>
                          <span class="badge badge-blue">${esc(a.subject_code)}</span>
                          <span class="badge ${a.category === "available" ? "badge-green" : a.category === "upcoming" ? "badge-amber" : ""}">${esc((a.category || "available").toUpperCase())}</span>
                          <span class="badge ${a.my_attendance === "absent" ? "badge-red" : "badge-green"}">Attendance: ${esc(a.my_attendance || "present")}</span>
                          <span class="badge">${a.allow_backward_nav ? "Free Navigation" : "Forward-Only Lock"}</span>
                          ${a.per_question_seconds > 0 ? `<span class="badge badge-amber">${a.per_question_seconds}s/Q Timer</span>` : ""}
                          ${a.require_seb_or_kiosk ? `<span class="badge badge-red">SEB Required</span>` : ""}
                          ${a.accommodations?.extra_time_pct ? `<span class="badge badge-green">+${a.accommodations.extra_time_pct}% Your Extra Time</span>` : ""}
                        </div>
                        <p style="margin:0.3rem 0;font-size:0.83rem;color:var(--text-secondary);">${esc(a.description)}</p>
                        <div style="font-size:0.78rem;color:var(--text-muted);">
                          Duration: ${a.duration_minutes} min · Attempts: ${a.attempts_used}/${a.max_attempts} (${esc(a.score_policy)}) ·
                          Warning Threshold: ${a.warning_threshold} · Code: <strong class="mono">${esc(a.access_code)}</strong>
                        </div>
                      </div>
                      <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;">
                        ${
                          a.results_visible && a.official_percentage != null
                            ? `<span class="badge badge-green" style="font-size:0.84rem;padding:0.35rem 0.7rem;">Score: ${a.official_percentage}%</span>`
                            : ""
                        }
                        ${
                          canStart
                            ? `<button type="button" class="btn btn-primary btn-sm launch-exam-btn" data-code="${esc(a.access_code)}">${
                                a.in_progress_attempt_id ? "Resume Exam" : "Start Exam"
                              }</button>`
                            : `<span class="badge">Attempts Completed</span>`
                        }
                        ${
                          a.attempts_used > 0
                            ? `<button type="button" class="btn btn-outline btn-sm view-result-btn" data-id="${a.id}">View Result / Key</button>`
                            : ""
                        }
                      </div>
                    </div>
                  </div>`;
                })
                .join("") || `<p>No assessments scheduled for your section yet.</p>`}
            </div>
          </div>
        </section>
      </div>
    `;

    document.getElementById("toggle-seb-sim").onchange = (e) => {
      setSebSimulated(e.target.checked);
      toast(`SEB/Kiosk header simulation ${e.target.checked ? "enabled" : "disabled"}`, "info");
      renderDashboard();
    };
    document.getElementById("toggle-hc-mode").onchange = (e) => {
      document.body.classList.toggle("high-contrast", e.target.checked);
    };

    document.getElementById("qr-join-form").onsubmit = (e) => {
      e.preventDefault();
      const code = document.getElementById("qr-code-input").value.trim();
      if (code) validateAndPromptLaunch(code);
    };

    container.querySelectorAll(".launch-exam-btn").forEach((btn) => {
      btn.onclick = () => validateAndPromptLaunch(btn.dataset.code);
    });

    container.querySelectorAll(".view-result-btn").forEach((btn) => {
      btn.onclick = () => openResults(Number(btn.dataset.id));
    });
  }

  async function validateAndPromptLaunch(accessCode) {
    try {
      const check = await api(`/api/student/join/${encodeURIComponent(accessCode)}`);
      if (clearPendingJoinCode) clearPendingJoinCode();
      const a = check.assessment;
      const acc = check.accommodations;
      const extraMins = Math.round(a.duration_minutes * (1 + (acc.extra_time_pct || 0) / 100));

      openModal({
        title: `Pre-Exam Verification — ${a.title}`,
        bodyHtml: `
          <div style="display:flex;flex-direction:column;gap:0.65rem;font-size:0.86rem;">
            <div><strong>Subject:</strong> ${esc(a.subject_code)} — ${esc(a.subject_name)}</div>
            <div><strong>Effective Duration:</strong> ${extraMins} minutes ${acc.extra_time_pct ? `(includes +${acc.extra_time_pct}% accommodation)` : ""}</div>
            <div><strong>Navigation Rule:</strong> ${a.allow_backward_nav ? "Free Navigation (Previous/Next & Palette)" : "Forward-Only Linear Lock (No backtracking)"}</div>
            <div><strong>Anti-Cheating Policy:</strong> Threshold ${acc.reduced_proctoring ? a.warning_threshold * 2 : a.warning_threshold} violations → <strong>${esc(a.violation_consequence)}</strong></div>
            <div><strong>Device Lockdown:</strong> ${a.require_fullscreen ? "Fullscreen enforced" : "Standard window"} · ${a.block_clipboard_shortcuts ? "Clipboard/Shortcuts blocked" : "Clipboard allowed"} · ${a.require_seb_or_kiosk && !acc.seb_exempt ? "SEB/Kiosk Verified" : "Browser Verified"}</div>
            <div><strong>Offline Resilience:</strong> Exam bundle cached in IndexedDB with periodic auto-save heartbeats.</div>
          </div>
        `,
        footerHtml: `
          <button type="button" class="btn btn-outline" id="precheck-cancel">Cancel</button>
          <button type="button" class="btn btn-emerald" id="precheck-begin">${check.resumable_attempt_id ? "Resume Examination" : "Enter Fullscreen & Begin Exam"}</button>
        `,
        onMount: ({ close }) => {
          document.getElementById("precheck-cancel").onclick = close;
          document.getElementById("precheck-begin").onclick = async () => {
            close();
            if (a.require_fullscreen && document.documentElement.requestFullscreen) {
              await document.documentElement.requestFullscreen().catch(() => {});
            }
            await beginExamSession(a.id);
          };
        },
      });
    } catch (err) {
      toast(err.message, "danger", 6000);
    }
  }

  async function beginExamSession(assessmentId) {
    try {
      const bundle = await api(`/api/student/assessments/${assessmentId}/start`, { method: "POST" });
      await cacheExamBundle(bundle.attempt.id, bundle);
      const pending = await getPendingAnswers(bundle.attempt.id);
      const mergedAnswers = { ...(bundle.saved_answers || {}), ...(pending?.answers || {}) };

      const firstPerQ = bundle.questions[0]?.per_question_seconds || bundle.assessment.effective_per_question_seconds || 0;
      activeExam = {
        attempt: bundle.attempt,
        assessment: bundle.assessment,
        accommodations: bundle.accommodations,
        policy: bundle.policy,
        questions: bundle.questions,
        answers: mergedAnswers,
        currentIndex: Math.min(bundle.attempt.current_question_index || 0, bundle.questions.length - 1),
        perQuestionRemaining: firstPerQ,
        disconnectedAtMs: null,
        lastSyncText: pending ? "Pending answers restored from local cache" : "Connected & Synced",
      };

      startExamTimersAndProctor();
      render();
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  function startExamTimersAndProctor() {
    stopExamLoops();
    const { attempt, assessment, policy } = activeExam;

    globalTimerId = setInterval(async () => {
      if (!activeExam) return;
      const expMs = new Date(attempt.expires_at).getTime();
      const remSec = Math.max(0, Math.floor((expMs - Date.now()) / 1000));
      const gEl = document.getElementById("global-timer-display");
      if (gEl) {
        gEl.textContent = formatClock(remSec);
        gEl.classList.toggle("urgent", remSec <= 120);
      }

      const curQ = activeExam.questions[activeExam.currentIndex];
      const activePerQ = curQ?.per_question_seconds || assessment.effective_per_question_seconds || 0;
      if (activePerQ > 0) {
        activeExam.perQuestionRemaining -= 1;
        const qEl = document.getElementById("perq-timer-display");
        if (qEl) {
          qEl.textContent = formatClock(activeExam.perQuestionRemaining);
          qEl.classList.toggle("urgent", activeExam.perQuestionRemaining <= 10);
        }
        if (activeExam.perQuestionRemaining <= 0) {
          if (activeExam.currentIndex < activeExam.questions.length - 1) {
            activeExam.currentIndex += 1;
            const nextQ = activeExam.questions[activeExam.currentIndex];
            activeExam.perQuestionRemaining = nextQ?.per_question_seconds || assessment.effective_per_question_seconds || 0;
            toast("Question timer expired — moved to next question", "warn");
            renderExamRunner();
          } else {
            await finalizeExam(true, "Final question timer expired");
            return;
          }
        }
      }

      if (remSec <= 0) {
        await finalizeExam(true, "Assessment global timer expired");
      }
    }, 1000);

    const hbMs = Math.max(3000, (policy.heartbeat_interval_seconds || 6) * 1000);
    heartbeatTimerId = setInterval(() => {
      flushHeartbeat(false);
    }, hbMs);

    window.addEventListener("offline", () => {
      if (!activeExam) return;
      activeExam.disconnectedAtMs = Date.now();
      activeExam.lastSyncText = "Disconnected — answers buffered locally";
      const el = document.getElementById("sync-status-badge");
      if (el) el.textContent = activeExam.lastSyncText;
    });
    window.addEventListener("online", async () => {
      if (!activeExam) return;
      const offSec = activeExam.disconnectedAtMs ? Math.round((Date.now() - activeExam.disconnectedAtMs) / 1000) : 0;
      activeExam.disconnectedAtMs = null;
      await api(`/api/student/attempts/${activeExam.attempt.id}/network-event`, {
        method: "POST",
        body: JSON.stringify({ event_type: "reconnected", offline_seconds: offSec }),
      }).catch(() => {});
      await flushHeartbeat(true);
    });

    proctorHandle = createProctorMonitor({
      requireFullscreen: policy.require_fullscreen,
      blockClipboardShortcuts: policy.block_clipboard_shortcuts,
      onViolation: async (eventType, metadata) => {
        if (!activeExam) return;
        try {
          const res = await api(`/api/student/attempts/${activeExam.attempt.id}/violation`, {
            method: "POST",
            body: JSON.stringify({ event_type: eventType, metadata }),
          });
          activeExam.attempt.violation_count = res.violation_count;
          const badge = document.getElementById("proctor-count-badge");
          if (badge) badge.textContent = `Warnings: ${res.violation_count}/${res.threshold}`;

          if (res.action === "warning") {
            toast(res.message, "warn", 5500);
          } else if (res.action === "final_warning") {
            openModal({
              title: "FINAL ANTI-CHEATING WARNING",
              bodyHtml: `<div class="badge badge-red" style="display:block;padding:0.85rem;border-radius:8px;font-size:0.9rem;">${esc(res.message)}</div>
                <p style="margin-top:0.75rem;font-size:0.86rem;">Keep this assessment window focused and in fullscreen. Any further violation will trigger immediate consequence.</p>`,
              footerHtml: `<button type="button" class="btn btn-primary" id="ack-final-warn">I Understand — Return to Exam</button>`,
              onMount: ({ close }) => {
                document.getElementById("ack-final-warn").onclick = () => {
                  close();
                  if (policy.require_fullscreen && !document.fullscreenElement) {
                    document.documentElement.requestFullscreen?.().catch(() => {});
                  }
                };
              },
            });
          } else if (res.action === "auto_submitted" || res.action === "flagged_locked") {
            stopExamLoops();
            toast(res.message, "danger", 7000);
            const aid = activeExam.assessment.id;
            activeExam = null;
            if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
            await loadDashboard();
            await openResults(aid);
          } else {
            toast(res.message, "danger");
          }
        } catch (_) {}
      },
    });
  }

  async function flushHeartbeat(wasOfflineReconnect = false) {
    if (!activeExam) return;
    const { attempt, currentIndex, answers } = activeExam;
    const payload = {
      current_question_index: currentIndex,
      answers,
      offline_synced: wasOfflineReconnect,
    };

    if (simulatedOffline || !navigator.onLine) {
      await queuePendingAnswers(attempt.id, payload);
      activeExam.lastSyncText = "Offline — queued safely in IndexedDB";
      const el = document.getElementById("sync-status-badge");
      if (el) el.textContent = activeExam.lastSyncText;
      return;
    }

    try {
      const pending = await getPendingAnswers(attempt.id);
      if (pending) {
        payload.offline_synced = true;
        payload.answers = { ...answers, ...(pending.answers || {}) };
      }
      const res = await api(`/api/student/attempts/${attempt.id}/heartbeat`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (pending) await clearPendingAnswers(attempt.id);
      if (res.auto_submitted) {
        stopExamLoops();
        toast("Attempt auto-submitted on server timer expiry", "warn");
        const aid = activeExam.assessment.id;
        activeExam = null;
        await loadDashboard();
        await openResults(aid);
        return;
      }
      activeExam.lastSyncText = payload.offline_synced
        ? `Synced offline queue at ${new Date().toLocaleTimeString()}`
        : `Auto-saved ${new Date().toLocaleTimeString()}`;
      const el = document.getElementById("sync-status-badge");
      if (el) el.textContent = activeExam.lastSyncText;
    } catch (_) {
      await queuePendingAnswers(attempt.id, payload);
      activeExam.lastSyncText = "Network drop — buffered in IndexedDB";
      const el = document.getElementById("sync-status-badge");
      if (el) el.textContent = activeExam.lastSyncText;
    }
  }

  async function finalizeExam(isAuto = false, reason = "") {
    if (!activeExam) return;
    const attemptId = activeExam.attempt.id;
    const assessmentId = activeExam.assessment.id;
    await flushHeartbeat(false);
    try {
      await api(`/api/student/attempts/${attemptId}/submit`, { method: "POST" });
      await clearPendingAnswers(attemptId);
      stopExamLoops();
      activeExam = null;
      if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
      toast(isAuto ? `Exam auto-submitted (${reason})` : "Assessment submitted successfully!", "success");
      await loadDashboard();
      await openResults(assessmentId);
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  function renderExamRunner() {
    const { attempt, assessment, accommodations, questions, answers, currentIndex, perQuestionRemaining, lastSyncText } =
      activeExam;
    const q = questions[currentIndex];
    const currentAns = answers[String(q.id)];
    const expMs = new Date(attempt.expires_at).getTime();
    const remSec = Math.max(0, Math.floor((expMs - Date.now()) / 1000));
    const threshold = accommodations.reduced_proctoring ? assessment.warning_threshold * 2 : assessment.warning_threshold;
    const linearLocked = !assessment.allow_backward_nav;

    container.innerHTML = `
      <div class="workspace" style="grid-template-columns:1fr;max-width:1100px;">
        <section class="main-content" aria-live="${accommodations.screen_reader_mode ? "polite" : "off"}">
          <div class="exam-runner-bar">
            <div>
              <strong>${esc(assessment.title)}</strong>
              <div style="font-size:0.75rem;color:#cbd5e1;">
                Attempt #${attempt.attempt_number} · ${linearLocked ? "Forward-Only Linear Mode" : "Free Navigation"}
                ${accommodations.extra_time_pct ? ` · +${accommodations.extra_time_pct}% Extra Time` : ""}
              </div>
            </div>
            <div style="display:flex;gap:0.65rem;align-items:center;flex-wrap:wrap;">
              <div class="timer-box" title="Global remaining time">Global: <span id="global-timer-display">${formatClock(remSec)}</span></div>
              ${
                (q.per_question_seconds || assessment.effective_per_question_seconds) > 0
                  ? `<div class="timer-box" title="Per-question timer">Q-Timer: <span id="perq-timer-display">${formatClock(perQuestionRemaining)}</span></div>`
                  : ""
              }
              <span id="proctor-count-badge" class="badge badge-amber">Warnings: ${attempt.violation_count}/${threshold}</span>
              <span id="sync-status-badge" class="badge badge-green">${esc(lastSyncText)}</span>
            </div>
          </div>

          <div class="card" style="padding:0.75rem 1rem;background:var(--bg-subtle);display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
            <span style="font-size:0.78rem;color:var(--text-secondary);">Resilience &amp; Proctoring Controls:</span>
            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
              <button type="button" class="btn btn-outline btn-sm" id="toggle-sim-offline">${simulatedOffline ? "Reconnect Network (Sync IDB)" : "Simulate Network Drop (IndexedDB)"}</button>
              <button type="button" class="btn btn-outline btn-sm" id="sim-violation-btn">Test Anti-Cheat Warning</button>
              <button type="button" class="btn btn-outline btn-sm" id="manual-save-btn">Save Now</button>
            </div>
          </div>

          <div class="exam-layout">
            <div class="card">
              <h3 class="card-title" style="font-size:0.92rem;margin-bottom:0.65rem;">Question Palette</h3>
              <div class="palette-grid">
                ${questions
                  .map((item, idx) => {
                    const isAnswered = answers[String(item.id)] !== undefined && answers[String(item.id)] !== null && answers[String(item.id)] !== "";
                    const isLocked = linearLocked && idx < currentIndex;
                    return `<button type="button" class="palette-btn ${idx === currentIndex ? "current" : isAnswered ? "answered" : ""} ${isLocked ? "locked" : ""}" data-qjump="${idx}" ${isLocked ? "disabled" : ""}>${idx + 1}</button>`;
                  })
                  .join("")}
              </div>
              <div style="margin-top:1rem;font-size:0.76rem;color:var(--text-muted);">
                ${linearLocked ? "Forward-only mode: previous questions are locked once you advance." : "Click any number to jump between questions."}
              </div>
              <button type="button" class="btn btn-danger" id="submit-exam-btn" style="width:100%;margin-top:1rem;">Submit Assessment</button>
            </div>

            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.75rem;">
                <span class="badge badge-blue">Question ${currentIndex + 1} of ${questions.length} · ${esc(q.question_type.toUpperCase())}</span>
                <span class="badge">${q.marks} Marks</span>
              </div>
              <p style="font-size:1.02rem;font-weight:600;margin-top:0;">${esc(q.prompt)}</p>

              <div id="question-input-area" style="display:flex;flex-direction:column;gap:0.6rem;margin-top:0.85rem;">
                ${renderQuestionInputHtml(q, currentAns)}
              </div>

              <div style="display:flex;justify-content:space-between;margin-top:1.35rem;padding-top:0.9rem;border-top:1px solid var(--border);">
                <button type="button" class="btn btn-outline" id="prev-q-btn" ${linearLocked || currentIndex === 0 ? "disabled" : ""}>← Previous</button>
                ${
                  currentIndex < questions.length - 1
                    ? `<button type="button" class="btn btn-primary" id="next-q-btn">${linearLocked ? "Lock &amp; Next →" : "Next →"}</button>`
                    : `<button type="button" class="btn btn-emerald" id="finish-q-btn">Finish &amp; Submit</button>`
                }
              </div>
            </div>
          </div>
        </section>
      </div>
    `;

    bindQuestionInputEvents(q);

    document.getElementById("toggle-sim-offline").onclick = async () => {
      simulatedOffline = !simulatedOffline;
      if (!simulatedOffline) {
        const offSec = activeExam.disconnectedAtMs ? Math.round((Date.now() - activeExam.disconnectedAtMs) / 1000) : 5;
        activeExam.disconnectedAtMs = null;
        await api(`/api/student/attempts/${activeExam.attempt.id}/network-event`, {
          method: "POST",
          body: JSON.stringify({ event_type: "reconnected", offline_seconds: offSec }),
        }).catch(() => {});
        await flushHeartbeat(true);
        toast("Reconnected! Saved answers synced without penalty.", "success");
      } else {
        activeExam.disconnectedAtMs = Date.now();
        await api(`/api/student/attempts/${activeExam.attempt.id}/network-event`, {
          method: "POST",
          body: JSON.stringify({ event_type: "disconnected", offline_seconds: 0 }),
        }).catch(() => {});
        toast("Simulated disconnect logged (not treated as cheating).", "warn");
      }
      renderExamRunner();
    };
    document.getElementById("sim-violation-btn").onclick = () => proctorHandle?.triggerTestViolation("tab_switch");
    document.getElementById("manual-save-btn").onclick = () => flushHeartbeat(false);

    container.querySelectorAll("[data-qjump]").forEach((btn) => {
      btn.onclick = async () => {
        const targetIdx = Number(btn.dataset.qjump);
        if (linearLocked && targetIdx < activeExam.currentIndex) return;
        activeExam.currentIndex = targetIdx;
        if (assessment.effective_per_question_seconds > 0) {
          activeExam.perQuestionRemaining = assessment.effective_per_question_seconds;
        }
        await flushHeartbeat(false);
        renderExamRunner();
      };
    });

    const prevBtn = document.getElementById("prev-q-btn");
    if (prevBtn) {
      prevBtn.onclick = async () => {
        if (!linearLocked && activeExam.currentIndex > 0) {
          activeExam.currentIndex -= 1;
          await flushHeartbeat(false);
          renderExamRunner();
        }
      };
    }

    const nextBtn = document.getElementById("next-q-btn");
    if (nextBtn) {
      nextBtn.onclick = async () => {
        if (activeExam.currentIndex < questions.length - 1) {
          activeExam.currentIndex += 1;
          if (assessment.effective_per_question_seconds > 0) {
            activeExam.perQuestionRemaining = assessment.effective_per_question_seconds;
          }
          await flushHeartbeat(false);
          renderExamRunner();
        }
      };
    }

    const submitAction = () => {
      openModal({
        title: "Submit Assessment?",
        bodyHtml: `<p>Are you sure you want to submit your attempt now? Unanswered questions will receive 0 marks.</p>`,
        footerHtml: `
          <button type="button" class="btn btn-outline" id="sub-cancel">Keep Working</button>
          <button type="button" class="btn btn-danger" id="sub-confirm">Confirm Final Submit</button>
        `,
        onMount: ({ close }) => {
          document.getElementById("sub-cancel").onclick = close;
          document.getElementById("sub-confirm").onclick = () => {
            close();
            finalizeExam(false);
          };
        },
      });
    };
    document.getElementById("submit-exam-btn").onclick = submitAction;
    const finishBtn = document.getElementById("finish-q-btn");
    if (finishBtn) finishBtn.onclick = submitAction;
  }

  function renderQuestionInputHtml(q, currentAns) {
    if (q.question_type === "mcq" || q.question_type === "true_false") {
      const opts = q.question_type === "true_false" && (!q.options || !q.options.length) ? ["True", "False"] : q.options;
      return opts
        .map(
          (opt) => `
        <label class="option-label">
          <input type="radio" name="q_mcq" value="${esc(opt)}" ${currentAns === opt ? "checked" : ""} />
          <span>${esc(opt)}</span>
        </label>`
        )
        .join("");
    }
    if (q.question_type === "multi_select") {
      const selected = Array.isArray(currentAns) ? currentAns : [];
      return q.options
        .map(
          (opt) => `
        <label class="option-label">
          <input type="checkbox" name="q_multi" value="${esc(opt)}" ${selected.includes(opt) ? "checked" : ""} />
          <span>${esc(opt)}</span>
        </label>`
        )
        .join("");
    }
    if (q.question_type === "coding") {
      const val = currentAns !== undefined && currentAns !== null ? currentAns : q.starter_code || "";
      return `
        <div class="field">
          <label>Code Editor (${esc(q.code_language || "python")})</label>
          <textarea id="q-text-answer" class="mono" rows="9" spellcheck="false">${esc(val)}</textarea>
        </div>`;
    }
    return `
      <div class="field">
        <label>Your Response</label>
        <textarea id="q-text-answer" rows="${q.question_type === "long_answer" ? 7 : 4}" placeholder="Type your answer here...">${esc(currentAns || "")}</textarea>
      </div>`;
  }

  function bindQuestionInputEvents(q) {
    if (q.question_type === "mcq" || q.question_type === "true_false") {
      container.querySelectorAll('input[name="q_mcq"]').forEach((inp) => {
        inp.onchange = () => {
          activeExam.answers[String(q.id)] = inp.value;
        };
      });
    } else if (q.question_type === "multi_select") {
      container.querySelectorAll('input[name="q_multi"]').forEach((inp) => {
        inp.onchange = () => {
          const checked = Array.from(container.querySelectorAll('input[name="q_multi"]:checked')).map((c) => c.value);
          activeExam.answers[String(q.id)] = checked;
        };
      });
    } else {
      const ta = document.getElementById("q-text-answer");
      if (ta) {
        ta.oninput = () => {
          activeExam.answers[String(q.id)] = ta.value;
        };
      }
    }
  }

  async function openResults(assessmentId) {
    try {
      resultView = await api(`/api/student/assessments/${assessmentId}/result`);
      resultView.assessmentId = assessmentId;
      render();
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  function renderResultScreen() {
    const r = resultView;
    if (!r.results_released) {
      container.innerHTML = `
        <div class="workspace" style="grid-template-columns:1fr;max-width:920px;">
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Submission Recorded — Awaiting Result Publication</h2>
                <p class="card-sub">Release Rule: <strong>${esc(r.result_release_mode)}</strong> ${r.result_release_at ? `(Scheduled: ${esc(r.result_release_at)})` : ""}</p>
              </div>
              <button type="button" class="btn btn-outline" id="back-to-dash-btn">← Back to Dashboard</button>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>Attempt #</th><th>Status</th><th>Submitted At</th></tr></thead>
                <tbody>
                  ${r.attempts.map((a) => `<tr><td>#${a.attempt_number}</td><td><span class="badge badge-blue">${esc(a.status)}</span></td><td>${esc(a.submitted_at || "")}</td></tr>`).join("")}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      `;
      document.getElementById("back-to-dash-btn").onclick = () => {
        resultView = null;
        render();
      };
      return;
    }

    const a = r.assessment;
    container.innerHTML = `
      <div class="workspace" style="grid-template-columns:1fr;max-width:1100px;">
        <section class="main-content">
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Official Result — ${esc(a.title)}</h2>
                <p class="card-sub">${esc(a.subject_code)} · ${esc(a.subject_name)} · Policy: ${esc(a.score_policy.toUpperCase())}</p>
              </div>
              <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
                ${r.allow_scorecard_pdf ? `<button type="button" class="btn btn-primary btn-sm" id="dl-scorecard-pdf">Download Official PDF Scorecard</button>` : ""}
                <button type="button" class="btn btn-outline btn-sm" id="back-to-dash-btn">← Back to Dashboard</button>
              </div>
            </div>

            <div class="grid-3">
              <div class="kpi-card">
                <div class="kpi-label">Official Percentage</div>
                <div class="kpi-value">${r.official_percentage}%</div>
                <div class="kpi-hint"><span class="badge ${r.passed ? "badge-green" : "badge-red"}">${r.passed ? "PASSED" : "BELOW PASS MARK"}</span> (Pass: ${a.pass_marks}%)</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">Answer Summary</div>
                <div class="kpi-value" style="font-size:1.25rem;">${r.correct_count ?? 0} ✓ / ${r.incorrect_count ?? 0} ✗</div>
                <div class="kpi-hint">Unanswered: ${r.unanswered_count ?? 0} · Attempt ${r.attempts.length}/${a.max_attempts}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">Cohort Rank</div>
                <div class="kpi-value">${r.leaderboard_enabled && r.my_rank ? `#${r.my_rank}` : "Hidden"}</div>
                <div class="kpi-hint">${r.leaderboard_enabled ? "Leaderboard enabled for this exam" : "Disabled by policy"}</div>
              </div>
            </div>
          </div>

          ${
            r.show_answer_key
              ? `<div class="card">
                  <div class="card-header"><h3 class="card-title">Answer Key &amp; Question Breakdown</h3></div>
                  <div style="display:flex;flex-direction:column;gap:0.75rem;">
                    ${r.breakdown
                      .map(
                        (q, i) => `
                      <div style="border:1px solid var(--border);border-radius:8px;padding:0.85rem;background:var(--bg-subtle);">
                        <div style="display:flex;justify-content:space-between;gap:0.5rem;">
                          <strong>Q${i + 1} (${esc(q.question_type)})</strong>
                          <span class="badge ${q.marks_awarded >= q.marks ? "badge-green" : q.marks_awarded > 0 ? "badge-amber" : "badge-red"}">${q.marks_awarded} / ${q.marks} Marks</span>
                        </div>
                        <p style="margin:0.35rem 0;">${esc(q.prompt)}</p>
                        <div style="font-size:0.82rem;"><strong>Your Answer:</strong> <span class="mono">${esc(JSON.stringify(q.student_answer))}</span></div>
                        <div style="font-size:0.82rem;color:var(--emerald);"><strong>Correct / Reference Key:</strong> <span class="mono">${esc(JSON.stringify(q.correct_answer))}</span></div>
                        ${q.explanation ? `<div style="font-size:0.8rem;color:var(--text-secondary);margin-top:0.25rem;"><em>Explanation:</em> ${esc(q.explanation)}</div>` : ""}
                        ${q.teacher_feedback ? `<div style="font-size:0.8rem;color:var(--primary);margin-top:0.25rem;"><em>Faculty Feedback:</em> ${esc(q.teacher_feedback)}</div>` : ""}
                      </div>`
                      )
                      .join("")}
                  </div>
                </div>`
              : `<div class="card"><p style="margin:0;color:var(--text-muted);">Answer key visibility is restricted by institutional/exam settings.</p></div>`
          }

          ${
            r.leaderboard_enabled && r.leaderboard.length
              ? `<div class="card">
                  <div class="card-header"><h3 class="card-title">Cohort Leaderboard (Top ${r.leaderboard.length})</h3></div>
                  <div class="table-wrap">
                    <table>
                      <thead><tr><th>Rank</th><th>Roll No</th><th>Student</th><th>Percentage</th></tr></thead>
                      <tbody>
                        ${r.leaderboard
                          .map(
                            (row) => `<tr style="${row.is_me ? "background:var(--primary-soft);font-weight:700;" : ""}">
                            <td>#${row.rank}</td>
                            <td class="mono">${esc(row.roll_number)}</td>
                            <td>${esc(row.student_name)} ${row.is_me ? `<span class="badge badge-blue">You</span>` : ""}</td>
                            <td>${row.percentage}%</td>
                          </tr>`
                          )
                          .join("")}
                      </tbody>
                    </table>
                  </div>
                </div>`
              : ""
          }
        </section>
      </div>
    `;

    document.getElementById("back-to-dash-btn").onclick = () => {
      resultView = null;
      render();
    };
    const pdfBtn = document.getElementById("dl-scorecard-pdf");
    if (pdfBtn) {
      pdfBtn.onclick = () => downloadFile(`/api/student/assessments/${r.assessmentId}/scorecard.pdf`, `scorecard_${r.assessmentId}.pdf`).catch((e) => toast(e.message, "danger"));
    }
  }

  await loadDashboard();
  render();
  if (pendingJoinCode) {
    validateAndPromptLaunch(pendingJoinCode);
  }

  const syncTimer = setInterval(async () => {
    if (!container.isConnected) {
      clearInterval(syncTimer);
      return;
    }
    if (document.visibilityState !== "visible" || activeExam || resultView) return;
    if (document.getElementById("app-dialog")?.open) return;
    try {
      await loadDashboard();
      render();
    } catch (_) {}
  }, 15000);
}
