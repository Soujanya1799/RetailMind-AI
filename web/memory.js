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

function fmtTime(ts) {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleString();
  } catch {
    return String(ts);
  }
}

function renderList(data) {
  const box = $("mem-list");
  box.innerHTML = "";
  const items = data.memories || [];
  if (!items.length) {
    box.innerHTML =
      "<p class='hint'>No memories yet. Ask a question on Overview, Dataset SQL or Connections.</p>";
  } else {
    for (const m of items) {
      const row = document.createElement("div");
      row.className = "mem-row";
      const title = document.createElement("strong");
      title.textContent = m.title || m.question || m.id;
      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = `${m.source} · ${fmtTime(m.created_at)} · ${m.id}`;
      const insight = document.createElement("div");
      insight.className = "insight";
      insight.textContent = m.insight || "";
      const actions = document.createElement("div");
      actions.className = "actions";
      const drop = document.createElement("button");
      drop.type = "button";
      drop.textContent = "Drop";
      drop.onclick = async () => {
        try {
          $("status").textContent = "Dropping…";
          await post("/memory/drop", { id: m.id });
          await refresh();
          $("status").textContent = "Memory removed.";
        } catch (e) {
          $("status").textContent = e.message;
        }
      };
      actions.append(drop);
      row.append(title, meta, insight, actions);
      box.appendChild(row);
    }
  }
  const lim = data.limits || {};
  $("limits").textContent =
    `Store: ${data.total ?? items.length} memories · embedder ${data.embedder || "?"} · ` +
    `cap ${lim.max_memories || "?"} · insight ≤ ${lim.max_insight || "?"} chars`;
}

function renderHits(data) {
  const box = $("hits");
  box.innerHTML = "";
  const hits = data.memories || [];
  if (!hits.length) {
    box.innerHTML = "<p class='hint'>No related memories above the score floor.</p>";
    return;
  }
  for (const m of hits) {
    const div = document.createElement("div");
    div.className = "hit";
    const head = document.createElement("strong");
    head.textContent = `score ${m.score} · ${m.source} · ${m.title || m.question}`;
    const body = document.createElement("div");
    body.className = "insight";
    body.textContent = m.insight || "";
    div.append(head, body);
    box.appendChild(div);
  }
}

async function refresh() {
  const res = await fetch("/memory/list");
  const data = await res.json();
  if (data.error) throw new Error(data.error);
  renderList(data);
}

$("refresh").onclick = async () => {
  try {
    $("status").textContent = "Refreshing…";
    await refresh();
    $("status").textContent = "Up to date.";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("clear").onclick = async () => {
  if (!confirm("Clear all semantic memories on this machine?")) return;
  try {
    $("status").textContent = "Clearing…";
    await post("/memory/clear", { all: true });
    $("hits").innerHTML = "";
    await refresh();
    $("status").textContent = "Store cleared.";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("searchbox").onsubmit = async (ev) => {
  ev.preventDefault();
  try {
    $("status").textContent = "Searching…";
    const data = await post("/memory/search", { q: $("q").value });
    renderHits(data);
    $("status").textContent = `${(data.memories || []).length} hit(s).`;
  } catch (e) {
    $("status").textContent = e.message;
  }
};

refresh().catch((e) => {
  $("status").textContent = e.message;
});
