import { api, esc, getToken, setToken, toast } from "./api.js";
import { runFirebaseRedirectFlow } from "./firebase_auth.js";
import { playStartupIntro } from "./intro.js";
import { renderAdminView } from "./views/admin.js?v=20";
import { renderLoginView } from "./views/login.js?v=20";
import { renderProfileView } from "./views/profile.js?v=20";
import { renderSignupView } from "./views/signup.js?v=20";
import { renderStudentView } from "./views/student.js?v=20";
import { renderTeacherView } from "./views/teacher.js?v=20";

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
  let currentUser = user;
  let currentView = "dashboard";

  if (localStorage.getItem("cr_high_contrast") === "1") {
    document.body.classList.add("high-contrast");
  }
  const savedFontScale = localStorage.getItem("cr_font_scale");
  if (savedFontScale) {
    document.documentElement.style.fontSize = `${savedFontScale}%`;
  }

  appRoot.innerHTML = `
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark">CR</div>
        <div>
          <div class="brand-title">ClassRecap Daily</div>
          <div class="brand-sub">Recap Today's Class with Daily Assessment</div>
        </div>
      </div>
      <div class="topbar-right">
        <span class="role-pill ${esc(currentUser.role)}">${esc(roleDisplayLabel(currentUser.role))}</span>
        <span class="topbar-email" id="topbar-email">${esc(currentUser.email)}</span>
        <button type="button" class="btn btn-outline btn-sm" id="topbar-profile-btn">Profile</button>
        <div class="menu-wrap" id="topbar-menu-wrap">
          <button type="button" class="btn btn-primary btn-sm" id="topbar-menu-btn" aria-haspopup="true" aria-expanded="false">☰ Menu</button>
          <div class="menu-dropdown" id="topbar-menu-dropdown" hidden>
            <div id="portal-menu-items"></div>
            <button type="button" class="menu-item" id="menu-dash">🏠 Dashboard</button>
            <button type="button" class="menu-item" id="menu-profile">👤 My Profile</button>
            <button type="button" class="menu-item" id="menu-contrast">🌓 Toggle High-Contrast</button>
            <div class="menu-sep"></div>
            <button type="button" class="menu-item menu-item-danger" id="menu-logout">🚪 Sign Out</button>
          </div>
        </div>
      </div>
    </header>
    <main id="role-view-container" style="flex:1;display:flex;flex-direction:column;"></main>
  `;

  const performLogout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (_) {}
    setToken("");
    document.body.classList.remove("high-contrast");
    document.documentElement.style.fontSize = "";
    toast("Signed out — select your role on the login screen to sign back in", "info");
    showLoginScreen();
  };

  const container = document.getElementById("role-view-container");
  const portalMenuHost = document.getElementById("portal-menu-items");
  const defaultDashBtn = document.getElementById("menu-dash");

  const setPortalMenu = (items = []) => {
    if (!portalMenuHost) return;
    if (!items.length) {
      portalMenuHost.innerHTML = "";
      if (defaultDashBtn) defaultDashBtn.style.display = "";
      return;
    }
    if (defaultDashBtn) defaultDashBtn.style.display = "none";
    portalMenuHost.innerHTML =
      items
        .map(
          (it, idx) =>
            `<button type="button" class="menu-item ${it.active ? "menu-item-active" : ""}" data-pmenu="${idx}">${esc(it.icon ? `${it.icon} ${it.label}` : it.label)}</button>`
        )
        .join("") + `<div class="menu-sep"></div>`;
    portalMenuHost.querySelectorAll("[data-pmenu]").forEach((btn) => {
      btn.onclick = async () => {
        closeMenu();
        const item = items[Number(btn.dataset.pmenu)];
        if (!item) return;
        if (currentView === "profile") {
          await openDashboard(item.id);
        } else {
          item.onSelect?.();
        }
      };
    });
  };

  const openDashboard = async (initialSection = null) => {
    currentView = "dashboard";
    setPortalMenu([]);
    if (currentUser.role === "admin_teacher") {
      await renderAdminView(container, currentUser, { setPortalMenu, initialSection });
    } else if (currentUser.role === "teacher") {
      await renderTeacherView(container, currentUser, { setPortalMenu, initialSection });
    } else if (currentUser.role === "student") {
      await renderStudentView(container, currentUser, {
        pendingJoinCode,
        clearPendingJoinCode: () => {
          pendingJoinCode = "";
          if (window.location.search.includes("join=")) {
            window.history.replaceState({}, "", "/");
          }
        },
      });
    }
  };

  const openProfile = async () => {
    currentView = "profile";
    await renderProfileView(container, currentUser, {
      onBack: () => openDashboard(),
      onUserUpdated: (updated) => {
        currentUser = updated;
        const emailEl = document.getElementById("topbar-email");
        if (emailEl) emailEl.textContent = updated.email || "";
      },
      onLogout: performLogout,
    });
  };

  const menuBtn = document.getElementById("topbar-menu-btn");
  const dropdown = document.getElementById("topbar-menu-dropdown");
  const closeMenu = () => {
    dropdown.hidden = true;
    menuBtn.setAttribute("aria-expanded", "false");
  };
  menuBtn.onclick = (e) => {
    e.stopPropagation();
    const opening = dropdown.hidden;
    dropdown.hidden = !opening;
    menuBtn.setAttribute("aria-expanded", opening ? "true" : "false");
  };
  document.addEventListener("click", (e) => {
    if (!dropdown.hidden && !e.target.closest("#topbar-menu-wrap")) closeMenu();
  });

  document.getElementById("topbar-profile-btn").onclick = () => {
    closeMenu();
    if (currentView === "profile") openDashboard();
    else openProfile();
  };
  document.getElementById("menu-dash").onclick = () => {
    closeMenu();
    openDashboard();
  };
  document.getElementById("menu-profile").onclick = () => {
    closeMenu();
    openProfile();
  };
  document.getElementById("menu-contrast").onclick = () => {
    closeMenu();
    const next = localStorage.getItem("cr_high_contrast") !== "1";
    localStorage.setItem("cr_high_contrast", next ? "1" : "0");
    document.body.classList.toggle("high-contrast", next);
    toast(next ? "High-contrast enabled" : "High-contrast disabled", "info");
  };
  document.getElementById("menu-logout").onclick = () => {
    closeMenu();
    performLogout();
  };

  await openDashboard();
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

async function handleAndroidGoogleAuthFlow() {
  appRoot.innerHTML = `
    <div style="min-height:100vh;display:grid;place-items:center;padding:1.5rem;background:linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#0f172a 100%);">
      <div class="card" style="width:100%;max-width:400px;text-align:center;padding:2rem;">
        <div class="spinner"></div>
        <h2 style="margin:0.5rem 0 0.25rem;font-size:1.15rem;">Connecting to Google…</h2>
        <p style="margin:0;font-size:0.84rem;color:var(--text-muted);">Please complete Google Sign-In to return to ClassRecap Daily.</p>
      </div>
    </div>
  `;
  try {
    const pub = await api("/api/auth/public-hierarchy");
    const g = await runFirebaseRedirectFlow(pub.firebase_config || null);
    if (!g) return; // Redirecting to Google now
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
      const qs = new URLSearchParams({
        needs_signup: "1",
        email: res.email || g.email || "",
        full_name: res.full_name || g.full_name || "",
        google_uid: res.google_uid || g.google_uid || "",
        id_token: g.id_token || "",
        firebase_api_key: g.firebase_api_key || "",
      });
      window.location.href = `classrecap://auth?${qs.toString()}`;
      return;
    }
    window.location.href = `classrecap://auth?access_token=${encodeURIComponent(res.access_token)}`;
  } catch (err) {
    appRoot.innerHTML = `
      <div style="min-height:100vh;display:grid;place-items:center;padding:1.5rem;background:#0f172a;">
        <div class="card" style="width:100%;max-width:400px;text-align:center;padding:2rem;">
          <h2 style="margin-top:0;">Google Sign-In Issue</h2>
          <p style="font-size:0.86rem;color:var(--danger);">${esc(err.message || "Authentication failed")}</p>
          <a href="classrecap://auth" class="btn btn-primary" style="display:inline-flex;margin-top:0.5rem;">Return to App</a>
        </div>
      </div>
    `;
  }
}

async function bootstrap() {
  if (params.get("app_google_auth") === "1") {
    await handleAndroidGoogleAuthFlow();
    return;
  }

  if (params.get("app_callback") === "1") {
    introPlayedThisLoad = true;
    const appTok = params.get("access_token");
    const needsSignup = params.get("needs_signup") === "1";
    const prefill = needsSignup
      ? {
          email: params.get("email") || "",
          full_name: params.get("full_name") || "",
          google_uid: params.get("google_uid") || "",
          id_token: params.get("id_token") || "",
          firebase_api_key: params.get("firebase_api_key") || "",
        }
      : null;
    window.history.replaceState({}, "", "/");
    if (appTok) {
      setToken(appTok);
    } else if (prefill) {
      await showSignupScreen(prefill);
      return;
    }
  }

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
