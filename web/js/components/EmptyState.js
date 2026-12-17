import { html, useState } from "../lib.js";
import { UploadIcon } from "./icons.js";

export function EmptyState({ onFile, onNewJob }) {
  const [over, setOver] = useState(false);

  const onDrop = (e) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) onFile(file);
  };

  return html`
    <section class=${"dropzone" + (over ? " over" : "")} aria-label="Start a new job"
             onDragOver=${(e) => { e.preventDefault(); setOver(true); }}
             onDragLeave=${() => setOver(false)}
             onDrop=${onDrop}>
      <span class="faint"><${UploadIcon} /></span>
      <h1>Drop a video or audio file</h1>
      <p>Films (MKV, MP4, …), audio (MP3, M4A, WAV, FLAC, …) and SubberConverter files (<span class="mono">.subber.flac</span>).
         Subber extracts the Japanese track, transcribes it and can translate it.</p>
      <button type="button" class="btn primary" onClick=${onNewJob}>Choose a file</button>
    </section>`;
}
