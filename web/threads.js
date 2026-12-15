// Retail conversations are stored only in this browser profile.
const storageKey = "retailmind.threads.v7";
const emptyThread = () => ({ memory: {}, turns: [] });
let book = { active: 0, threads: [emptyThread()] };
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  if (saved?.threads?.[saved.active]?.turns) book = saved;
} catch (e) {}
const current = () => book.threads[book.active];
function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(book));
    $("saved").textContent = "Saved in this browser · 30 turns per chat";
  } catch (e) {
    $("saved").textContent =
      "Storage unavailable. Changes may disappear after reload.";
  }
}
function context() {
  let p = current().memory.plan;
  $("context").textContent = p
    ? [
        p.metric,
        p.group,
        p.country || "All markets",
        p.period || "All dates",
        p.limit ? "Top " + p.limit : "",
        p.over_gbp ? "Over £" + p.over_gbp : "",
        p.inactive_months ? p.inactive_months + " months inactive" : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "No active filters";
}
function renderTurn(turn, last) {
  const c = $("chat");
  add(c, "div", turn.q).className = "user";
  let box = add(c, "div", turn.message);
  if (turn.pair) {
    let wrap = add(box, "section", "");
    wrap.className = "match";
    let t = add(wrap, "table", "");
    for (let [i, row] of [
      [turn.dimension, ...turn.pair, "Δ"],
      ...turn.aligned,
    ].entries()) {
      let tr = add(t, "tr", "");
      row.forEach((v, j) =>
        add(
          tr,
          i ? "td" : "th",
          i && j ? (turn.money ? (v < 0 ? "−" + gbp(-v) : gbp(v)) : fmt(v)) : v,
        ),
      );
    }
    add(box, "button", "↓ Comparison CSV").onclick = () => {
      let csv = Papa.unparse(
        [[turn.dimension, ...turn.pair, "Difference"], ...turn.aligned],
        { escapeFormulae: true },
      );
      let a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = "market-comparison.csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
  }
  if (turn.details) {
    let el = add(box, "details", "");
    add(el, "summary", "How this was calculated");
    add(el, "span", turn.details);
  }
  if (last)
    for (let value of turn.choices || [])
      add(box, "button", value).onclick = () => submitText(value);
}
function submitText(value) {
  $("question").value = value;
  $("ask").requestSubmit();
}
function showThread() {
  clearChat();
  $("threads").hidden = local;
  $("expand").hidden = local;
  if (local) return;
  let select = $("thread");
  select.replaceChildren();
  book.threads.forEach(
    (t, i) =>
      (add(
        select,
        "option",
        i + 1 + " · " + (t.turns[0]?.q.slice(0, 45) || "New conversation"),
      ).value = i),
  );
  select.selectedIndex = book.active;
  current().turns.forEach((t, i) =>
    renderTurn(t, i === current().turns.length - 1),
  );
  $("ideas").open = !current().turns.length;
  context();
  $("chat").scrollTop = $("chat").scrollHeight;
}
function changeThread() {
  save();
  showThread();
}
$("thread").onchange = () => {
  book.active = $("thread").selectedIndex;
  changeThread();
};
$("new").onclick = () => {
  if (book.threads.length >= 10) {
    alert("Delete a chat before creating another. The limit is 10.");
    return;
  }
  book.active = book.threads.push(emptyThread()) - 1;
  changeThread();
};
$("delete").onclick = () => {
  if (!confirm("Delete the selected retail conversation and its filters?"))
    return;
  book.threads.splice(book.active, 1);
  if (!book.threads.length) book.threads.push(emptyThread());
  book.active = 0;
  changeThread();
};
$("clear").onclick = () => {
  if (local) {
    clearChat();
    return;
  }
  if (!confirm("Clear messages and filters from this conversation?")) return;
  book.threads[book.active] = emptyThread();
  changeThread();
};
$("expand").onclick = () => {
  let on = document.body.classList.toggle("wideChat");
  $("expand").textContent = on ? "Collapse" : "Expand";
  window.dispatchEvent(new Event("resize"));
  $("chat").scrollTop = $("chat").scrollHeight;
};
function summarise(q, r) {
  if (r.clarify) return { q, message: r.clarify, choices: r.choices };
  let lines = [
    r.mode || "Preset report",
    r.recovered ? "Recovered after a database retry." : "",
  ];
  if (r.eda) lines.push(...r.facts);
  else {
    lines.push(r.title, r.note);
    if (!r.aligned) {
      lines.push(...(r.facts || []));
      let count = Math.min(100, r.plan?.limit || 5);
      for (let [k, v] of r.rows.slice(0, count))
        lines.push(k + " · " + (r.label.includes("GBP") ? gbp(v) : fmt(v)));
      if (r.rows.length > count)
        lines.push("Showing " + count + " of " + r.rows.length + " rows");
    }
  }
  let details = [
    ...(r.trace || []).map(([k, t, s]) => k + " · " + t + " (" + s + "s)"),
    ...(r.sql || r.eda.sql),
  ].join("\n");
  return {
    q,
    message: lines.filter(Boolean).join("\n"),
    details,
    pair: r.pair,
    dimension: r.plan?.group,
    aligned: r.aligned?.slice(0, 100),
    money: r.label === "GBP",
  };
}
$("ask").onsubmit = async (e) => {
  e.preventDefault();
  let q = $("question").value.trim(),
    btn = $("ask").querySelector("button");
  if (!q || btn.disabled) return;
  let id = ++chatId,
    chat = $("chat");
  $("question").value = "";
  btn.disabled = true;
  add(chat, "div", q).className = "user";
  let reply = add(chat, "div", "Running…");
  chat.scrollTop = chat.scrollHeight;
  try {
    if (local) {
      reply.textContent = rows.length
        ? source + "\n" + fileAnswer(q)
        : "Select a file first.";
      return;
    }
    let r = await post("/chat", {
      q,
      model: $("model").value,
      memory: current().memory,
    });
    if (id !== chatId) return;
    let turn = summarise(q, r);
    current().memory = r.memory;
    current().turns.push(turn);
  } catch (err) {
    if (id !== chatId) return;
    if (local) {
      reply.textContent = err.message;
      return;
    }
    current().turns.push({
      q,
      message: err.message + " Previous context retained.",
    });
  } finally {
    if (id === chatId) {
      btn.disabled = false;
      if (!local) {
        current().turns = current().turns.slice(-30);
        changeThread();
      }
      chat.scrollTop = chat.scrollHeight;
    }
  }
};
$("question").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("ask").requestSubmit();
  }
};
