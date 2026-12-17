import { html } from "../lib.js";

const svg = (body, size = 18, strokeWidth = 2) => html`
  <svg width=${size} height=${size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
       stroke-width=${strokeWidth} stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

export const LogoIcon = () => html`
  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="2"
       stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <rect x="3" y="5" width="18" height="14" rx="2"></rect><path d="M7 13h4M13 13h4M7 16h7"></path>
  </svg>`;

export const PlusIcon = () => svg(html`<path d="M12 5v14M5 12h14"></path>`, 16, 2.4);
export const CloseIcon = () => svg(html`<path d="M6 6l12 12M18 6L6 18"></path>`);
export const UploadIcon = () => svg(html`<path d="M12 16V4M7 9l5-5 5 5"></path><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"></path>`, 40, 1.6);
export const FileIcon = () => svg(html`<rect x="2" y="5" width="20" height="14" rx="2"></rect><path d="M10 9l5 3-5 3z"></path>`, 22);
export const WarnIcon = () => svg(html`<path d="M12 9v4M12 17h.01"></path><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"></path>`);
