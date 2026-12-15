const $ = (id) => document.getElementById(id),
  add = (p, t, v) => {
    let x = document.createElement(t);
    x.textContent = v;
    p.append(x);
    return x;
  };
let threads = [],
  ticket = "",
  version = 0;
function note() {
  $("help").textContent = $("market").value
    ? "Single markets use the sales brief with a stock-code breakdown."
    : $("template").value === "brief"
      ? "Sales, invoice statistics and market changes."
      : "Includes a separate all-market model snapshot through 4 Dec 2011.";
}
function changed() {
  version++;
  ticket = "";
  $("result").hidden = true;
  $("status").textContent = "Update the preview to apply your settings.";
  note();
}
async function request(body) {
  const r = await fetch("/report", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw Error((await r.json()).error);
  return r;
}
async function preview() {
  changed();
  let id = version;
  $("status").textContent = "Checking invoices and preparing report…";
  $("preview").disabled = true;
  try {
    let payload = {
      title: $("name").value,
      a: $("a").value,
      b: $("b").value,
      market: $("market").value,
      theme: $("theme").value,
      template: $("template").value,
      ai: $("ai").checked,
      turns: threads[$("thread").value]?.turns || [],
    };
    let data = await (await request(payload)).json();
    if (id !== version) return;
    ticket = data.ticket;
    $("status").textContent = data.mode;
    for (let k of ["hero", "facts", "inside"]) $(k).replaceChildren();
    add($("hero"), "h2", data.title);
    add($("hero"), "p", data.scope);
    add(
      $("hero"),
      "b",
      (data.growth > 0 ? "+" : "") + (data.growth * 100).toFixed(1) + "%",
    );
    add(
      $("hero"),
      "p",
      "Gross sales change · " +
        data.delta.toLocaleString("en-GB", {
          style: "currency",
          currency: "GBP",
        }),
    );
    add($("facts"), "h2", "Executive summary");
    data.summary.forEach((s) => add($("facts"), "p", s));
    add($("facts"), "strong", data.action);
    $("contents").textContent =
      data.pages.length + " pages · " + data.tabs.length + " worksheets";
    data.pages.forEach((s, i) => add($("inside"), "span", i + 1 + "  /  " + s));
    $("sheets").textContent = data.tabs.join(" · ");
    $("result").hidden = false;
  } catch (e) {
    $("status").textContent = e.message;
  } finally {
    $("preview").disabled = false;
  }
}
document.querySelectorAll("[data-ext]").forEach(
  (btn) =>
    (btn.onclick = async () => {
      let ext = btn.dataset.ext,
        id = version;
      btn.disabled = true;
      try {
        const blob = await (await request({ ticket, ext })).blob();
        if (version !== id) return;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "RetailMind." + ext;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      } catch (e) {
        $("status").textContent = e.message;
      } finally {
        btn.disabled = false;
      }
    }),
);
async function init() {
  let c = await (await fetch("/config")).json();
  for (let k of c.markets) add($("market"), "option", k);
  for (let key of ["a", "b"])
    for (let n = 0; n < 12; n++)
      add(
        $(key),
        "option",
        n ? "2011-" + String(n).padStart(2, "0") : "2010-12",
      );
  $("a").value = "2011-10";
  $("b").value = "2011-11";
  try {
    threads = JSON.parse(localStorage.getItem("retailmind.threads.v7")).threads;
    threads.forEach((t, i) => {
      if (t.turns.length)
        add(
          $("thread"),
          "option",
          i + 1 + " · " + t.turns[0].q.slice(0, 40),
        ).value = i;
    });
  } catch (e) {}
  $("ai").disabled = !c.model;
  $("model").textContent = c.model
    ? c.model + " · Only aggregate facts go to the model."
    : "Offline mode. Start an AI launcher to enable local ranking.";
  document
    .querySelectorAll("aside input,aside select")
    .forEach((v) => (v.oninput = changed));
  $("preview").onclick = preview;
  preview();
}
init().catch((e) => ($("status").textContent = e.message));
