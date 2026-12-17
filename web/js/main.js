import { html, render, useEffect, useState } from "./lib.js";
import { api } from "./api.js";
import { TopBar } from "./components/TopBar.js";
import { Sidebar } from "./components/Sidebar.js";
import { EmptyState } from "./components/EmptyState.js";
import { NewJobDialog } from "./components/NewJobDialog.js";

function App() {
  const [projects, setProjects] = useState([]);
  const [projectsError, setProjectsError] = useState("");
  const [activeId, setActiveId] = useState(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [file, setFile] = useState(null);

  useEffect(() => {
    api.projects()
      .then((p) => { setProjects(p); setProjectsError(""); })
      .catch((e) => setProjectsError(`Could not load projects: ${e.message}`));
  }, []);

  const openWith = (f) => { setFile(f); setDialogOpen(true); };

  return html`
    <div class="app">
      <${TopBar} onNewJob=${() => setDialogOpen(true)} />
      <div class="body">
        <${Sidebar} projects=${projects} error=${projectsError} activeId=${activeId} onSelect=${setActiveId} />
        <main class="main">
          <${EmptyState} onFile=${openWith} onNewJob=${() => setDialogOpen(true)} />
        </main>
      </div>
      <${NewJobDialog} open=${dialogOpen} file=${file} onFile=${setFile} onClose=${() => setDialogOpen(false)} />
    </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
