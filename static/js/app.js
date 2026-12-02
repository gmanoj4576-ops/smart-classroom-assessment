import { api, esc, getToken, setToken, toast } from "./api.js";
import { playStartupIntro } from "./intro.js";
import { renderAdminView } from "./views/admin.js";
import { renderLoginView } from "./views/login.js";
import { renderSignupView } from "./views/signup.js";
import { renderStudentView } from "./views/student.js";
import { renderTeacherView } from "./views/teacher.js";

const appRoot = document.getElementById("app");
const params = new URLSearchParams(window.location.search);
let pendingJoinCode = params.get("join") || "";
let introPlayedThisLoad = false;

function roleDisplayLabel(role) {
  if (role === "admin_teacher") return "Admin Teacher";
  if (role === "teacher") return "Teacher";
  return "Student";
}

async function renderAuthenticatedShell(user) {
  appRoot.innerHTML = `
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark">AA</div>
        <div>
          <div class="brand-title">Aurelia Assess</div>
          <div class="brand-sub">Institutional Online Assessment &amp; Examination Platform</div>
        </div>
      </div>
      <div class="topbar-right">
        <span class="role-pill ${esc(user.role)}">${esc(roleDisplayLabel(user.role))}</span>
        <span style="font-size:0.84rem;color:#cbd5e1;">${esc(user.email)}</span>
        <button type="button" class="btn btn-ghost btn-sm" id="logout-btn">Sign Out</button>
      </div>
    </header>
    <main id="role-view-container" style="flex:1;display:flex;flex-direction:column;"></main>
  `;

  document.getElementById("logout-btn").onclick = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (_) {}
    setToken("");
    document.body.classList.remove("high-contrast");
    toast("Signed out — select your role on the login screen to sign back in", "info");
    showLoginScreen();
  };

  const container = document.getElementById("role-view-container");
  if (user.role === "admin_teacher") {
    await renderAdminView(container, user);
  } else if (user.role === "teacher") {
    await renderTeacherView(container, user);
  } else if (user.role === "student") {
    await renderStudentView(container, user, {
      pendingJoinCode,
      clearPendingJoinCode: () => {
        pendingJoinCode = "";
        if (window.location.search.includes("join=")) {
          window.history.replaceState({}, "", "/");
        }
      },
    });
  }
}

async function showSignupScreen(prefill = null) {
  await renderSignupView(appRoot, {
    prefill,
    onBackToLogin: () => showLoginScreen(),
    onAuthenticated: async (user) => {
      await renderAuthenticatedShell(user);
    },
  });
}

async function showLoginScreen() {
  await renderLoginView(appRoot, {
    pendingJoinCode,
    onAuthenticated: async (user) => {
      await renderAuthenticatedShell(user);
    },
    onOpenSignup: (prefill) => showSignupScreen(prefill),
    onReplayIntro: async () => {
      await playStartupIntro(3800);
    },
  });
}

async function bootstrap() {
  if (!introPlayedThisLoad) {
    introPlayedThisLoad = true;
    await playStartupIntro(3400);
  }

  if (getToken()) {
    try {
      const me = await api("/api/auth/me");
      await renderAuthenticatedShell(me.user);
      return;
    } catch (_) {
      setToken("");
    }
  }
  await showLoginScreen();
}

bootstrap();
