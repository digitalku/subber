import { html } from "../lib.js";

// Segmented control (radio group). options: [{id, label, disabled?}]
export function Segmented({ label, labelId, value, options, onChange }) {
  const onKeyDown = (e) => {
    const enabled = options.filter((o) => !o.disabled);
    const i = enabled.findIndex((o) => o.id === value);
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!step || i < 0) return;
    e.preventDefault();
    const next = enabled[(i + step + enabled.length) % enabled.length];
    onChange(next.id);
    e.currentTarget.querySelector(`[data-id="${next.id}"]`)?.focus();
  };
  return html`
    <div class="segmented" role="radiogroup" aria-label=${labelId ? undefined : label}
         aria-labelledby=${labelId} onKeyDown=${onKeyDown}>
      ${options.map((o) => html`
        <button type="button" role="radio" key=${o.id} data-id=${o.id}
                aria-checked=${String(o.id === value)} tabindex=${o.id === value ? 0 : -1}
                disabled=${o.disabled} onClick=${() => onChange(o.id)}>${o.label}</button>`)}
    </div>`;
}
