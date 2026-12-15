const $ = (id) => document.getElementById(id);
let selected = "";
let schema = null;

$("theme").onclick = () => {
  document.body.classList.toggle("dark");
  $("theme").textContent = document.body.classList.contains("dark")
    ? "◐ Light"
    : "◐ Dark";
};

async function get(path) {
  let r = await fetch(path);
  let v = await r.json();
  if (v.error) throw Error(v.error);
  return v;
}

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

function setDriverFields() {
  let mssql = $("driver").value === "mssql";
  for (let el of document.querySelectorAll(".mssql-only")) el.hidden = !mssql;
  for (let el of document.querySelectorAll(".sqlite-only")) el.hidden = mssql;
}

$("driver").onchange = setDriverFields;
setDriverFields();

function renderList(items) {
  let box = $("conn-list");
  box.replaceChildren();
  for (let c of items) {
    let row = document.createElement("div");
    row.className = "conn-row" + (c.id === selected ? " active" : "");
    let title = document.createElement("strong");
    title.textContent = c.name;
    let meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent =
      c.id +
      " · " +
      c.driver +
      (c.builtin ? " · built-in" : "") +
      (c.driver === "mssql"
        ? c.password_configured
          ? " · password ok"
          : " · password missing"
        : " · " + (c.path || ""));
    let select = document.createElement("button");
    select.type = "button";
    select.textContent = "Select";
    select.onclick = () => selectConnection(c.id);
    row.append(title, meta, select);
    if (!c.builtin) {
      let remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove";
      remove.onclick = async () => {
        try {
          await post("/connections/remove", { id: c.id, persist: true });
          if (selected === c.id) {
            selected = "";
            schema = null;
            $("schema").hidden = true;
            $("ask").disabled = true;
            $("question").disabled = true;
            $("refresh").disabled = true;
          }
          await refreshList();
          $("status").textContent = "Removed " + c.id;
        } catch (e) {
          $("status").textContent = e.message;
        }
      };
      row.append(remove);
    }
    box.append(row);
  }
}

async function refreshList() {
  let data = await get("/connections/list");
  renderList(data.connections || []);
  return data;
}

function renderSchema(info) {
  schema = info.schema;
  let root = $("schema");
  root.hidden = false;
  root.replaceChildren();
  let title = document.createElement("p");
  title.textContent =
    info.name +
    " · " +
    info.driver +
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
  $("question").disabled = false;
  $("ask").disabled = false;
  $("refresh").disabled = false;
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

async function selectConnection(id) {
  selected = id;
  $("status").textContent = "Inspecting " + id + "…";
  $("answer").hidden = true;
  $("sql").hidden = true;
  try {
    let info = await get("/connections/" + encodeURIComponent(id) + "/schema");
    renderSchema(info);
    await refreshList();
    $("status").textContent = "Ready: " + info.name;
  } catch (e) {
    $("status").textContent = e.message;
    schema = null;
    $("schema").hidden = true;
    $("ask").disabled = true;
    $("question").disabled = true;
    await refreshList();
  }
}

$("addform").onsubmit = async (ev) => {
  ev.preventDefault();
  let driver = $("driver").value;
  let payload = {
    id: $("cid").value.trim(),
    name: $("cname").value.trim(),
    driver,
    persist: $("persist").checked,
    readonly: true,
  };
  if (driver === "sqlite") {
    payload.path = $("cpath").value.trim();
  } else {
    payload.host = $("chost").value.trim();
    payload.port = Number($("cport").value || 1433);
    payload.database = $("cdb").value.trim();
    payload.user = $("cuser").value.trim();
    payload.password_env = $("cpwenv").value.trim() || undefined;
    payload.driver_lib = $("clib").value;
    if ($("cpassword").value) payload.password = $("cpassword").value;
  }
  $("status").textContent = "Adding " + payload.id + "…";
  try {
    let result = await post("/connections/add", payload);
    if (!result.tested) {
      $("status").textContent =
        "Saved metadata, but test failed: " + (result.error || "unknown");
    } else {
      $("status").textContent = "Added and tested " + payload.id;
    }
    $("cpassword").value = "";
    await refreshList();
    if (result.tested) await selectConnection(payload.id);
  } catch (e) {
    $("status").textContent = e.message;
  }
};

$("refresh").onclick = () => {
  if (selected) selectConnection(selected);
};

$("askbox").onsubmit = async (ev) => {
  ev.preventDefault();
  if (!selected) return;
  $("status").textContent = "Running plan → SQL…";
  $("ask").disabled = true;
  try {
    let result = await post("/connections/ask", {
      id: selected,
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
    $("ask").disabled = !selected;
  }
};

refreshList()
  .then(() => {
    $("status").textContent = "Select a connection to inspect its schema.";
  })
  .catch((e) => {
    $("status").textContent = e.message;
  });
