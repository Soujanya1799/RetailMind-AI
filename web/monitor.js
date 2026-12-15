const $ = (k) => document.getElementById(k);
let data,
  testing = false,
  busy = false,
  download = [];
function add(p, t, v) {
  let e = document.createElement(t);
  e.textContent = v;
  p.append(e);
  return e;
}
const sum = (rows, k) => rows.reduce((n, r) => n + r[k], 0);
const rate = (a, b) => (b ? ((100 * a) / b).toFixed(1) + "%" : "—");
const avg = (v) =>
  v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(1) : "—";
const p95 = (v) =>
  v.length ? [...v].sort((a, b) => a - b)[Math.ceil(0.95 * v.length) - 1] : "—";
const result = (v) => (v === null ? "—" : v ? "Pass" : "Miss");
function table(id, heads, rows) {
  let p = $(id);
  p.replaceChildren();
  if (!rows.length) {
    add(p, "p", "No matching events yet.");
    return;
  }
  let t = add(p, "table", "");
  for (let [i, row] of [heads, ...rows].entries()) {
    let tr = add(t, "tr", "");
    for (let v of row) {
      let c = add(tr, i ? "td" : "th", v);
      if (["Miss", "error", "rejected"].includes(v)) c.className = "warn";
    }
  }
}
function stats(id, entries) {
  $(id).replaceChildren();
  for (let [name, v] of entries) {
    let card = add($(id), "div", "");
    card.className = "stat";
    add(card, "span", name);
    add(card, "b", v);
  }
}
function render() {
  if (!data) return;
  let ev = data.events
    .filter((e) => !$("route").value || e.path === $("route").value)
    .slice(0, +$("window").value);
  let logs = data.bench.filter(
    (e) => !$("which").value || e.model === $("which").value,
  );
  $("notice").textContent =
    (data.warning ? "Event storage unavailable. " : "") +
    (testing
      ? "Saved results · separate from local activity"
      : "Refreshing every 5 seconds · " + new Date().toLocaleTimeString());
  if (testing) {
    let h = [
      "Model",
      "First plan",
      "Final match",
      "Corrections",
      "Mean sec",
      "Reported tokens",
      "Call failures",
    ];
    let rows = [...new Set(data.bench.map((e) => e.model))].map((k) => {
      let v = data.bench.filter((e) => e.model === k);
      return [
        k,
        k === "offline" ? "—" : rate(v.filter((e) => e.raw).length, v.length),
        rate(v.filter((e) => e.correct).length, v.length),
        v.filter((e) => e.route.includes("correction")).length,
        (sum(v, "seconds") / v.length).toFixed(2),
        sum(v, "prompt") + sum(v, "output"),
        sum(v, "failures"),
      ];
    });
    table("summary", h, rows);
    let heads = [
      "Question",
      "Model",
      "First plan",
      "Final",
      "Seconds",
      "Input",
      "Output",
      "Route",
    ];
    let q = logs.map((e) => [
      e.question,
      e.model,
      result(e.raw),
      result(e.correct),
      e.seconds,
      e.prompt,
      e.output,
      e.route,
    ]);
    table("benchTable", heads, q);
    download = [heads, ...q];
    return;
  }
  const sql = sum(ev, "sql"),
    calls = sum(ev, "calls"),
    ms = ev.map((e) => e.ms);
  stats("metrics", [
    ["Requests", ev.length],
    ["SQL success", rate(sql - sum(ev, "failed_sql"), sql)],
    ["Mean ms", avg(ms)],
    ["P95 ms", p95(ms)],
    ["Input tokens", sum(ev, "prompt")],
    ["Output tokens", sum(ev, "output")],
    ["Model failures", sum(ev, "failures") + " / " + calls],
    ["Corrections", sum(ev, "corrections")],
    ["Checks passed", sum(ev, "checks") - sum(ev, "badchecks")],
    ["Mismatches", sum(ev, "badchecks")],
    ["Model calls", calls],
    ["Recovered", ev.filter((e) => e.status === "recovered").length],
    ["Rejected", ev.filter((e) => e.status === "rejected").length],
    ["Errors", ev.filter((e) => e.status === "error").length],
    ["Clarifications", ev.filter((e) => e.status === "clarify").length],
  ]);
  const host = data.machine;
  stats(
    "host",
    host
      ? [
          ["Host CPU now", host.cpu + "%"],
          ["Host RAM now", host.ram + "%"],
          ["Python RSS now", host.app + " MiB"],
        ]
      : [["Host metrics", "Install psutil"]],
  );
  let css = getComputedStyle(document.body),
    color = (k) => css.getPropertyValue("--" + k).trim();
  let recent = [...ev].reverse();
  if (ev.length)
    Plotly.react(
      "trend",
      [
        {
          x: recent.map((_, i) => i + 1),
          y: recent.map((e) => e.ms),
          text: recent.map((e) => e.path + " · " + e.status),
          type: "bar",
          marker: {
            color: recent.map((e) =>
              ["ok", "recovered"].includes(e.status)
                ? color("chart")
                : "#cb6f38",
            ),
          },
        },
      ],
      {
        paper_bgcolor: color("paper"),
        plot_bgcolor: color("paper"),
        font: { color: color("dim") },
        margin: { l: 63, r: 18, t: 12, b: 40 },
        xaxis: { title: { text: "Oldest to newest" }, showticklabels: false },
        yaxis: { gridcolor: color("line") },
      },
      { responsive: true, displayModeBar: false },
    );
  else {
    Plotly.purge("trend");
    $("trend").textContent =
      "Run a query in Overview or Investigations to collect timings.";
  }
  let groups = new Map();
  for (let e of ev)
    for (let [name, ms, ok] of e.agents) {
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push({ ms, ok });
    }
  table(
    "agents",
    ["Step", "Runs", "Mean ms", "P95 ms", "Exceptions"],
    [...groups].map(([name, r]) => [
      name,
      r.length,
      avg(r.map((e) => e.ms)),
      p95(r.map((e) => e.ms)),
      r.filter((e) => !e.ok).length,
    ]),
  );
  let heads = [
    "Time",
    "Route",
    "Outcome",
    "Model",
    "Total ms",
    "Model ms",
    "SQL",
    "Input",
    "Output",
    "Error type",
  ];
  let rows = ev.map((e) => [
    new Date(e.utc).toLocaleString(),
    e.path,
    e.status,
    e.model,
    e.ms,
    e.model_ms,
    e.sql,
    e.prompt,
    e.output,
    e.error,
  ]);
  table("recent", heads, rows.slice(0, 40));
  download = [heads, ...rows];
}
async function update() {
  if (busy) return;
  busy = true;
  try {
    data = await (await fetch("/metrics", { cache: "no-store" })).json();
    render();
  } catch (e) {
    $("notice").textContent = e.message;
  } finally {
    busy = false;
  }
}
function switchView(v) {
  testing = v;
  $("evaluation").hidden = !v;
  $("activity").hidden = v;
  $("scores").classList.toggle("active", v);
  $("live").classList.toggle("active", !v);
  render();
}
$("scores").onclick = () => switchView(true);
$("live").onclick = () => switchView(false);
for (let id of ["window", "route", "which"]) $(id).onchange = render;
$("theme").onclick = () => {
  $("theme").textContent = document.body.classList.toggle("dark")
    ? "◐ Light"
    : "◐ Dark";
  render();
};
$("refresh").onclick = update;
$("csv").onclick = () => {
  let a = document.createElement("a");
  a.download = testing ? "model-evaluation.csv" : "request-log.csv";
  a.href = URL.createObjectURL(
    new Blob([Papa.unparse(download, { escapeFormulae: true })], {
      type: "text/csv",
    }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
update();
setInterval(() => {
  if (!document.hidden && !testing) update();
}, 5000);
