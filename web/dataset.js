const $ = (id) => document.getElementById(id);
let token = "";
let schema = null;
let dashboard = null;

$("theme").onclick = () => {
  document.body.classList.toggle("dark");
  $("theme").textContent = document.body.classList.contains("dark")
    ? "◐ Light"
    : "◐ Dark";
};

async function post(path, obj) {
  let r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(obj),
  });
  let v = await r.json();
  if (v.error) throw Error(v.error);
  return v;
}

function bytesToB64(buf) {
  let binary = "";
  let bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

function fmt(n) {
  if (n == null || n === "") return "—";
  if (typeof n === "number") {
    return Number.isInteger(n)
      ? n.toLocaleString()
      : n.toLocaleString(undefined, { maximumFractionDigits: 4 });
  }
  return String(n);
}

function renderSchema(info) {
  schema = info.schema;
  token = info.token;
  $("clear").disabled = false;
  $("question").disabled = false;
  $("ask").disabled = false;
  let root = $("schema");
  root.hidden = false;
  root.replaceChildren();
  let title = document.createElement("p");
  title.textContent =
    (info.filename || "upload") +
    " · " +
    info.schema.tables.map((t) => t.name + " (" + t.row_count + " rows)").join(", ");
  root.append(title);
  for (let table of info.schema.tables) {
    let h = document.createElement("h3");
    h.textContent = "Table " + table.name;
    root.append(h);
    let tbl = document.createElement("table");
    tbl.innerHTML =
      "<thead><tr><th>Column</th><th>Kind</th><th>Samples</th></tr></thead>";
    let body = document.createElement("tbody");
    for (let c of table.columns) {
      let tr = document.createElement("tr");
      tr.innerHTML =
        "<td><code>" +
        c.name +
        "</code></td><td>" +
        c.kind +
        "</td><td>" +
        (c.samples || []).slice(0, 5).join(", ") +
        "</td>";
      body.append(tr);
    }
    tbl.append(body);
    root.append(tbl);
  }
  suggestions();
  if (info.dashboard) renderDashboard(info.dashboard);
}

function suggestions() {
  let box = $("suggest");
  box.replaceChildren();
  if (!schema || !schema.tables.length) return;
  let cols = schema.tables[0].columns;
  let numeric = cols.find((c) => c.kind === "number");
  let group = cols.find((c) => c.kind === "text") || cols[0];
  let qs = ["Count rows"];
  if (group) qs.push("Count rows by " + group.name);
  if (numeric && group)
    qs.push("Top 5 " + group.name + " by sum of " + numeric.name);
  if (numeric) qs.push("Average " + numeric.name);
  for (let q of qs) {
    let b = document.createElement("button");
    b.type = "button";
    b.textContent = q;
    b.onclick = () => {
      $("question").value = q;
      $("askbox").requestSubmit();
    };
    box.append(b);
  }
}

function clearDashboard() {
  dashboard = null;
  $("auto-dash").hidden = true;
  $("dash-cards").replaceChildren();
  $("dash-charts").replaceChildren();
  $("profile-roles").textContent = "";
  $("dash-note").textContent = "";
  $("dash-table").replaceChildren();
}

function renderDashboard(dash) {
  dashboard = dash;
  let section = $("auto-dash");
  section.hidden = false;
  $("dash-note").textContent = dash.note || "";

  let sel = $("dash-table");
  let current = dash.table;
  sel.replaceChildren();
  for (let name of dash.tables || [dash.table]) {
    let opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    if (name === current) opt.selected = true;
    sel.append(opt);
  }

  let cards = $("dash-cards");
  cards.replaceChildren();
  for (let kpi of dash.kpis || []) {
    let div = document.createElement("div");
    let span = document.createElement("span");
    span.textContent = kpi.label;
    let b = document.createElement("b");
    b.textContent = fmt(kpi.value);
    div.append(span, b);
    cards.append(div);
  }

  let roles = $("profile-roles");
  if (dash.profile && dash.profile.columns) {
    roles.textContent =
      "Column roles: " +
      dash.profile.columns
        .map((c) => c.name + "=" + c.role)
        .join(" · ");
  } else {
    roles.textContent = "";
  }

  let charts = $("dash-charts");
  charts.replaceChildren();
  let css = getComputedStyle(document.body);
  let color = (k) => css.getPropertyValue("--" + k).trim();
  (dash.charts || []).forEach((chart, i) => {
    let panel = document.createElement("div");
    panel.className = "chart-panel panel";
    panel.style.marginTop = "0";
    let h = document.createElement("h3");
    h.textContent = chart.title;
    let box = document.createElement("div");
    box.className = "chart-box";
    box.id = "auto-chart-" + i;
    panel.append(h, box);
    charts.append(panel);
    let line = chart.type === "line";
    let points = chart.points || [];
    let trace = {
      x: points.map((r) => String(r[0]).replaceAll("<", "&lt;")),
      y: points.map((r) => r[1]),
      type: line ? "scatter" : "bar",
      marker: { color: color("chart") || "#147566", size: 7 },
      hovertemplate: "%{x}<br>%{y:,.4~f}<extra></extra>",
    };
    if (line) {
      Object.assign(trace, {
        mode: "lines+markers",
        fill: "tozeroy",
        fillcolor: "rgba(20,150,125,.11)",
        line: { width: 3 },
      });
    }
    if (typeof Plotly !== "undefined") {
      Plotly.react(
        box.id,
        [trace],
        {
          paper_bgcolor: color("paper") || "#fff",
          plot_bgcolor: color("paper") || "#fff",
          font: { color: color("dim") || "#666", size: 11 },
          margin: { l: 48, r: 12, t: 16, b: 48 },
          xaxis: { type: "category", automargin: true, nticks: 10, showgrid: false },
          yaxis: {
            gridcolor: color("line") || "#ddd",
            rangemode: "tozero",
            automargin: true,
          },
          showlegend: false,
        },
        { responsive: true, displayModeBar: false },
      );
    } else {
      box.textContent = points.map((r) => r[0] + ": " + r[1]).join(" · ");
    }
  });
}

$("dash-table").onchange = async () => {
  if (!token) return;
  $("status").textContent = "Refreshing dashboard…";
  try {
    let result = await post("/sandbox/dashboard", {
      token,
      table: $("dash-table").value,
    });
    renderDashboard(result.dashboard);
    $("status").textContent = "Dashboard updated for table " + result.dashboard.table + ".";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

function showAnswer(result) {
  let box = $("answer");
  box.hidden = false;
  box.replaceChildren();
  let h = document.createElement("h3");
  h.textContent = result.title;
  box.append(h);
  let note = document.createElement("p");
  note.className = "hint";
  note.textContent = result.note + " · " + result.mode;
  box.append(note);
  let tbl = document.createElement("table");
  tbl.innerHTML = "<thead><tr><th>Bucket</th><th>Value</th></tr></thead>";
  let body = document.createElement("tbody");
  for (let [k, v] of result.rows) {
    let tr = document.createElement("tr");
    tr.innerHTML = "<td>" + k + "</td><td>" + v + "</td>";
    body.append(tr);
  }
  tbl.append(body);
  box.append(tbl);
  let sql = $("sql");
  sql.hidden = false;
  sql.replaceChildren();
  let details = document.createElement("details");
  let summary = document.createElement("summary");
  summary.textContent = "Inspect SQL";
  details.append(summary);
  let pre = document.createElement("pre");
  pre.textContent = (result.sql || []).join("\n");
  details.append(pre);
  let plan = document.createElement("pre");
  plan.textContent = "Plan " + JSON.stringify(result.plan, null, 2);
  details.append(plan);
  sql.append(details);
}

async function loadFile(file) {
  $("status").textContent = "Loading " + file.name + "…";
  $("answer").hidden = true;
  $("sql").hidden = true;
  clearDashboard();
  try {
    let buf = await file.arrayBuffer();
    let info = await post("/sandbox/load", {
      filename: file.name,
      content_b64: bytesToB64(buf),
    });
    renderSchema(info);
    $("status").textContent =
      "Sandbox ready · auto dashboard built. Ask a question against the schema.";
  } catch (e) {
    $("status").textContent = e.message;
  }
}

$("file").onchange = () => {
  let f = $("file").files[0];
  if (f) loadFile(f);
};

$("sample").onclick = async () => {
  $("status").textContent = "Loading sample.csv…";
  $("answer").hidden = true;
  $("sql").hidden = true;
  clearDashboard();
  try {
    let info = await post("/sandbox/load", { path: "sample.csv" });
    renderSchema(info);
    $("status").textContent = "Loaded sample.csv · auto dashboard ready.";
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("clear").onclick = async () => {
  if (!token) return;
  try {
    await post("/sandbox/drop", { token });
  } catch (_) {}
  token = "";
  schema = null;
  $("schema").hidden = true;
  $("schema").replaceChildren();
  $("answer").hidden = true;
  $("sql").hidden = true;
  clearDashboard();
  $("clear").disabled = true;
  $("question").disabled = true;
  $("ask").disabled = true;
  $("suggest").replaceChildren();
  $("status").textContent = "Sandbox cleared.";
  $("file").value = "";
};

$("askbox").onsubmit = async (ev) => {
  ev.preventDefault();
  if (!token) return;
  $("status").textContent = "Running plan → SQL…";
  $("ask").disabled = true;
  try {
    let result = await post("/sandbox/ask", {
      token,
      q: $("question").value,
      model: $("model").value,
    });
    showAnswer(result);
    $("status").textContent = "Done.";
  } catch (e) {
    $("status").textContent = e.message;
    $("answer").hidden = true;
    $("sql").hidden = true;
  } finally {
    $("ask").disabled = !token;
  }
};
