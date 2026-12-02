/**
 * Client-side Anti-Cheating & Device Lockdown Engine.
 * Detects tab switches, window blur, fullscreen exits, clipboard copy/cut/paste,
 * right-click context menu, restricted shortcuts, and DevTools heuristics.
 */

import { isSebSimulated } from "./api.js";

export function detectDeviceEnvironment() {
  const ua = navigator.userAgent || "";
  let browser = "Other";
  if (ua.includes("SafeExamBrowser") || ua.includes("SEB")) browser = "SafeExamBrowser";
  else if (ua.includes("Edg/")) browser = "Edge";
  else if (ua.includes("Chrome/")) browser = "Chrome";
  else if (ua.includes("Firefox/")) browser = "Firefox";
  else if (ua.includes("Safari/")) browser = "Safari";

  const isSeb = browser === "SafeExamBrowser" || isSebSimulated();
  return {
    browser,
    isSeb,
    fullscreenSupported: Boolean(document.documentElement.requestFullscreen),
    isOnline: navigator.onLine,
    userAgent: ua,
  };
}

export function createProctorMonitor({
  requireFullscreen,
  blockClipboardShortcuts,
  onViolation,
}) {
  let active = true;
  let lastEventAt = 0;
  let devtoolsBaseline = Math.abs(window.outerWidth - window.innerWidth) > 180;

  const emit = (eventType, metadata = {}) => {
    if (!active) return;
    const now = Date.now();
    // Debounce rapid duplicate blur+visibility events within 900ms
    if (now - lastEventAt < 900) return;
    lastEventAt = now;
    onViolation(eventType, {
      ...metadata,
      timestamp: new Date().toISOString(),
    });
  };

  const onVisibilityChange = () => {
    if (document.hidden) emit("tab_switch", { visibilityState: document.visibilityState });
  };

  const onWindowBlur = () => {
    emit("window_blur", { hasFocus: document.hasFocus() });
  };

  const onFullscreenChange = () => {
    if (requireFullscreen && !document.fullscreenElement) {
      emit("fullscreen_exit", { fullscreen: false });
    }
  };

  const onClipboard = (e) => {
    if (!blockClipboardShortcuts) return;
    e.preventDefault();
    emit("copy_cut_paste", { action: e.type });
  };

  const onContextMenu = (e) => {
    if (!blockClipboardShortcuts) return;
    e.preventDefault();
    emit("context_menu", { target: e.target?.tagName || "" });
  };

  const onKeyDown = (e) => {
    if (!blockClipboardShortcuts) return;
    const key = (e.key || "").toLowerCase();
    const mod = e.ctrlKey || e.metaKey;
    const isDevToolsShortcut =
      key === "f12" ||
      (mod && e.shiftKey && ["i", "j", "c"].includes(key));
    const isRestricted =
      key === "printscreen" ||
      (mod && ["c", "v", "x", "p", "s", "u"].includes(key));

    if (isDevToolsShortcut) {
      e.preventDefault();
      emit("devtools_attempt", { key: e.key });
    } else if (isRestricted) {
      e.preventDefault();
      emit("restricted_shortcut", { key: e.key, ctrlOrMeta: mod });
    }
  };

  const onResize = () => {
    const docked =
      window.outerWidth - window.innerWidth > 180 ||
      window.outerHeight - window.innerHeight > 220;
    if (docked && !devtoolsBaseline) {
      devtoolsBaseline = true;
      emit("devtools_attempt", { reason: "viewport_dock_delta" });
    } else if (!docked) {
      devtoolsBaseline = false;
    }
  };

  document.addEventListener("visibilitychange", onVisibilityChange);
  window.addEventListener("blur", onWindowBlur);
  document.addEventListener("fullscreenchange", onFullscreenChange);
  document.addEventListener("copy", onClipboard);
  document.addEventListener("cut", onClipboard);
  document.addEventListener("paste", onClipboard);
  document.addEventListener("contextmenu", onContextMenu);
  window.addEventListener("keydown", onKeyDown);
  window.addEventListener("resize", onResize);

  return {
    stop() {
      active = false;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("blur", onWindowBlur);
      document.removeEventListener("fullscreenchange", onFullscreenChange);
      document.removeEventListener("copy", onClipboard);
      document.removeEventListener("cut", onClipboard);
      document.removeEventListener("paste", onClipboard);
      document.removeEventListener("contextmenu", onContextMenu);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", onResize);
    },
    triggerTestViolation(type = "tab_switch") {
      lastEventAt = 0;
      emit(type, { simulated: true });
    },
  };
}
