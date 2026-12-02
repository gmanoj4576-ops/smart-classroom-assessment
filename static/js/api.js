const TOKEN_KEY = "aurelia_assess_token";
const SEB_SIM_KEY = "aurelia_seb_simulated";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function isSebSimulated() {
  return localStorage.getItem(SEB_SIM_KEY) === "1";
}

export function setSebSimulated(val) {
  localStorage.setItem(SEB_SIM_KEY, val ? "1" : "0");
}

export function esc(val) {
  const s = val === null || val === undefined ? "" : String(val);
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (isSebSimulated()) headers.set("X-SafeExamBrowser", "verified");

  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...options, headers, credentials: "include" });
  const contentType = resp.headers.get("content-type") || "";
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    if (contentType.includes("application/json")) {
      const data = await resp.json().catch(() => ({}));
      if (Array.isArray(data.detail)) {
        message = data.detail.map((d) => `${(d.loc || []).slice(-1)[0] || "field"}: ${d.msg}`).join("; ");
      } else {
        message = data.detail || data.message || message;
      }
    } else {
      const txt = await resp.text().catch(() => "");
      if (txt) message = txt;
    }
    const err = new Error(message);
    err.status = resp.status;
    throw err;
  }
  if (contentType.includes("application/json")) return resp.json();
  return resp;
}

export async function downloadFile(path, fallbackFilename) {
  const headers = new Headers();
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(path, { headers, credentials: "include" });
  if (!resp.ok) {
    const errData = await resp.json().catch(() => ({}));
    throw new Error(errData.detail || `Download failed (${resp.status})`);
  }
  const blob = await resp.blob();
  const disp = resp.headers.get("content-disposition") || "";
  const match = disp.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : fallbackFilename;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function toast(message, variant = "info", durationMs = 4500) {
  const region = document.getElementById("toast-region");
  if (!region) return;
  const el = document.createElement("div");
  el.className = `toast ${variant}`;
  el.textContent = message;
  region.appendChild(el);
  setTimeout(() => el.remove(), durationMs);
}

export function openModal({ title, bodyHtml, footerHtml = "", onMount = null }) {
  const dialog = document.getElementById("app-dialog");
  const titleEl = document.getElementById("dialog-title");
  const bodyEl = document.getElementById("dialog-body");
  const footerEl = document.getElementById("dialog-footer");
  const closeBtn = document.getElementById("dialog-close-btn");

  titleEl.textContent = title;
  bodyEl.innerHTML = bodyHtml;
  footerEl.innerHTML = footerHtml || `<button type="button" class="btn btn-outline" id="modal-default-close">Close</button>`;

  const close = () => {
    if (dialog.open) dialog.close();
  };
  closeBtn.onclick = close;
  const defaultClose = document.getElementById("modal-default-close");
  if (defaultClose) defaultClose.onclick = close;

  if (!dialog.open) dialog.showModal();
  if (onMount) onMount({ dialog, bodyEl, footerEl, close });
  return close;
}
