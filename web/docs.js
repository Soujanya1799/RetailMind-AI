const $ = (id) => document.getElementById(id);

$("theme").onclick = () => {
  document.body.classList.toggle("dark");
  $("theme").textContent = document.body.classList.contains("dark")
    ? "◐ Light"
    : "◐ Dark";
};

async function post(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const obj = await res.json();
  if (obj.error) throw new Error(obj.error);
  return obj;
}

function fmtBytes(n) {
  if (n < 1024) return n + " B";
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
  return (n / (1024 * 1024)).toFixed(2) + " MB";
}

function renderDocs(data) {
  const box = $("doc-list");
  box.innerHTML = "";
  const docs = data.documents || [];
  if (!docs.length) {
    box.innerHTML = "<p class='hint'>No documents yet.</p>";
  } else {
    for (const d of docs) {
      const row = document.createElement("div");
      row.className = "doc-row";
      const title = document.createElement("strong");
      title.textContent = d.filename;
      const meta = document.createElement("span");
      meta.className = "meta";
      meta.textContent = `${d.chunks} chunks · ${fmtBytes(d.bytes)} · ${d.id}`;
      const drop = document.createElement("button");
      drop.type = "button";
      drop.textContent = "Drop";
      drop.onclick = async () => {
        try {
          $("status").textContent = "Dropping…";
          await post("/docs/drop", { id: d.id });
          await refresh();
          $("status").textContent = "Document removed.";
        } catch (e) {
          $("status").textContent = e.message;
        }
      };
      row.append(title, meta, drop);
      box.appendChild(row);
    }
  }
  const lim = data.limits || {};
  $("limits").textContent =
    `Store: ${data.documents?.length ?? data.store?.documents ?? docs.length} docs / ` +
    `${data.chunks ?? "?"} chunks · embedder ${data.embedder || "?"} · ` +
    `backend ${data.vector_backend || "numpy"} · ` +
    `limits ${fmtBytes(lim.max_bytes || 0)} / ${lim.max_docs || "?"} docs / ` +
    `${lim.max_chunks_total || "?"} chunks`;
}

function renderAnswer(result) {
  const box = $("answer");
  box.innerHTML = "";
  const mode = document.createElement("p");
  mode.className = "hint";
  mode.textContent = `Mode: ${result.mode} · ${result.embedder} · ${result.vector_backend}`;
  const body = document.createElement("div");
  body.className = "answer-body";
  body.textContent = result.answer;
  const cites = document.createElement("div");
  cites.id = "citations";
  const h = document.createElement("h3");
  h.textContent = "Citations";
  cites.appendChild(h);
  for (const c of result.citations || []) {
    const div = document.createElement("div");
    div.className = "cite";
    const head = document.createElement("strong");
    head.textContent = `[${c.n}] ${c.filename} (chunk ${c.chunk_index}, score ${c.score})`;
    const ex = document.createElement("pre");
    ex.textContent = c.excerpt;
    div.append(head, ex);
    cites.appendChild(div);
  }
  const note = document.createElement("p");
  note.className = "hint";
  note.textContent = result.note || "";
  box.append(mode, body, cites, note);
}

async function refresh() {
  const res = await fetch("/docs/list");
  const data = await res.json();
  if (data.error) throw new Error(data.error);
  renderDocs(data);
  return data;
}

function fileToB64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const s = String(reader.result || "");
      const i = s.indexOf(",");
      resolve(i >= 0 ? s.slice(i + 1) : s);
    };
    reader.onerror = () => reject(new Error("Could not read file."));
    reader.readAsDataURL(file);
  });
}

$("file").onchange = async () => {
  const file = $("file").files?.[0];
  if (!file) return;
  try {
    $("status").textContent = "Uploading…";
    const content_b64 = await fileToB64(file);
    await post("/docs/ingest", { filename: file.name, content_b64 });
    $("file").value = "";
    await refresh();
    $("status").textContent = `Ingested ${file.name}.`;
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("sample").onclick = async () => {
  try {
    $("status").textContent = "Loading sample…";
    await post("/docs/ingest", { path: "examples/return_policy.md" });
    await refresh();
    $("q").value = "What is the return window for electronics?";
    $("status").textContent = "Sample return policy loaded.";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("clear").onclick = async () => {
  try {
    $("status").textContent = "Clearing…";
    await post("/docs/drop", { all: true });
    $("answer").innerHTML = "";
    await refresh();
    $("status").textContent = "Document store cleared.";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("askbox").onsubmit = async (ev) => {
  ev.preventDefault();
  try {
    $("status").textContent = "Searching…";
    const result = await post("/docs/ask", {
      q: $("q").value,
      model: $("model").value,
    });
    renderAnswer(result);
    $("status").textContent = "Done.";
  } catch (e) {
    $("status").textContent = e.message;
    $("answer").innerHTML = "";
  }
};

refresh().catch((e) => {
  $("status").textContent = e.message;
});
