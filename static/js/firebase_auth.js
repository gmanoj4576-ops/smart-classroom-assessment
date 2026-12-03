/**
 * Firebase Web SDK v10 Google Auth integration + Demo Google Account Chooser fallback.
 * Uses real Firebase `signInWithPopup(auth, GoogleAuthProvider)` whenever a Firebase
 * config is provided (via server environment variables or saved in localStorage),
 * and provides an interactive Google Account picker + config modal out-of-the-box.
 */

import { esc, openModal, toast } from "./api.js";

const FB_CONFIG_KEY = "aurelia_firebase_web_config";

export function getSavedFirebaseConfig(serverConfig = null) {
  if (serverConfig && serverConfig.apiKey && serverConfig.authDomain && serverConfig.projectId) {
    return serverConfig;
  }
  try {
    const raw = localStorage.getItem(FB_CONFIG_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed.apiKey && parsed.authDomain && parsed.projectId) return parsed;
  } catch (_) {}
  return null;
}

export function saveFirebaseConfig(cfg) {
  if (!cfg) {
    localStorage.removeItem(FB_CONFIG_KEY);
    return;
  }
  localStorage.setItem(FB_CONFIG_KEY, JSON.stringify(cfg));
}

export const GOOGLE_LOGO_SVG = `
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
    <path fill="#EA4335" d="M12 10.2v3.9h5.4c-.2 1.3-1.5 3.9-5.4 3.9-3.3 0-6-2.7-6-6s2.7-6 6-6c1.9 0 3.1.8 3.8 1.5l2.6-2.5C16.8 3.5 14.6 2.5 12 2.5 6.8 2.5 2.5 6.8 2.5 12s4.3 9.5 9.5 9.5c5.5 0 9.1-3.8 9.1-9.2 0-.6-.1-1.1-.2-1.6H12z"/>
    <path fill="#34A853" d="M3.6 7.5l3.2 2.3C7.7 7.7 9.7 6.3 12 6.3c1.9 0 3.1.8 3.8 1.5l2.6-2.5C16.8 3.5 14.6 2.5 12 2.5 8.2 2.5 4.9 4.7 3.6 7.5z" opacity="0"/>
  </svg>
`;

async function runFirebasePopup(fbConfig) {
  const [{ initializeApp, getApps }, { getAuth, signInWithPopup, GoogleAuthProvider }] = await Promise.all([
    import("https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js"),
    import("https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js"),
  ]);
  const app = getApps().length ? getApps()[0] : initializeApp(fbConfig);
  const auth = getAuth(app);
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });
  const result = await signInWithPopup(auth, provider);
  const idToken = await result.user.getIdToken();
  return {
    id_token: idToken,
    firebase_api_key: fbConfig.apiKey,
    email: result.user.email,
    full_name: result.user.displayName || result.user.email?.split("@")[0] || "Google User",
    google_uid: result.user.uid,
  };
}

export async function runFirebaseRedirectFlow(serverConfig = null) {
  const fbConfig = getSavedFirebaseConfig(serverConfig);
  if (!fbConfig) {
    throw new Error("Firebase Web Config is not configured on the server.");
  }
  const [{ initializeApp, getApps }, { getAuth, getRedirectResult, signInWithRedirect, GoogleAuthProvider }] =
    await Promise.all([
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js"),
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js"),
    ]);
  const app = getApps().length ? getApps()[0] : initializeApp(fbConfig);
  const auth = getAuth(app);
  const result = await getRedirectResult(auth);
  if (result && result.user) {
    const idToken = await result.user.getIdToken();
    return {
      id_token: idToken,
      firebase_api_key: fbConfig.apiKey,
      email: result.user.email,
      full_name: result.user.displayName || result.user.email?.split("@")[0] || "Google User",
      google_uid: result.user.uid,
    };
  }
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });
  await signInWithRedirect(auth, provider);
  return null;
}

export function promptGoogleAccount({ serverFirebaseConfig = null, defaultName = "", defaultEmail = "" } = {}) {
  return new Promise((resolve, reject) => {
    if (window.ClassRecapAndroid && typeof window.ClassRecapAndroid.startGoogleSignIn === "function") {
      window.ClassRecapAndroid.startGoogleSignIn(`${window.location.origin}/?app_google_auth=1`);
      reject(new Error("cancelled"));
      return;
    }

    const activeFb = getSavedFirebaseConfig(serverFirebaseConfig);
    if (activeFb) {
      runFirebasePopup(activeFb)
        .then(resolve)
        .catch((err) => {
          toast(`Firebase Google Popup error: ${err.message}`, "danger");
          reject(err);
        });
      return;
    }

    openModal({
      title: "Google Account Authentication (Firebase / Sandbox)",
      bodyHtml: `
        <p style="margin-top:0;font-size:0.84rem;color:var(--text-secondary);">
          Continue with a Google account below, or paste your Firebase Web Config to launch the live Google OAuth popup.
        </p>

        <form id="google-sandbox-form" class="form-grid" style="grid-template-columns:1fr;margin-bottom:1rem;">
          <div class="field">
            <label for="g-email">Google Email Address</label>
            <input id="g-email" type="email" required value="${esc(defaultEmail)}" placeholder="e.g. aarav.mehta@aurelia.edu or student.new@gmail.com" />
          </div>
          <div class="field">
            <label for="g-name">Google Display Name</label>
            <input id="g-name" type="text" required value="${esc(defaultName)}" placeholder="e.g. Riya Sharma" />
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <button type="submit" class="btn btn-primary btn-sm">Continue with this Google Account</button>
            <button type="button" class="btn btn-outline btn-sm quick-g-btn" data-email="aarav.mehta@aurelia.edu" data-name="Aarav Mehta">Use Seeded Student</button>
            <button type="button" class="btn btn-outline btn-sm quick-g-btn" data-email="ananya.sharma@aurelia.edu" data-name="Prof. Ananya Sharma">Use Seeded Teacher</button>
            <button type="button" class="btn btn-outline btn-sm quick-g-btn" data-email="admin@aurelia.edu" data-name="Dr. Elena Vance">Use Seeded Admin</button>
          </div>
        </form>

        <details style="border-top:1px solid var(--border);padding-top:0.75rem;">
          <summary style="cursor:pointer;font-size:0.82rem;font-weight:700;color:var(--primary);">Configure Live Firebase Google Auth (Optional)</summary>
          <form id="fb-config-form" class="form-grid" style="margin-top:0.65rem;">
            <div class="field"><label>Firebase apiKey</label><input name="apiKey" required placeholder="AIzaSy..." /></div>
            <div class="field"><label>Firebase authDomain</label><input name="authDomain" required placeholder="your-app.firebaseapp.com" /></div>
            <div class="field"><label>Firebase projectId</label><input name="projectId" required placeholder="your-project-id" /></div>
            <div class="field"><label>Firebase appId (Optional)</label><input name="appId" placeholder="1:123:web:abc" /></div>
            <div style="grid-column:1/-1;"><button type="submit" class="btn btn-emerald btn-sm">Save Firebase Config &amp; Launch Google Popup</button></div>
          </form>
        </details>
      `,
      footerHtml: `<button type="button" class="btn btn-outline" id="g-cancel-btn">Cancel</button>`,
      onMount: ({ close }) => {
        document.getElementById("g-cancel-btn").onclick = () => {
          close();
          reject(new Error("cancelled"));
        };

        document.querySelectorAll(".quick-g-btn").forEach((b) => {
          b.onclick = () => {
            document.getElementById("g-email").value = b.dataset.email;
            document.getElementById("g-name").value = b.dataset.name;
          };
        });

        document.getElementById("google-sandbox-form").onsubmit = (e) => {
          e.preventDefault();
          const email = document.getElementById("g-email").value.trim().toLowerCase();
          const full_name = document.getElementById("g-name").value.trim();
          close();
          resolve({
            id_token: null,
            firebase_api_key: null,
            email,
            full_name,
            google_uid: `google-${btoa(email).replace(/[^a-zA-Z0-9]/g, "").slice(0, 14)}`,
          });
        };

        document.getElementById("fb-config-form").onsubmit = async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target);
          const cfg = {
            apiKey: fd.get("apiKey").trim(),
            authDomain: fd.get("authDomain").trim(),
            projectId: fd.get("projectId").trim(),
            appId: fd.get("appId").trim(),
          };
          saveFirebaseConfig(cfg);
          close();
          try {
            const res = await runFirebasePopup(cfg);
            resolve(res);
          } catch (err) {
            toast(`Firebase popup failed: ${err.message}`, "danger");
            reject(err);
          }
        };
      },
    });
  });
}
