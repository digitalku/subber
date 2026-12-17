// Thin wrappers around the backend API.

async function request(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

async function errorText(res) {
  try {
    const d = (await res.json()).detail;
    if (Array.isArray(d)) return d.map((x) => x.msg).join("; ");
    return d || res.statusText;
  } catch {
    return res.statusText;
  }
}

// Upload a file as the raw request body, reporting progress (0..1).
function upload(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/projects?filename=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(data?.detail || `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Upload failed: connection lost"));
    xhr.send(file);
  });
}

export const api = {
  system: () => request("GET", "/api/system"),
  options: () => request("GET", "/api/options"),
  projects: () => request("GET", "/api/projects"),
  project: (id) => request("GET", `/api/projects/${id}`),
  upload,
  start: (id, options) => request("POST", `/api/projects/${id}/start`, options),
  importDone: (id, language) => request("POST", `/api/projects/${id}/import`, { language }),
  translate: (body) => request("POST", "/api/translate", body),
  remove: (id) => request("DELETE", `/api/projects/${id}`),
  exportUrl: (id, format, content = "src", lang = "") =>
    `/api/projects/${id}/export?format=${format}&content=${content}${lang ? `&lang=${lang}` : ""}`,
};

// Live project updates over WebSocket; reconnects on its own.
export function subscribe(onMessage) {
  let ws, timer, closed = false;
  const connect = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/api/events`);
    ws.onmessage = (e) => onMessage(JSON.parse(e.data));
    ws.onclose = () => { if (!closed) timer = setTimeout(connect, 2000); };
  };
  connect();
  return () => { closed = true; clearTimeout(timer); ws?.close(); };
}
