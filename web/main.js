const $ = (id) => document.getElementById(id),
  fmt = (x) => x.toLocaleString("en-GB", { maximumFractionDigits: 2 }),
  gbp = (x) =>
    "£" +
    x.toLocaleString("en-GB", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
const add = (p, t, s) => {
  let e = document.createElement(t);
  e.textContent = s;
  p.append(e);
  return e;
};
let local = false,
  d,
  rows = [],
  headers = [],
  ranking = [],
  names = [],
  seq = 0,
  chatId = 0,
  source = "",
  fileName = "",
  loading = 0;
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
function clearChat() {
  chatId++;
  $("chat").replaceChildren();
  $("ask").querySelector("button").disabled = false;
  $("question").value = "";
}
function suggestions() {
  showThread();
  if (local) {
    document.body.classList.remove("wideChat");
    $("expand").textContent = "Expand";
    $("ideas").open = true;
  }
  $("suggest").replaceChildren();
  $("scope").textContent = local
    ? "File only · Local summaries of the current grouping. No data is sent to Qwen."
    : "UCI retail · Follow up with “Only Germany” or “Compare it with France”. Chart filters are separate.";
  $("model").hidden = local;
  for (let q of local
    ? ["Top 5 groups", "Summarise this file", "Missing values"]
    : [
        "Top 10 products by revenue",
        "Only Germany",
        "Compare it with France",
        "Forecast sales for the next 13 weeks",
        "Show inactivity risk",
        "Show unusual invoices",
        "Monthly orders in Germany",
        "Top 5 products in France by sales",
        "Compare sales in October and November 2011",
      ])
    add($("suggest"), "button", q).onclick = () => {
      $("question").value = q;
      $("ask").requestSubmit();
    };
}
function tab(file) {
  local = file;
  seq++;
  loading++;
  $("retail").hidden = file;
  $("upload").hidden = !file;
  $("metric").hidden = file;
  $("group").hidden = file;
  $("home").classList.toggle("active", !file);
  $("files").classList.toggle("active", file);
  $("results").hidden = true;
  $("kind").selectedIndex = 0;
  suggestions();
  if (!file) {
    HTMLFormElement.prototype.reset.call($("filters"));
    overview();
  } else if (rows.length) aggregate();
  else $("status").textContent = "Choose a file to begin.";
}
$("files").onclick = () => tab(true);
$("home").onclick = () => tab(false);
function cards(items) {
  $("cards").replaceChildren();
  for (let [k, v] of items) {
    let c = add($("cards"), "div", "");
    add(c, "span", k);
    add(c, "b", v);
  }
}
async function overview() {
  let id = ++seq;
  let p = {
    start: $("start").value,
    end: $("end").value,
    country: $("market").value,
  };
  $("status").textContent = "Aggregating sales…";
  $("results").hidden = true;
  try {
    let result = await post("/overview", p);
    if (id !== seq) return;
    d = result;
    source = (p.country || "All markets") + " · " + p.start + " to " + p.end;
    $("status").textContent =
      source +
      " · " +
      fmt(d.n) +
      " sales lines" +
      (p.end > "2011-11-30" ? " · December 2011 is partial" : "");
    if (!d.n) {
      $("status").textContent += " · No matching sales";
      return;
    }
    $("results").hidden = false;
    cards([
      ["Gross sales", gbp(d.total)],
      ["Distinct orders", fmt(d.orders)],
      ["Known customers", fmt(d.customers)],
      ["Avg. order value", gbp(d.total / d.orders)],
    ]);
    $("foot").textContent =
      "Positive quantities and prices, excluding C invoices. Includes postage and repeated lines. Missing customer IDs are excluded from customer counts. Dates with no sales are omitted.";
    draw();
    table();
  } catch (e) {
    if (id === seq) $("status").textContent = e.message;
  }
}
$("filters").onsubmit = (e) => {
  e.preventDefault();
  overview();
};
$("reset").onclick = () => {
  HTMLFormElement.prototype.reset.call($("filters"));
  overview();
};
function draw() {
  if ($("results").hidden) return;
  let time = !local || d.time,
    idx = local ? 1 : $("metric").selectedIndex + 1;
  let points = d.series.slice(0, time ? 120 : 15),
    prefix = !local && idx === 1 ? "£" : "";
  let line = $("kind").value === "Line" || ($("kind").value === "Auto" && time);
  $("heading").textContent =
    (local ? d.title : d.grain + " " + $("metric").value.toLowerCase()) +
    (points.length < d.series.length ? " · first " + points.length : "");
  let css = getComputedStyle(document.body),
    color = (k) => css.getPropertyValue("--" + k).trim();
  let trace = {
    x: points.map((r) => r[0].replaceAll("<", "&lt;")),
    y: points.map((r) => r[idx]),
    type: line ? "scatter" : "bar",
    marker: { color: color("chart"), size: 7 },
    hovertemplate: "%{x}<br>" + prefix + "%{y:,.2f}<extra></extra>",
  };
  if (line)
    Object.assign(trace, {
      mode: "lines+markers",
      fill: "tozeroy",
      fillcolor: "rgba(20,150,125,.11)",
      line: { width: 3 },
    });
  Plotly.react(
    "chart",
    [trace],
    {
      paper_bgcolor: color("paper"),
      plot_bgcolor: color("paper"),
      font: { color: color("dim"), size: 11 },
      margin: { l: 58, r: 16, t: 26, b: 58 },
      xaxis: {
        type: "category",
        automargin: true,
        nticks: 12,
        showgrid: false,
      },
      yaxis: {
        gridcolor: color("line"),
        tickprefix: prefix,
        rangemode: "tozero",
        automargin: true,
      },
      showlegend: false,
    },
    { responsive: true, displayModeBar: false },
  );
}
function table() {
  ranking = local
    ? d.series
    : $("group").selectedIndex
      ? d.products
      : d.markets;
  names = local
    ? [headers[$("dim").value], d.title]
    : [
        $("group").selectedIndex ? "Stock code" : "Market",
        "Gross GBP",
        "Orders",
        "Units",
      ];
  $("rankTitle").textContent =
    (local ? "Grouped values" : names[0] + " ranking") + " · " + ranking.length;
  $("table").replaceChildren();
  let t = add($("table"), "table", "");
  for (let [i, r] of [names, ...ranking.slice(0, 10)].entries()) {
    let tr = add(t, "tr", "");
    for (let v of r)
      add(tr, i ? "td" : "th", typeof v === "number" ? fmt(v) : v);
  }
  if (ranking.length > 10)
    add($("table"), "p", "Showing 10 rows. CSV includes all groups.");
}
$("theme").onclick = () => {
  $("theme").textContent = document.body.classList.toggle("dark")
    ? "◐ Light"
    : "◐ Dark";
  draw();
};
$("metric").onchange = $("kind").onchange = draw;
$("group").onchange = table;
$("png").onclick = () =>
  Plotly.downloadImage("chart", {
    format: "png",
    filename: "retailmind-chart",
    scale: 2,
  });
$("export").onclick = () => {
  let link = document.createElement("a");
  link.download = "groups.csv";
  link.href = URL.createObjectURL(
    new Blob([Papa.unparse([names, ...ranking], { escapeFormulae: true })], {
      type: "text/csv",
    }),
  );
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
const cell = (v) =>
  v instanceof Date
    ? v.toISOString().slice(0, 10)
    : String(
        typeof v === "object" && v !== null
          ? (v.result ?? v.text ?? "")
          : (v ?? ""),
      ).trim();
const numeric = (x) => x !== "" && Number.isFinite(Number(x));
$("file").onchange = async () => {
  let f = $("file").files[0];
  if (!f) return;
  let id = ++loading;
  rows = [];
  $("fields").hidden = $("results").hidden = true;
  clearChat();
  $("status").textContent = "Reading locally…";
  try {
    if (f.size > 10 * 1024 * 1024) throw Error("File exceeds 10 MB.");
    let raw = [];
    if (/\.csv$/i.test(f.name)) {
      let parsed = Papa.parse(await f.text(), {
        skipEmptyLines: "greedy",
        preview: 50002,
      });
      if (parsed.errors.some((x) => x.type === "Quotes"))
        throw Error("Check CSV quotation marks.");
      raw = parsed.data;
    } else if (/\.xlsx$/i.test(f.name)) {
      let book = new ExcelJS.Workbook();
      await book.xlsx.load(await f.arrayBuffer());
      book.worksheets[0].eachRow((r) => raw.push(r.values.slice(1)));
    } else throw Error("Choose CSV or XLSX.");
    if (id !== loading) return;
    if (raw.length < 2 || raw.length > 50001)
      throw Error("Provide 1 to 50,000 data rows.");
    let h = Array.from(raw.shift(), cell);
    if (
      !h.length ||
      h.length > 100 ||
      h.some((x) => !x) ||
      new Set(h).size !== h.length
    )
      throw Error("Provide 1–100 unique, nonempty headers.");
    if (raw.some((r) => r.length > h.length))
      throw Error("A row has more fields than the header.");
    headers = h;
    fileName = f.name;
    rows = raw.map((r) => h.map((_, i) => cell(r[i])));
    let nums = h.map(
      (_, i) =>
        rows.some((r) => numeric(r[i])) &&
        rows.every((r) => !r[i] || numeric(r[i])),
    );
    for (let key of ["dim", "value"]) {
      $(key).replaceChildren();
      h.forEach((name, i) => {
        if (key === "dim" || nums[i]) add($(key), "option", name).value = i;
      });
    }
    let dim = h.findIndex((v, i) => !nums[i]);
    $("dim").selectedIndex = Math.max(0, dim);
    $("agg").selectedIndex = nums.includes(true) ? 0 : 2;
    $("fields").hidden = false;
    aggregate();
  } catch (e) {
    if (id === loading)
      $("status").textContent = "Could not read file. " + e.message;
  }
};
function aggregate() {
  clearChat();
  let g = $("dim").value,
    v = $("value").value;
  if (v === "") $("agg").selectedIndex = 2;
  let op = $("agg").selectedIndex;
  $("value").disabled = op === 2;
  let groups = new Map(),
    valid = 0,
    sum = 0;
  for (let r of rows) {
    if (op !== 2 && !numeric(r[v])) continue;
    let k = r[g] || "(missing)",
      a = groups.get(k) || [0, 0],
      x = op === 2 ? 1 : Number(r[v]);
    a[0] += x;
    a[1]++;
    groups.set(k, a);
    sum += x;
    valid++;
  }
  let series = Array.from(groups, ([k, [s, n]]) => [k, op === 1 ? s / n : s]);
  let time = series.every(([k]) => /^\d{4}-\d\d(-\d\d)?$/.test(k));
  series.sort((a, b) => (time ? a[0].localeCompare(b[0]) : b[1] - a[1]));
  d = {
    series,
    time,
    title: op === 2 ? "Row count" : $("agg").value + " of " + headers[v],
  };
  source = fileName + " · " + d.title + " by " + headers[g];
  $("results").hidden = false;
  $("status").textContent = source;
  cards([
    ["Rows", fmt(rows.length)],
    ["Columns", headers.length],
    ["Groups", series.length],
    [$("agg").value, fmt(op === 1 ? sum / valid : sum)],
  ]);
  $("foot").textContent =
    fmt(valid) +
    " rows used. Blank numeric values are skipped. Blank group labels are marked (missing).";
  draw();
  table();
}
for (let k of ["dim", "value", "agg"]) $(k).onchange = aggregate;
function fileAnswer(q) {
  if (/missing|blank/i.test(q))
    return headers
      .map((h, i) => h + " · " + rows.filter((r) => !r[i]).length + " blank")
      .join("\n");
  if (/summari[sz]e|summary/i.test(q))
    return (
      rows.length +
      " rows, " +
      headers.length +
      " fields. " +
      d.series.length +
      " groups. " +
      $("foot").textContent
    );
  let m = q.match(/^top (\d+) groups$/i);
  if (m && +m[1] > 0 && +m[1] <= 20)
    return [...d.series]
      .sort((a, b) => b[1] - a[1])
      .slice(0, +m[1])
      .map(([k, v]) => k + " · " + fmt(v))
      .join("\n");
  return "Select a grouping and try Top 5 groups, Missing values or Summarise this file.";
}
window.addEventListener("DOMContentLoaded", () =>
  fetch("/config")
    .then((r) => r.json())
    .then((c) => {
      for (let k of c.markets) add($("market"), "option", k);
      $("model").value = c.model;
      tab(false);
    })
    .catch((e) => ($("status").textContent = e.message)),
);
