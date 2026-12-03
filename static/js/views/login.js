import { api, esc, setToken, toast } from "../api.js";
import { GOOGLE_LOGO_SVG, promptGoogleAccount } from "../firebase_auth.js";

export async function renderLoginView(root, { pendingJoinCode, onAuthenticated, onOpenSignup }) {
  let serverFbConfig = null;
  try {
    const pub = await api("/api/auth/public-hierarchy");
    serverFbConfig = pub.firebase_config || null;
  } catch (_) {}

  root.innerHTML = `
    <div style="min-height:100vh;display:grid;place-items:center;padding:1.5rem;background:linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#0f172a 100%);">
      <div class="card" style="width:100%;max-width:420px;padding:2rem 1.85rem;box-shadow:var(--shadow-lg);">
        <div style="text-align:center;margin-bottom:1.5rem;">
          <div class="brand-mark" style="margin:0 auto 0.75rem;width:46px;height:46px;font-size:1.1rem;">CR</div>
          <h1 style="margin:0;font-size:1.45rem;color:var(--text-primary);">ClassRecap Daily</h1>
          <p style="margin:0.25rem 0 0;font-size:0.78rem;color:var(--text-muted);">Recap Today's Class with Daily Assessment</p>
        </div>

        ${
          pendingJoinCode
            ? `<div class="badge badge-amber" style="margin-bottom:1rem;display:flex;justify-content:center;padding:0.5rem;border-radius:8px;">
                Assessment PIN / QR: <strong class="mono" style="margin-left:0.35rem;">${esc(pendingJoinCode)}</strong>
              </div>`
            : ""
        }

        <form id="login-form" style="display:flex;flex-direction:column;gap:0.95rem;">
          <div class="field">
            <label for="login-identifier">Username</label>
            <input id="login-identifier" type="text" required autocomplete="username" placeholder="Enter username or email" />
          </div>
          <div class="field">
            <label for="login-password">Password</label>
            <input id="login-password" type="password" required autocomplete="current-password" placeholder="Enter password" />
          </div>
          <button type="submit" class="btn btn-primary" id="login-submit-btn" style="width:100%;margin-top:0.25rem;">
            Sign In
          </button>
          <div class="auth-divider">or</div>
          <button type="button" class="btn btn-google" id="google-signin-btn" style="width:100%;">
            ${GOOGLE_LOGO_SVG} Sign in with Google
          </button>
          <button type="button" class="btn btn-outline" id="goto-signup-btn" style="width:100%;">
            Sign Up
          </button>
        </form>
      </div>
    </div>
  `;

  document.getElementById("goto-signup-btn").onclick = () => {
    onOpenSignup({});
  };

  document.getElementById("login-form").onsubmit = async (e) => {
    e.preventDefault();
    const identifier = document.getElementById("login-identifier").value.trim();
    const password = document.getElementById("login-password").value;
    const btn = document.getElementById("login-submit-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ identifier, password }),
      });
      setToken(res.access_token);
      toast(`Welcome, ${res.user.full_name}`, "success");
      await onAuthenticated(res.user);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      btn.disabled = false;
    }
  };

  document.getElementById("google-signin-btn").onclick = async () => {
    const gBtn = document.getElementById("google-signin-btn");
    gBtn.disabled = true;
    try {
      const g = await promptGoogleAccount({ serverFirebaseConfig: serverFbConfig });
      const res = await api("/api/auth/google-login", {
        method: "POST",
        body: JSON.stringify({
          id_token: g.id_token,
          firebase_api_key: g.firebase_api_key,
          email: g.email,
          full_name: g.full_name,
          google_uid: g.google_uid,
        }),
      });
      if (res.needs_signup) {
        toast("No account found for this Google email — please choose your role to Sign Up.", "info");
        onOpenSignup(res);
        return;
      }
      setToken(res.access_token);
      toast(`Welcome, ${res.user.full_name}`, "success");
      await onAuthenticated(res.user);
    } catch (err) {
      if (err.message !== "cancelled") toast(err.message, "danger");
    } finally {
      gBtn.disabled = false;
    }
  };
}
