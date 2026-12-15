const $ = (k) => document.getElementById(k),
  area = $("content");
let data,
  tab = 0,
  sku = "",
  basket = "",
  threshold = 70,
  history = false,
  records = [],
  heads = [];
const num = (v, n = 0) =>
  v.toLocaleString("en-GB", {
    maximumFractionDigits: n,
    minimumFractionDigits: n,
  });
const cash = (v) => "£" + num(v),
  pct = (v) => num(v * 100, 1) + "%",
  sum = (a) => a.reduce((u, v) => u + v, 0);
function el(tag, text = "", parent = area, cl = "") {
  let e = document.createElement(tag);
  e.textContent = text;
  e.className = cl;
  parent.append(e);
  return e;
}
function title(t) {
  let d = el("div", "", area, "title");
  el("h2", t, d);
  return d;
}
function pick(parent, label, list, value, fn) {
  let e = el("select", "", parent);
  e.setAttribute("aria-label", label);
  for (let [k, t] of list) el("option", t, e).value = k;
  e.value = value;
  e.onchange = () => {
    fn(e.value);
    render();
  };
}
function cards(items) {
  let d = el("div");
  d.id = "cards";
  for (let [k, v] of items) {
    let c = el("div", "", d);
    el("span", k, c);
    el("b", v, c);
  }
}
function table(label, h, rows) {
  let p = el("div", "", area, "panel");
  el("h2", label, p);
  let t = el("table", "", p);
  for (let [i, row] of [h, ...rows].entries()) {
    let tr = el("tr", "", t);
    for (let v of row) el(i ? "td" : "th", v, tr);
  }
  if (!rows.length) el("p", "No rows meet this filter.", p);
}
function plot(traces, prefix = "") {
  let p = el("div", "", area, "panel");
  let c = el("div", "", p);
  c.id = "chart";
  let css = getComputedStyle(document.body),
    color = (k) => css.getPropertyValue("--" + k).trim();
  Plotly.newPlot(
    c,
    traces,
    {
      paper_bgcolor: color("paper"),
      plot_bgcolor: color("paper"),
      font: { color: color("dim") },
      legend: { orientation: "h", y: 1.2 },
      margin: { l: 64, r: 20, t: 44, b: 49 },
      hovermode: "x unified",
      yaxis: {
        gridcolor: color("line"),
        tickprefix: prefix,
        rangemode: "tozero",
        automargin: true,
      },
      xaxis: { showgrid: false, automargin: true },
    },
    { displayModeBar: false, responsive: true },
  );
}
function forecast() {
  const product = tab === 1;
  const r = product ? data.products[sku] : data.sales,
    f = product ? (x) => num(x) : cash;
  let h = title(product ? "Weekly units by stock code" : "Weekly gross sales");
  if (product)
    pick(
      h,
      "Stock code",
      Object.entries(data.products).map(([k, v]) => [k, k + " · " + v.name]),
      sku,
      (x) => (sku = x),
    );
  pick(
    h,
    "Window",
    [
      ["0", "Forecast · 13 weeks"],
      ["1", "Backtest · 13 weeks"],
    ],
    history ? "1" : "0",
    (v) => (history = v === "1"),
  );
  let loss = r.errors[r.winner][1],
    actual = sum(r.actual.slice(39)),
    bias = sum(r.test) / actual - 1;
  cards([
    [
      history ? "Test period estimate" : "13-week projection",
      f(sum(history ? r.test : r.forecast)),
    ],
    ["Selected model", r.winner],
    ["Test MAE / week", f(loss)],
    ["Test total error", (bias > 0 ? "+" : "") + pct(bias)],
  ]);
  let start = history ? 39 : 52,
    dates = data.dates.slice(start, start + 13),
    pred = history ? r.test : r.forecast;
  let traces = [
    {
      x: data.dates.slice(0, 52),
      y: r.actual,
      name: "Actual",
      line: { color: "#179e89", width: 3 },
      type: "scatter",
      mode: "lines",
    },
    {
      x: dates,
      y: pred,
      name: history ? "Held-out prediction" : "Projection",
      line: { dash: "dash", color: "#e3892d", width: 3 },
      type: "scatter",
      mode: "lines+markers",
    },
  ];
  plot(traces, product ? "" : "£");
  el(
    "div",
    "On the final 13 observed weeks, the selected model " +
      (bias < 0 ? "underestimated" : "overestimated") +
      " the total by " +
      pct(Math.abs(bias)) +
      ". " +
      (r.winner === "Four-week mean" || r.winner === "Last week"
        ? "This baseline repeats a single weekly value. "
        : "") +
      "Only one year is available. Treat the projection as a planning scenario.",
    area,
    "note" + (Math.abs(bias) > 0.2 ? " warn" : ""),
  );
  el(
    "p",
    "Weeks start on Monday. The validation period selects the model with the lowest mean absolute error (MAE). The test period is reserved for evaluation. Errors are in " +
      (product ? "units." : "GBP."),
  );
  table(
    "Model comparison",
    ["Method", "Validation MAE", "Test MAE"],
    Object.entries(r.errors).map(([name, [a, b]]) => [
      name + (name === r.winner ? " • selected" : ""),
      num(a, 2),
      num(b, 2),
    ]),
  );
  heads = [
    "Week starting",
    history ? "Test estimate" : "Forecast",
    ...(history ? ["Observed"] : []),
  ];
  records = dates.map((v, i) => [
    v,
    +pred[i].toFixed(2),
    ...(history ? [+r.actual[39 + i].toFixed(2)] : []),
  ]);
  table(
    history ? "September to December 2011" : "December 2011 to March 2012",
    heads,
    records,
  );
  let labels = [
    "Previous week",
    "Two weeks ago",
    "Four weeks ago",
    "Four-week mean",
    "Eight-week mean",
    "Base value",
  ];
  table(
    "XGBoost explanation · week of 5 Dec 2011",
    ["TreeSHAP term", "Contribution"],
    r.shap.map((v, i) => [labels[i], num(v, 2)]),
  );
  el(
    "p",
    "Contributions plus the base value give the XGBoost estimate of " +
      num(r.xgb, 2) +
      ". This explanation applies only to XGBoost, even when a different model wins.",
  );
}
function customers() {
  let r = data.risk;
  if (tab === 2) {
    title("Customer segments · 90-day RFM");
    el(
      "p",
      "K-means groups identified customers using days since last purchase, distinct invoice count and gross spend. Each row reports medians and a mean inactivity score.",
    );
    heads = [
      "Segment",
      "Customers",
      "Days since purchase",
      "Invoices",
      "Gross GBP",
      "Mean risk",
    ];
    records = r.segments;
    let labels = records.map((v) => v[0]);
    plot([
      {
        type: "bar",
        x: labels,
        y: records.map((v) => v[1]),
        marker: { color: ["#138675", "#2a9fa2", "#e39439", "#8977c8"] },
        name: "Customers",
      },
    ]);
    table(
      "Segment profiles",
      heads,
      records.map(([k, n, r, f, m, p]) => [k, num(n), r, f, cash(m), pct(p)]),
    );
    el(
      "p",
      "Segments are ordered by median spending. They describe these customers only. Group numbers can change after retraining.",
    );
    return;
  }
  let h = title("No purchase in the next 30 days");
  pick(
    h,
    "Minimum risk",
    [0, 50, 60, 70, 80, 90].map((v) => [String(v), "At least " + v + "%"]),
    String(threshold),
    (x) => (threshold = Number(x)),
  );
  records = r.records.filter((v) => v[5] >= threshold / 100);
  heads = [
    "Customer ID",
    "Segment",
    "Recency days",
    "Invoices",
    "Spend GBP",
    "Risk",
  ];
  cards([
    ["Above threshold", num(records.length)],
    ["Eligible IDs", num(r.records.length)],
    ["Selected model", r.winner],
    ["Test ROC AUC", num(r.scores[r.winner][2], 3)],
  ]);
  el(
    "div",
    "Inactivity means no qualifying purchase from 5 Dec 2011 to 3 Jan 2012. Scores are estimates for customers active in the previous 90 days, not confirmed churn.",
    area,
    "note",
  );
  table(
    "Model validation",
    ["Method", "Validation Brier", "Test Brier", "Test ROC AUC"],
    Object.entries(r.scores).map(([k, v]) => [k, ...v.map((x) => num(x, 5))]),
  );
  el(
    "p",
    "Lower Brier scores are better. Selection uses October. The November test includes " +
      num(r.testSize) +
      " customers. ROC AUC measures ranking, with 0.5 representing chance.",
  );
  table(
    "Highest scores · first 20",
    heads,
    records
      .slice(0, 20)
      .map(([k, g, r, f, m, p]) => [k, g, r, f, num(m, 2), pct(p)]),
  );
}
function flags() {
  title("Unusual invoices");
  cards([
    ["Flagged invoices", num(data.flags.length)],
    ["Invoices reviewed", num(data.invoices)],
    ["Share flagged", pct(data.flags.length / data.invoices)],
    ["Method", "Isolation Forest"],
  ]);
  el(
    "div",
    "A review flag indicates an unusual combination of units, gross value and line count. Check bulk purchases or corrections before drawing conclusions.",
    area,
    "note",
  );
  heads = ["Invoice", "Date", "Units", "Gross GBP", "Lines", "Score"];
  records = data.flags;
  table(
    "Highest anomaly scores · first 25",
    heads,
    records
      .slice(0, 25)
      .map(([k, d, q, v, n, s]) => [k, d, num(q), num(v, 2), n, num(s, 4)]),
  );
  el(
    "p",
    "The model is configured to flag roughly 1% of invoices. Scores are relative, not probabilities of fraud.",
  );
}
function pairs() {
  let h = title("Frequently purchased together");
  let names = new Map(data.rules.map((r) => [r[0], r[1]]));
  pick(
    h,
    "Basket item",
    [...names].map(([k, v]) => [k, k + " · " + v]),
    basket,
    (x) => (basket = x),
  );
  records = data.rules.filter((r) => r[0] === basket);
  heads = [
    "From",
    "Name",
    "To",
    "Paired name",
    "Joint baskets",
    "Confidence",
    "Lift",
  ];
  let a = records[0];
  el(
    "div",
    pct(a[5]) +
      " of baskets containing " +
      a[0] +
      " also contained " +
      a[2] +
      ". This is " +
      num(a[6], 2) +
      " times its overall basket frequency.",
    area,
    "note",
  );
  table(
    "Pair suggestions · first 20",
    ["Stock code", "Paired item", "Joint baskets", "Confidence", "Lift"],
    records
      .slice(0, 20)
      .map((r) => [r[2], r[3], r[4], pct(r[5]), num(r[6], 2)]),
  );
  el(
    "p",
    "Based on " +
      num(data.baskets) +
      " invoices containing digit-leading stock codes. Only the 120 most frequent codes and pairs seen in at least 40 baskets are considered. Lift above 1 indicates positive association.",
  );
}
function render() {
  if ($("chart")) Plotly.purge("chart");
  area.replaceChildren();
  Array.from($("tabs").children).forEach(
    (b, i) => (b.className = i === tab ? "active" : ""),
  );
  if (tab < 2) forecast();
  else if (tab < 4) customers();
  else if (tab === 4) flags();
  else pairs();
  el(
    "p",
    "CSV exports all " +
      records.length +
      " rows of the active result. Rates are exported as fractions.",
  );
}
$("theme").onclick = () => {
  $("theme").textContent = document.body.classList.toggle("dark")
    ? "◐ Light"
    : "◐ Dark";
  if (data) render();
};
$("download").onclick = () => {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([Papa.unparse([heads, ...records], { escapeFormulae: true })], {
      type: "text/csv",
    }),
  );
  a.download =
    "retailmind-" +
    [
      "sales",
      "units-" + sku,
      "segments",
      "risk",
      "anomalies",
      "pairs-" + basket,
    ][tab] +
    ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
fetch("/snapshot.json")
  .then((r) => r.json())
  .then((d) => {
    data = d;
    sku = Object.keys(data.products)[0];
    basket = data.rules[0][0];
    [
      "Sales forecast",
      "Product demand",
      "Segments",
      "Inactivity risk",
      "Anomalies",
      "Basket pairs",
    ].forEach(
      (v, i) =>
        (el("button", v, $("tabs")).onclick = () => {
          tab = i;
          render();
        }),
    );
    render();
    $("download").disabled = false;
  })
  .catch((e) => (area.textContent = "Check snapshot.json. " + e.message));
