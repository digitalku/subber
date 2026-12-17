import { html, render, useEffect, useState } from "./lib.js";
import { api, subscribe } from "./api.js";
import { TopBar } from "./components/TopBar.js";
import { Sidebar } from "./components/Sidebar.js";
import { EmptyState } from "./components/EmptyState.js";
import { NewJobDialog } from "./components/NewJobDialog.js";
import { ProjectView } from "./components/ProjectView.js";
import { TranslateDialog } from "./components/TranslateDialog.js";

function App() {
  const [projects, setProjects] = useState([]);
  const [projectsError, setProjectsError] = useState("");
  const [activeId, setActiveId] = useState(() => location.hash.slice(1) || null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [file, setFile] = useState(null);
  const [translateFor, setTranslateFor] = useState(null); // null = closed; [] or [ids] = open
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const load = () => api.projects()
      .then((p) => { setProjects(p); setProjectsError(""); })
      .catch((e) => setProjectsError(`Could not load projects: ${e.message}`));
    load();
    // Drafts (uploaded, not started) are hidden from the list.
    return subscribe((msg) => {
      if (msg.type === "project") {
        setProjects((list) => {
          const others = list.filter((p) => p.id !== msg.project.id);
          return [msg.project, ...others].sort((a, b) => (b.created || "").localeCompare(a.created || ""));
        });
      } else if (msg.type === "deleted") {
        setProjects((list) => list.filter((p) => p.id !== msg.id));
      }
    });
  }, []);

  useEffect(() => { history.replaceState(null, "", activeId ? `#${activeId}` : location.pathname); }, [activeId]);

  const visible = projects.filter((p) => p.state !== "draft");
  const active = visible.find((p) => p.id === activeId);

  const openDialog = (f = null) => { setFile(f); setDialogOpen(true); };
  const closeDialog = () => { setDialogOpen(false); setFile(null); };

  return html`
    <div class="app">
      <${TopBar} onNewJob=${() => openDialog()} onTranslate=${() => setTranslateFor(activeId ? [activeId] : [])} />
      <div class="body">
        <${Sidebar} projects=${visible} error=${projectsError} activeId=${activeId} onSelect=${setActiveId} />
        <main class="main">
          ${notice && html`<div class="banner" role="status">${notice}
            <button type="button" class="btn ghost" style="margin-left:8px" onClick=${() => setNotice("")}>OK</button></div>`}
          ${active
            ? html`<${ProjectView} key=${active.id} id=${active.id} summary=${active}
                     onTranslate=${(id) => setTranslateFor([id])}
                     onDeleted=${(id) => { setProjects((l) => l.filter((p) => p.id !== id)); setActiveId(null); }} />`
            : html`<${EmptyState} onFile=${openDialog} onNewJob=${() => openDialog()} />`}
        </main>
      </div>
      <${NewJobDialog} open=${dialogOpen} file=${file} onFile=${setFile} onClose=${closeDialog}
        onStarted=${(id) => { closeDialog(); setActiveId(id); }} />
      <${TranslateDialog} open=${translateFor !== null} projects=${visible} preselect=${translateFor}
        onClose=${() => setTranslateFor(null)}
        onQueued=${(r) => {
          setTranslateFor(null);
          setNotice(`${r.queued.length} ${r.queued.length === 1 ? "project" : "projects"} added to the translation queue`
            + (r.skipped.length ? `; ${r.skipped.length} skipped (already translated or in the queue).` : "."));
        }} />
    </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
