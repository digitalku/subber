import { html, useEffect, useRef, useState } from "../lib.js";
import { formatBytes } from "../format.js";
import {
  ASR_MODELS, CHANNEL_MODES, DEFAULT_JOB, MEDIA_ACCEPT, MT_MODELS, TARGET_LANGUAGES,
} from "../options.js";
import { Segmented } from "./Segmented.js";
import { CloseIcon, FileIcon, WarnIcon } from "./icons.js";

export function NewJobDialog({ open, file, onFile, onClose }) {
  const ref = useRef(null);
  const fileInput = useRef(null);
  const [job, setJob] = useState(DEFAULT_JOB);
  const set = (key) => (value) => setJob((j) => ({ ...j, [key]: value }));

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  const channelHint = CHANNEL_MODES.find((m) => m.id === job.channelMode)?.hint;

  return html`
    <dialog ref=${ref} class="modal" aria-labelledby="nj-title" onClose=${onClose}>
      <form method="dialog" onSubmit=${(e) => e.preventDefault()}>
        <div class="modal-head">
          <h2 id="nj-title">New job</h2>
          <button type="button" class="btn icon ghost" aria-label="Close" onClick=${onClose}><${CloseIcon} /></button>
        </div>

        <div class="modal-body">
          <div class="section">
            <input ref=${fileInput} type="file" accept=${MEDIA_ACCEPT} hidden
                   onChange=${(e) => e.currentTarget.files[0] && onFile(e.currentTarget.files[0])} />
            ${file
              ? html`
                <div class="chip" style="padding:12px 14px">
                  <span class="faint"><${FileIcon} /></span>
                  <span class="grow" style="display:flex;flex-direction:column;gap:2px;min-width:0">
                    <b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${file.name}</b>
                    <span class="hint">${formatBytes(file.size)} · audio tracks are listed once the file is uploaded</span>
                  </span>
                  <button type="button" class="btn" onClick=${() => fileInput.current.click()}>Change</button>
                </div>`
              : html`<button type="button" class="btn" onClick=${() => fileInput.current.click()}>Choose a video or audio file</button>`}
          </div>

          <div class="section">
            <span id="nj-channel" class="field">Channel</span>
            <${Segmented} labelId="nj-channel" value=${job.channelMode} options=${CHANNEL_MODES} onChange=${set("channelMode")} />
            <span class="hint">${channelHint} Center is used automatically only for 5.1/7.1 tracks.</span>
          </div>

          <div class="section">
            <span class="label-caps">Speech recognition</span>
            <label class="field">Model
              <select class="input" value=${job.asrModel} onChange=${(e) => set("asrModel")(e.currentTarget.value)}>
                ${ASR_MODELS.map((m) => html`<option value=${m.id}>${m.label}</option>`)}
              </select>
            </label>
            <label class="check">
              <input type="checkbox" checked=${job.vocalSeparation}
                     onChange=${(e) => set("vocalSeparation")(e.currentTarget.checked)} />
              <span class="text">
                <span>Vocal separation</span>
                <span class="hint">Removes music and effects before recognition. Slower; helps in music-heavy scenes.</span>
              </span>
            </label>
          </div>

          <div class="section">
            <span class="label-caps">Translation</span>
            <${Segmented} label="Translation" value=${job.translate ? "on" : "off"}
              options=${[{ id: "off", label: "Japanese only" }, { id: "on", label: "Translate" }]}
              onChange=${(v) => set("translate")(v === "on")} />
            ${job.translate && html`
              <div class="grid2">
                <label class="field">Target language
                  <select class="input" value=${job.targetLanguage} onChange=${(e) => set("targetLanguage")(e.currentTarget.value)}>
                    ${TARGET_LANGUAGES.map((l) => html`<option value=${l.id}>${l.label}</option>`)}
                  </select>
                </label>
                <label class="field">Model
                  <select class="input" value=${job.mtModel} onChange=${(e) => set("mtModel")(e.currentTarget.value)}>
                    ${MT_MODELS.map((m) => html`<option value=${m.id}>${m.label}</option>`)}
                  </select>
                </label>
              </div>
              <div class="grid2">
                <div class="field">
                  <span id="nj-hon">Honorifics</span>
                  <${Segmented} labelId="nj-hon" value=${job.honorifics} onChange=${set("honorifics")}
                    options=${[{ id: "localize", label: "Localize" }, { id: "keep", label: "Keep (fansub)" }]} />
                  <span class="hint">${job.honorifics === "localize" ? "Tanaka-san → Pak Tanaka" : "Tanaka-san stays Tanaka-san"}</span>
                </div>
                <div class="field">
                  <span id="nj-prof">Profanity</span>
                  <${Segmented} labelId="nj-prof" value=${job.profanity} onChange=${set("profanity")}
                    options=${[{ id: "keep", label: "Keep" }, { id: "soften", label: "Soften" }]} />
                  <span class="hint">${job.profanity === "keep" ? "Rough speech stays rough" : "Rough speech is toned down"}</span>
                </div>
              </div>
              <label class="check">
                <input type="checkbox" checked=${job.condense} onChange=${(e) => set("condense")(e.currentTarget.checked)} />
                <span class="text">
                  <span>Condense long lines</span>
                  <span class="hint">Shorten only lines that exceed the reading-speed limit.</span>
                </span>
              </label>
              <label class="field">Style note <span class="hint">(optional)</span>
                <textarea class="input" rows="2" placeholder="e.g. casual Jakarta slang, gue/lo between friends"
                          value=${job.styleNote} onInput=${(e) => set("styleNote")(e.currentTarget.value)}></textarea>
              </label>`}
          </div>

          <div class="banner" role="note">
            <${WarnIcon} />
            <span>Preview build: the job queue is the next step, so jobs can't be started yet.</span>
          </div>
        </div>

        <div class="modal-foot">
          <span class="grow"></span>
          <button type="button" class="btn" onClick=${onClose}>Cancel</button>
          <button type="submit" class="btn primary" disabled>Add to queue</button>
        </div>
      </form>
    </dialog>`;
}
