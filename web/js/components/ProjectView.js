import { html, useEffect, useState } from "../lib.js";
import { api } from "../api.js";
import { formatDuration } from "../format.js";

const STAGES = { extract: "Extract audio", vad: "Find speech", asr: "Transcribe" };

// Read-only project view with translations; the full editor comes in a later step.
export function ProjectView({ id, summary, onDeleted, onTranslate }) {
  const [project, setProject] = useState(null);
  const [error, setError] = useState("");
  const [lang, setLang] = useState("");

  const trKey = JSON.stringify(Object.entries(summary?.translations ?? {}).map(([k, v]) => [k, v.state]));
  // Reload when the project or one of its translations changes state.
  useEffect(() => {
    setError("");
    api.project(id).then(setProject).catch((e) => setError(e.message));
  }, [id, summary?.state, trKey]);

  const translations = summary?.translations ?? project?.translations ?? {};
  const langs = Object.keys(translations);
  useEffect(() => {
    if (!langs.includes(lang)) setLang(langs.find((l) => translations[l].state === "done") ?? langs[0] ?? "");
  }, [trKey]);

  if (error) return html`<div class="banner error">${error}</div>`;
  if (!project) return html`<p class="muted">Loading…</p>`;

  const state = summary?.state ?? project.state;
  const lines = project.lines ?? [];
  const o = project.options ?? {};
  const t = lang ? translations[lang] : null;
  const tr = lang ? project.tr?.[lang] ?? [] : [];
  const trDone = t?.state === "done";
  const busy = state === "running" || Object.values(translations).some((x) => x.state === "running");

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
          ${project.kind === "subtitle" && html`<span>Imported subtitles (${project.encoding})</span>`}
          ${o.asr_model && html`<span>ASR: ${o.asr_model}</span>`}
          ${project.language && html`<span>Language: ${project.language}</span>`}
          ${o.channel_mode && html`<span>Channel: ${o.channel_mode}</span>`}
        </div>
      </div>
      <div class="actions">
        ${state === "done" && lines.length > 0 && html`
          <button type="button" class="btn" onClick=${() => onTranslate(id)}>Translate…</button>
          <a class="btn primary" href=${api.exportUrl(id, "srt")} download="">Download SRT</a>
          <a class="btn" href=${api.exportUrl(id, "vtt")} download="">VTT</a>`}
        ${!busy && html`<button type="button" class="btn ghost" onClick=${remove}>Delete</button>`}
      </div>
    </div>

    ${(state === "queued" || state === "running") && html`
      <section class="panel" aria-live="polite">
        <div class="stages">
          ${Object.entries(STAGES).map(([key, label]) => html`
            <span class=${"stage " + stageClass(key, summary?.stage, state)}>${label}</span>`)}
        </div>
        <${Progress} value=${summary?.progress} />
        <span class="muted">${summary?.status ?? project.status}</span>
      </section>`}

    ${state === "error" && html`<div class="banner error" role="alert">${project.error || project.status}</div>`}

    ${state === "done" && lines.length === 0 && html`
      <div class="banner" role="status">No speech was found in this audio. Check the audio track and channel
        (e.g. try Downmix instead of Center), then start a new job.</div>`}

    ${langs.length > 0 && html`
      <section class="panel tr-panel" aria-label="Translations">
        <div class="tr-tabs" role="tablist" aria-label="Translation language">
          ${langs.map((l) => html`
            <button type="button" role="tab" aria-selected=${l === lang} class=${"tr-tab" + (l === lang ? " on" : "")}
                    onClick=${() => setLang(l)}>
              ${l.toUpperCase()} <span class=${"dot " + translations[l].state}></span>
            </button>`)}
          <span class="grow"></span>
          ${trDone && html`
            <a class="btn primary" href=${api.exportUrl(id, "srt", "tr", lang)} download="">Download ${lang.toUpperCase()} SRT</a>
            <a class="btn" href=${api.exportUrl(id, "srt", "both", lang)} download="">Bilingual SRT</a>
            <a class="btn" href=${api.exportUrl(id, "vtt", "tr", lang)} download="">VTT</a>`}
        </div>
        ${t && t.state !== "done" && html`
          ${["queued", "running"].includes(t.state) && html`<${Progress} value=${t.progress} />`}
          <span class=${t.state === "error" ? "banner error" : "muted"}>${t.status}</span>`}
        ${trDone && t.status && html`<span class="muted">${t.status}</span>`}
      </section>`}

    ${state === "done" && lines.length > 0 && html`
      <section class="panel table-wrap" aria-label="Subtitle lines">
        <table class="lines">
          <thead><tr>
            <th scope="col">#</th><th scope="col">Start</th><th scope="col">End</th>
            <th scope="col">Text</th>${lang && tr.length > 0 && html`<th scope="col">${lang.toUpperCase()}</th>`}
          </tr></thead>
          <tbody>
            ${lines.map((ln, i) => html`
              <tr key=${i}>
                <td class="mono faint">${i + 1}</td>
                <td class="mono">${clock(ln.start)}</td>
                <td class="mono">${clock(ln.end)}</td>
                <td class=${"text" + (project.language === "ja" ? " jp" : "") + (ln.italic ? " italic" : "")}>${ln.src}</td>
                ${lang && tr.length > 0 && html`<td class=${"text" + (ln.italic ? " italic" : "")}>${tr[i] ?? html`<span class="faint">…</span>`}</td>`}
              </tr>`)}
          </tbody>
        </table>
      </section>
      <p class="faint" style="margin:0">${lines.length} lines. The full editor (waveform, timing, editing) comes in a later step.</p>`}`;
}

function Progress({ value }) {
  const pct = Math.round((value ?? 0) * 100);
  return html`
    <div class="meter wide" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow=${pct}>
      <div style=${{ width: `${pct}%` }}></div>
    </div>`;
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
