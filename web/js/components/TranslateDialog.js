import { html, useEffect, useMemo, useRef, useState } from "../lib.js";
import { api } from "../api.js";
import { DEFAULT_TRANSLATION, HONORIFICS, PROFANITY } from "../options.js";
import { Segmented } from "./Segmented.js";
import { CloseIcon } from "./icons.js";

// Translate one or many finished projects in one go; the model is loaded once for all of them.
export function TranslateDialog({ open, projects, preselect, onClose, onQueued }) {
  const ref = useRef(null);
  const [options, setOptions] = useState(null);
  const [form, setForm] = useState(DEFAULT_TRANSLATION);
  const [selected, setSelected] = useState(new Set());
  const [replace, setReplace] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));

  useEffect(() => {
    const d = ref.current;
    if (open && !d.open) {
      d.showModal();
      setError("");
      setReplace(false);
      setSelected(new Set(preselect?.length ? preselect : []));
      api.options().then((o) => {
        setOptions(o);
        // Prefer an installed model.
        setForm((f) => o.mt_models.some((m) => m.id === f.mt_model && m.installed) ? f
          : { ...f, mt_model: o.mt_models.find((m) => m.installed)?.id ?? f.mt_model });
      }).catch((e) => setError(e.message));
    }
    if (!open && d.open) d.close();
  }, [open]);

  const ready = projects.filter((p) => p.state === "done");
  const model = options?.mt_models.find((m) => m.id === form.mt_model);
  const targets = model?.languages ?? [];
  useEffect(() => {
    if (targets.length && !targets.some((l) => l.id === form.target_language)) set("target_language")(targets[0].id);
  }, [model?.id]);

  const targetName = targets.find((l) => l.id === form.target_language)?.label ?? form.target_language;
  const eligible = (p) => p.language !== form.target_language;
  const chosen = ready.filter((p) => selected.has(p.id) && eligible(p));
  const already = chosen.filter((p) => p.translations?.[form.target_language]?.state === "done");
  const busyOnes = chosen.filter((p) => ["queued", "running"].includes(p.translations?.[form.target_language]?.state));
  const willRun = chosen.length - busyOnes.length - (replace ? 0 : already.length);
  const allChecked = ready.length > 0 && ready.filter(eligible).every((p) => selected.has(p.id));

  function toggle(id) {
    setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  }
  function toggleAll() {
    setSelected(allChecked ? new Set() : new Set(ready.filter(eligible).map((p) => p.id)));
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api.translate({ ...form, projects: chosen.map((p) => p.id), replace });
      onQueued(r);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const honor = HONORIFICS.find((h) => h.id === form.honorifics);
  const prof = PROFANITY.find((h) => h.id === form.profanity);

  return html`
    <dialog ref=${ref} class="modal" aria-labelledby="tr-title" onCancel=${(e) => { e.preventDefault(); onClose(); }}>
      <form onSubmit=${submit}>
        <div class="modal-head">
          <h2 id="tr-title">Translate</h2>
          <button type="button" class="btn icon ghost" aria-label="Close" onClick=${onClose}><${CloseIcon} /></button>
        </div>

        <div class="modal-body">
          <div class="section">
            <div style="display:flex;align-items:center;gap:12px">
              <span class="label-caps grow">Projects</span>
              ${ready.length > 1 && html`<button type="button" class="btn ghost" onClick=${toggleAll}>
                ${allChecked ? "Select none" : "Select all"}</button>`}
            </div>
            ${ready.length === 0
              ? html`<p class="hint">No finished projects yet. Transcribe or import a file first.</p>`
              : html`<div class="picklist" role="group" aria-label="Projects to translate">
                  ${ready.map((p) => {
                    const t = p.translations?.[form.target_language];
                    const same = !eligible(p);
                    return html`
                      <label class=${"pick" + (selected.has(p.id) && !same ? " on" : "")} key=${p.id}>
                        <input type="checkbox" checked=${selected.has(p.id) && !same} disabled=${same}
                               onChange=${() => toggle(p.id)} />
                        <span class="grow" style="min-width:0">
                          <b class="ellipsis" style="display:block">${p.name}</b>
                          <span class="hint">${p.status}</span>
                        </span>
                        ${same ? html`<span class="hint">already ${targetName}</span>`
                          : t?.state === "done" ? html`<span class="tag ok">${form.target_language.toUpperCase()} ✓</span>`
                          : t && ["queued", "running"].includes(t.state) ? html`<span class="tag">${t.state}</span>` : null}
                      </label>`;
                  })}
                </div>`}
          </div>

          <div class="section">
            <span class="label-caps">Translation</span>
            <div class="grid2">
              <label class="field">Model
                <select class="input" value=${form.mt_model} onChange=${(e) => set("mt_model")(e.currentTarget.value)}>
                  ${options?.mt_models.map((m) => html`
                    <option value=${m.id} selected=${m.id === form.mt_model} disabled=${!m.installed}>
                      ${m.label}${m.installed ? "" : " (not installed)"}</option>`)}
                </select>
                ${model?.note && html`<span class="hint">${model.note}</span>`}
              </label>
              <label class="field">Target language
                <select class="input" value=${form.target_language} onChange=${(e) => set("target_language")(e.currentTarget.value)}>
                  ${targets.map((l) => html`<option value=${l.id} selected=${l.id === form.target_language}>${l.label}</option>`)}
                </select>
              </label>
            </div>

            <span id="tr-honor" class="field">Japanese honorifics</span>
            <${Segmented} labelId="tr-honor" value=${form.honorifics} options=${HONORIFICS} onChange=${set("honorifics")} />
            <span class="hint">${honor?.hint}</span>

            <span id="tr-prof" class="field">Profanity</span>
            <${Segmented} labelId="tr-prof" value=${form.profanity} options=${PROFANITY} onChange=${set("profanity")} />
            <span class="hint">${prof?.hint}</span>

            <label class="check">
              <input type="checkbox" checked=${form.condense} onChange=${(e) => set("condense")(e.currentTarget.checked)} />
              <span class="text">
                <span>Condense long lines</span>
                <span class="hint">Shorten translations that would be too long to read in the time the line is shown.</span>
              </span>
            </label>

            <label class="field">Style note (optional)
              <textarea class="input" rows="2" maxlength="500" placeholder="e.g. casual Jakarta slang between the friends"
                        value=${form.style_note} onInput=${(e) => set("style_note")(e.currentTarget.value)}></textarea>
            </label>
          </div>

          ${already.length > 0 && html`
            <label class="check">
              <input type="checkbox" checked=${replace} onChange=${(e) => setReplace(e.currentTarget.checked)} />
              <span class="text">
                <span>Translate again</span>
                <span class="hint">${already.length} selected ${already.length === 1 ? "project already has" : "projects already have"}
                  a ${targetName} translation. Without this, ${already.length === 1 ? "it is" : "they are"} skipped.</span>
              </span>
            </label>`}

          ${error && html`<div class="banner error" role="alert">${error}</div>`}
        </div>

        <div class="modal-foot">
          <span class="hint grow">${willRun > 0 ? `${willRun} ${willRun === 1 ? "project" : "projects"} → ${targetName}` : ""}</span>
          <button type="button" class="btn" onClick=${onClose}>Cancel</button>
          <button type="submit" class="btn primary" disabled=${busy || willRun <= 0 || !model?.installed}>
            ${busy ? "Adding…" : "Add to queue"}</button>
        </div>
      </form>
    </dialog>`;
}
