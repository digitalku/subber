import { html, useMemo, useState } from "../lib.js";

export function Sidebar({ projects, error, activeId, onSelect }) {
  const [query, setQuery] = useState("");
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? projects.filter((p) => p.name.toLowerCase().includes(q)) : projects;
  }, [projects, query]);

  return html`
    <aside class="sidebar" aria-label="Projects">
      <label for="project-search" class="label-caps">Projects</label>
      <input id="project-search" class="input" type="search" placeholder="Search projects"
             value=${query} onInput=${(e) => setQuery(e.currentTarget.value)} />
      ${error && html`<div class="banner error">${error}</div>`}
      <nav style="display:flex;flex-direction:column;gap:4px">
        ${shown.map((p) => html`
          <button type="button" key=${p.id} class=${"project" + (p.id === activeId ? " active" : "")}
                  aria-current=${p.id === activeId ? "true" : undefined} onClick=${() => onSelect(p.id)}>
            <span class="name">${p.name}</span>
            <span class="status"><span class=${"dot " + (p.state || "")}></span>${p.status}</span>
            ${p.meta && html`<span class="meta">${p.meta}</span>`}
            ${Object.keys(p.translations ?? {}).length > 0 && html`
              <span class="tags">${Object.entries(p.translations).map(([l, t]) => html`
                <span class=${"tag " + (t.state === "done" ? "ok" : t.state === "error" ? "err" : "")}
                      title=${t.status}>${l.toUpperCase()}${t.state === "done" ? " ✓"
                        : t.state === "running" ? ` ${Math.round((t.progress ?? 0) * 100)}%`
                        : t.state === "error" ? " !" : " …"}</span>`)}
              </span>`}
          </button>`)}
      </nav>
      ${!error && projects.length === 0 && html`
        <p class="sidebar-empty">No projects yet. Start one with <b>New job</b> or drop a file on the page.</p>`}
      ${projects.length > 0 && shown.length === 0 && html`<p class="sidebar-empty">No match.</p>`}
    </aside>`;
}
