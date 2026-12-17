import { html, useEffect, useState } from "../lib.js";
import { api } from "../api.js";
import { LogoIcon, PlusIcon } from "./icons.js";

const POLL_MS = 3000;

export function TopBar({ onNewJob, onTranslate }) {
  const [sys, setSys] = useState(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const s = await api.system();
        if (alive) { setSys(s); setOffline(false); }
      } catch {
        if (alive) setOffline(true);
      }
    };
    tick();
    const id = setInterval(tick, POLL_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const gpu = sys?.gpu;
  const pct = gpu?.available ? Math.round((gpu.vram_used_gb / gpu.vram_total_gb) * 100) : 0;

  return html`
    <header class="topbar">
      <div class="brand"><${LogoIcon} /> Subber</div>
      <div class="chip">
        <span class="muted">Queue</span>
        <span style="font-weight:600">${queueText(sys?.queue)}</span>
      </div>
      ${offline
        ? html`<div class="chip" role="status"><span class="dot error"></span> Server offline</div>`
        : gpu?.available
          ? html`
            <div class="chip" title=${`torch ${gpu.torch} · CUDA ${gpu.cuda}`}>
              <span class="muted">${shortGpuName(gpu.name)}</span>
              <div class=${"meter" + (pct >= 90 ? " high" : "")} role="img"
                   aria-label=${`VRAM ${gpu.vram_used_gb} of ${gpu.vram_total_gb} GB used`}>
                <div style=${{ width: `${pct}%` }}></div>
              </div>
              <span class="mono">${gpu.vram_used_gb.toFixed(1)} / ${gpu.vram_total_gb.toFixed(0)} GB</span>
            </div>`
          : html`<div class="chip"><span class="muted">GPU</span> …</div>`}
      <button type="button" class="btn" onClick=${onTranslate}>Translate…</button>
      <button type="button" class="btn primary" onClick=${onNewJob}><${PlusIcon} /> New job</button>
    </header>`;
}

function queueText(q) {
  if (!q) return "…";
  const parts = [];
  if (q.running) parts.push("1 running");
  if (q.waiting) parts.push(`${q.waiting} waiting`);
  return parts.join(" · ") || "Idle";
}

function shortGpuName(name = "") {
  return name.replace(/^NVIDIA\s+/, "").replace(/^GeForce\s+/, "");
}
