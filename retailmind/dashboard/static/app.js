const $ = (id) => document.getElementById(id);

async function ask() {
  const question = $("question").value.trim();
  if (question.length < 3) {
    $("status").textContent = "Enter a longer question.";
    return;
  }
  $("status").textContent = "Running analysis…";
  $("askBtn").disabled = true;
  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        use_agents: $("useAgents").checked,
        prefer_llm: $("preferLlm").checked,
      }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    render(data);
    $("status").textContent = `Done via ${data.engine || "pipeline"}.`;
  } catch (err) {
    $("status").textContent = `Error: ${err.message || err}`;
  } finally {
    $("askBtn").disabled = false;
  }
}

function render(data) {
  const report = data.report || {};
  const result = data.result || data;
  $("summary").textContent =
    report.executive_summary || result.summary || "No summary.";
  $("plan").textContent = JSON.stringify(data.plan || result.plan || {}, null, 2);
  const findings = data.findings || [];
  $("findings").innerHTML = findings.map((f) => `<li>${escapeHtml(f)}</li>`).join("") || "<li>None</li>";
  $("rows").textContent = JSON.stringify(result.rows ?? data.rows ?? [], null, 2);

  const chart = data.chart;
  if (chart && window.Plotly) {
    Plotly.newPlot("chart", chart.data || [], chart.layout || {}, { responsive: true, displayModeBar: false });
  } else {
    $("chart").innerHTML = "<p class='lede'>No chart for this result.</p>";
  }
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function exportHtml() {
  const question = $("question").value.trim();
  $("status").textContent = "Exporting HTML report…";
  const res = await fetch("/api/export/html", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, prefer_llm: false, use_agents: true }),
  });
  const data = await res.json();
  $("status").textContent = `Report written: ${data.path}`;
}

async function exportCsv() {
  const question = $("question").value.trim();
  const res = await fetch("/api/export/csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, prefer_llm: false, use_agents: false }),
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "retailmind.csv";
  a.click();
  URL.revokeObjectURL(url);
  $("status").textContent = "CSV download started.";
}

$("askBtn").addEventListener("click", ask);
$("exportBtn").addEventListener("click", exportHtml);
$("csvBtn").addEventListener("click", exportCsv);
document.querySelectorAll(".shortcuts button").forEach((btn) => {
  btn.addEventListener("click", () => {
    $("question").value = btn.getAttribute("data-q");
    ask();
  });
});
