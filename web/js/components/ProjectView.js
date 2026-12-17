import { html, useEffect, useState } from "../lib.js";
import { api } from "../api.js";
import { formatDuration } from "../format.js";

const STAGES = { extract: "Extract audio", vad: "Find speech", asr: "Transcribe" };

// Read-only project view; the full editor comes in a later step.
export function ProjectView({ id, summary, onDeleted }) {
  const [project, setProject] = useState(null);
  const [error, setError] = useState("");

  // Reload when the project changes state (e.g. a job finishes).
  useEffect(() => {
    setError("");
    api.project(id).then(setProject).catch((e) => setError(e.message));
  }, [id, summary?.state]);

  if (error) return html`<div class="banner error">${error}</div>`;
  if (!project) return html`<p class="muted">Loading…</p>`;

  const state = summary?.state ?? project.state;
  const lines = project.lines ?? [];
  const o = project.options ?? {};

  async function remove() {
    if (!confirm(`Delete "${project.name}" and its subtitles?`)) return;
    try { await api.remove(id); onDeleted(id); } catch (e) { setError(e.message); }
  }

  return html`
    <div class="project-head">
      <div class="grow" style="min-width:0;display:flex;flex-direction:column;gap:6px">
        <h1 class="title ellipsis">${project.name}</h1>
        <div class="facts">
          ${project.media?.duration != null && html`<span>${formatDuration(project.media.duration)}</span>`}
          ${o.asr_model && html`<span>ASR: ${o.asr_model}</span>`}
          ${project.language && html`<span>Language: ${project.language}</span>`}
          ${o.channel_mode && html`<span>Channel: ${o.channel_mode}</span>`}
        </div>
      </div>
      <div class="actions">
        ${state === "done" && lines.length > 0 && html`
          <a class="btn primary" href=${api.exportUrl(id, "srt")} download="">Download SRT</a>
          <a class="btn" href=${api.exportUrl(id, "vtt")} download="">VTT</a>`}
        ${state !== "running" && html`<button type="button" class="btn ghost" onClick=${remove}>Delete</button>`}
      </div>
    </div>

    ${(state === "queued" || state === "running") && html`
      <section class="panel" aria-live="polite">
        <div class="stages">
          ${Object.entries(STAGES).map(([key, label]) => html`
            <span class=${"stage " + stageClass(key, summary?.stage, state)}>${label}</span>`)}
        </div>
        <div class="meter wide" role="progressbar" aria-valuemin="0" aria-valuemax="100"
             aria-valuenow=${Math.round((summary?.progress ?? 0) * 100)}>
          <div style=${{ width: `${(summary?.progress ?? 0) * 100}%` }}></div>
        </div>
        <span class="muted">${summary?.status ?? project.status}</span>
      </section>`}

    ${state === "error" && html`<div class="banner error" role="alert">${project.error || project.status}</div>`}

    ${state === "done" && lines.length === 0 && html`
      <div class="banner" role="status">No speech was found in this audio. Check the audio track and channel
        (e.g. try Downmix instead of Center), then start a new job.</div>`}

    ${state === "done" && lines.length > 0 && html`
      <section class="panel table-wrap" aria-label="Subtitle lines">
        <table class="lines">
          <thead><tr><th scope="col">#</th><th scope="col">Start</th><th scope="col">End</th><th scope="col">Text</th></tr></thead>
          <tbody>
            ${lines.map((ln, i) => html`
              <tr key=${i}>
                <td class="mono faint">${i + 1}</td>
                <td class="mono">${clock(ln.start)}</td>
                <td class="mono">${clock(ln.end)}</td>
                <td class=${project.language === "ja" ? "jp" : ""}>${ln.src}</td>
              </tr>`)}
          </tbody>
        </table>
      </section>
      <p class="faint" style="margin:0">${lines.length} lines. The full editor (waveform, timing, translation) comes in a later step.</p>`}`;
}

function stageClass(key, current, state) {
  if (state === "queued") return "";
  const order = Object.keys(STAGES);
  const i = order.indexOf(key), c = order.indexOf(current);
  return i < c ? "done" : i === c ? "active" : "";
}

function clock(sec) {
  const ms = Math.round(sec * 1000);
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000), s = Math.floor((ms % 60000) / 1000);
  const pad = (x, n = 2) => String(x).padStart(n, "0");
  return `${h ? pad(h) + ":" : ""}${pad(m)}:${pad(s)}.${pad(ms % 1000, 3)}`;
}
