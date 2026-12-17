import { html, useEffect, useMemo, useRef, useState } from "../lib.js";
import { api } from "../api.js";
import { formatBytes, formatDuration } from "../format.js";
import { CHANNEL_MODES, DEFAULT_JOB, MEDIA_ACCEPT } from "../options.js";
import { Segmented } from "./Segmented.js";
import { CloseIcon, FileIcon } from "./icons.js";

// Steps: pick a file -> upload (progress) -> choose options -> Add to queue.
export function NewJobDialog({ open, file, onFile, onClose, onStarted }) {
  const ref = useRef(null);
  const fileInput = useRef(null);
  const [options, setOptions] = useState(null);
  const [job, setJob] = useState(DEFAULT_JOB);
  const [draft, setDraft] = useState(null);        // project returned by the upload
  const [uploading, setUploading] = useState(null); // 0..1 while uploading
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [track, setTrack] = useState(null);
  const [channel, setChannel] = useState("downmix");
  const set = (key) => (value) => setJob((j) => ({ ...j, [key]: value }));

  useEffect(() => {
    const d = ref.current;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
    if (open && !options) api.options().then(setOptions).catch((e) => setError(e.message));
  }, [open]);

  // Upload as soon as a file is chosen.
  useEffect(() => {
    if (!file || !open) return;
    let cancelled = false;
    discardDraft();
    setError("");
    setUploading(0);
    api.upload(file, (f) => !cancelled && setUploading(f))
      .then((p) => { if (!cancelled) setDraft(p); else api.remove(p.id).catch(() => {}); })
      .catch((e) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setUploading(null));
    return () => { cancelled = true; };
  }, [file, open]);

  const asrModel = options?.asr_models.find((m) => m.id === job.asr_model);
  const mtModels = options?.mt_models ?? [];
  const mtModel = mtModels.find((m) => m.id === job.mt_model);
  const mtInstalled = mtModels.some((m) => m.installed);

  // Keep the source language valid for the chosen model.
  useEffect(() => {
    if (asrModel && !asrModel.languages.some((l) => l.id === job.source_language)) {
      set("source_language")(asrModel.languages[0].id);
    }
  }, [asrModel?.id]);

  // Suggest the track that matches the source language; then a channel mode for it.
  const tracks = draft?.media?.tracks ?? [];
  useEffect(() => {
    if (!draft) return;
    const suggested = draft.suggested?.[job.source_language]
      ?? (tracks.find((t) => t.default) ?? tracks[0])?.index;
    setTrack(suggested);
  }, [draft?.id, job.source_language]);
  const current = tracks.find((t) => t.index === track);
  useEffect(() => {
    if (current) setChannel(current.has_center ? "center" : "downmix");
  }, [current?.index]);

  const channelOptions = useMemo(() => CHANNEL_MODES.map((m) => ({
    ...m,
    disabled: (m.id === "center" && !current?.has_center) || ((m.id === "left" || m.id === "right") && current?.channels < 2),
  })), [current]);
  const targets = (mtModel?.languages ?? []).filter((l) => l.id !== job.source_language);

  function discardDraft() {
    setDraft((d) => { if (d) api.remove(d.id).catch(() => {}); return null; });
  }

  function close() {
    discardDraft();
    setError("");
    onClose();
  }

  async function submit(e) {
    e.preventDefault();
    if (!draft || track == null) return;
    setBusy(true);
    setError("");
    try {
      const p = await api.start(draft.id, { ...job, track_index: track, channel_mode: channel });
      setDraft(null);
      onStarted(p.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const ready = draft && track != null && asrModel?.installed && !busy;

  return html`
    <dialog ref=${ref} class="modal" aria-labelledby="nj-title" onCancel=${(e) => { e.preventDefault(); close(); }}>
      <form onSubmit=${submit}>
        <div class="modal-head">
          <h2 id="nj-title">New job</h2>
          <button type="button" class="btn icon ghost" aria-label="Close" onClick=${close}><${CloseIcon} /></button>
        </div>

        <div class="modal-body">
          <div class="section">
            <input ref=${fileInput} type="file" accept=${MEDIA_ACCEPT} hidden
                   onChange=${(e) => { const f = e.currentTarget.files[0]; e.currentTarget.value = ""; f && onFile(f); }} />
            ${file
              ? html`
                <div class="chip" style="padding:12px 14px">
                  <span class="faint"><${FileIcon} /></span>
                  <span class="grow" style="display:flex;flex-direction:column;gap:4px;min-width:0">
                    <b class="ellipsis">${draft?.name ?? file.name}</b>
                    ${uploading != null
                      ? html`<span class="hint">Uploading ${formatBytes(file.size)} · ${Math.round(uploading * 100)}%</span>
                             <div class="meter wide"><div style=${{ width: `${uploading * 100}%` }}></div></div>`
                      : draft
                        ? html`<span class="hint">${formatBytes(file.size)} · ${formatDuration(draft.media.duration)}
                            ${draft.media.converter ? " · SubberConverter file" : draft.media.has_video ? " · video" : " · audio"}</span>`
                        : html`<span class="hint">${formatBytes(file.size)}</span>`}
                  </span>
                  <button type="button" class="btn" disabled=${uploading != null} onClick=${() => fileInput.current.click()}>Change</button>
                </div>`
              : html`<button type="button" class="btn" onClick=${() => fileInput.current.click()}>Choose a video or audio file</button>`}
          </div>

          <div class="section">
            <span class="label-caps">Speech recognition</span>
            <div class="grid2">
              <label class="field">Model
                <select class="input" value=${job.asr_model} onChange=${(e) => set("asr_model")(e.currentTarget.value)}>
                  ${options?.asr_models.map((m) => html`
                    <option value=${m.id} selected=${m.id === job.asr_model} disabled=${!m.installed}>${m.label}${m.installed ? "" : " (not installed)"}</option>`)}
                </select>
                ${asrModel?.note && html`<span class="hint">${asrModel.note}</span>`}
              </label>
              <label class="field">Source language
                <select class="input" value=${job.source_language} disabled=${(asrModel?.languages.length ?? 0) < 2}
                        onChange=${(e) => set("source_language")(e.currentTarget.value)}>
                  ${asrModel?.languages.map((l) => html`<option value=${l.id} selected=${l.id === job.source_language}>${l.label}</option>`)}
                </select>
                <span class="hint">${job.source_language === "auto"
                  ? "Detected once from the speech; the whole file is transcribed in that language."
                  : asrModel?.multilingual ? "This model handles many languages." : "This model only supports this language."}</span>
              </label>
            </div>
            <label class="check">
              <input type="checkbox" checked=${job.vocal_separation} disabled=${!options?.vocal_separation}
                     onChange=${(e) => set("vocal_separation")(e.currentTarget.checked)} />
              <span class="text">
                <span>Vocal separation</span>
                <span class="hint">${options?.vocal_separation
                  ? "Removes music and effects before recognition. Slower; helps in music-heavy scenes."
                  : "Not available yet."}</span>
              </span>
            </label>
          </div>

          ${draft && html`
            <div class="section">
              <span class="label-caps">Audio</span>
              ${tracks.length > 1 && job.source_language === "auto" && html`
                <div class="banner" role="note">This file has ${tracks.length} audio tracks. Auto-detect uses the track
                  you pick here, so check that it is the one in the language you want (films often default to a dub).</div>`}
              ${tracks.length > 1 && html`
                <fieldset class="tracks">
                  <legend class="field">Audio track</legend>
                  ${tracks.map((t) => html`
                    <label class=${"track" + (t.index === track ? " on" : "")}>
                      <input type="radio" name="track" checked=${t.index === track} onChange=${() => setTrack(t.index)} />
                      <span class="grow"><b>#${t.index} ${t.title || languageName(t.language)}</b>
                        <span class="muted"> · ${t.language} · ${t.codec} · ${t.layout || `${t.channels} ch`}${t.default ? " · default" : ""}</span></span>
                      ${t.index === draft.suggested?.[job.source_language] && html`<span class="hint accent">Suggested</span>`}
                    </label>`)}
                </fieldset>`}
              ${draft.media.ready_audio
                ? html`<p class="hint">Already 16 kHz mono; used as is.</p>`
                : html`
                  <span id="nj-channel" class="field">Channel</span>
                  <${Segmented} labelId="nj-channel" value=${channel} options=${channelOptions} onChange=${setChannel} />
                  <span class="hint">${CHANNEL_MODES.find((m) => m.id === channel)?.hint}</span>`}
            </div>`}

          <div class="section">
            <span class="label-caps">Translation</span>
            <${Segmented} label="Translation" value=${job.translate ? "on" : "off"}
              options=${[{ id: "off", label: "No translation" }, { id: "on", label: "Translate", disabled: !mtInstalled }]}
              onChange=${(v) => set("translate")(v === "on")} />
            ${!mtInstalled && html`<span class="hint">No translation model is installed yet. Subtitles are made in the source language; translation comes in a later step.</span>`}
            ${job.translate && html`
              <div class="grid2">
                <label class="field">Model
                  <select class="input" value=${job.mt_model} onChange=${(e) => set("mt_model")(e.currentTarget.value)}>
                    ${mtModels.map((m) => html`<option value=${m.id} selected=${m.id === job.mt_model} disabled=${!m.installed}>${m.label}</option>`)}
                  </select>
                </label>
                <label class="field">Target language
                  <select class="input" value=${job.target_language} onChange=${(e) => set("target_language")(e.currentTarget.value)}>
                    ${targets.map((l) => html`<option value=${l.id} selected=${l.id === job.target_language}>${l.label}</option>`)}
                  </select>
                </label>
              </div>`}
          </div>

          ${error && html`<div class="banner error" role="alert">${error}</div>`}
        </div>

        <div class="modal-foot">
          <span class="grow"></span>
          <button type="button" class="btn" onClick=${close}>Cancel</button>
          <button type="submit" class="btn primary" disabled=${!ready}>${busy ? "Adding…" : "Add to queue"}</button>
        </div>
      </form>
    </dialog>`;
}

const NAMES = { jpn: "Japanese", ja: "Japanese", eng: "English", en: "English", und: "Unknown language" };
function languageName(code) {
  return NAMES[code] ?? code;
}
