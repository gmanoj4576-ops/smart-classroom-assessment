/**
 * Animated Startup Video Splash Sequence.
 * Plays a 60fps HTML5 Canvas motion-graphics video on app startup and smoothly
 * transitions to the Login screen once complete (or immediately if skipped).
 */

export function playStartupIntro(durationMs = 3800) {
  return new Promise((resolve) => {
    const existing = document.getElementById("startup-intro-overlay");
    if (existing) existing.remove();

    const overlay = document.createElement("div");
    overlay.id = "startup-intro-overlay";
    overlay.className = "intro-overlay";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-label", "Aurelia Assess Startup Intro Animation");

    overlay.innerHTML = `
      <canvas id="intro-motion-canvas" class="intro-canvas" aria-hidden="true"></canvas>
      <div class="intro-hud">
        <span class="intro-badge">Institutional Assessment Engine</span>
        <h1 class="intro-title">Aurelia Assess</h1>
        <p class="intro-subtitle">Initializing Proctored Exam Portal, QR Access &amp; WhatsApp Sync…</p>
        <div class="intro-progress-wrap" aria-hidden="true">
          <div id="intro-progress-bar" class="intro-progress-bar"></div>
        </div>
      </div>
      <div class="intro-controls">
        <button type="button" id="skip-intro-btn" class="btn btn-ghost btn-sm">Skip Intro →</button>
      </div>
    `;

    document.body.appendChild(overlay);

    const canvas = document.getElementById("intro-motion-canvas");
    const ctx = canvas.getContext("2d");
    const progressBar = document.getElementById("intro-progress-bar");
    let animFrameId = null;
    let finished = false;
    const startTime = performance.now();

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = window.innerWidth * dpr;
      canvas.height = window.innerHeight * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    const particles = Array.from({ length: 42 }, (_, i) => ({
      angle: (i / 42) * Math.PI * 2,
      radius: 90 + (i % 6) * 46,
      speed: 0.004 + (i % 5) * 0.0018,
      size: 2 + (i % 3) * 1.4,
      hue: i % 2 === 0 ? "96, 165, 250" : "52, 211, 153",
    }));

    const finish = () => {
      if (finished) return;
      finished = true;
      if (animFrameId) cancelAnimationFrame(animFrameId);
      window.removeEventListener("resize", resize);
      overlay.classList.add("fade-out");
      setTimeout(() => {
        overlay.remove();
        resolve();
      }, 620);
    };

    document.getElementById("skip-intro-btn").onclick = finish;

    const tick = (now) => {
      if (finished) return;
      const elapsed = now - startTime;
      const pct = Math.min(1, elapsed / durationMs);
      progressBar.style.width = `${Math.round(pct * 100)}%`;

      const w = window.innerWidth;
      const h = window.innerHeight;
      const cx = w / 2;
      const cy = h / 2 - 20;

      ctx.clearRect(0, 0, w, h);

      // Subtle glowing orbital rings (video-like motion graphics)
      for (let ring = 1; ring <= 3; ring++) {
        const r = 115 + ring * 68 + Math.sin(elapsed * 0.002 + ring) * 8;
        ctx.beginPath();
        ctx.arc(cx, cy, r, pct * ring * 2, pct * ring * 2 + Math.PI * 1.45);
        ctx.strokeStyle = ring === 2 ? "rgba(16, 185, 129, 0.24)" : "rgba(59, 130, 246, 0.24)";
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // Orbiting particles and connecting telemetry vectors
      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        p.angle += p.speed;
        const px = cx + Math.cos(p.angle) * (p.radius + pct * 35);
        const py = cy + Math.sin(p.angle) * (p.radius * 0.62 + pct * 20);
        ctx.beginPath();
        ctx.arc(px, py, p.size, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${p.hue}, ${0.35 + 0.45 * Math.sin(elapsed * 0.004 + i)})`;
        ctx.fill();
      }

      if (pct >= 1) {
        finish();
        return;
      }
      animFrameId = requestAnimationFrame(tick);
    };

    animFrameId = requestAnimationFrame(tick);
  });
}
