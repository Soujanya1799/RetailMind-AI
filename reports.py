"""Build all exports from one reconciled, read-only report snapshot."""

from pathlib import Path
from contextlib import closing
from datetime import date
import calendar, json, statistics, io, zipfile, re
import analyst, team, dashboard

ROOT = Path(__file__).resolve().parent
MONTHS = ["2010-12"] + [f"2011-{i:02}" for i in range(1, 12)]
SOURCE = "D. Chen (2015), Online Retail, UCI • doi.org/10.24432/C5BW33 • CC BY 4.0"


def gb(n):
    return f"£{n:,.2f}"


def signed(n):
    return ("+" if n > 0 else "-" if n < 0 else "") + gb(abs(n))


def clean(s):
    return re.sub(r"\s+", " ", str(s)).strip()


def month(m, c):
    first = date.fromisoformat(m + "-01")
    end = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    d = dashboard.overview(first.isoformat(), end.isoformat(), c)
    if not d["orders"]:
        raise ValueError("No sales in " + m + ". Choose another month or market.")
    with closing(analyst.connect()) as db:
        vals = [
            r[0] / 100
            for r in db.execute(
                "SELECT sum(pence) FROM lines WHERE "
                + team.SALE
                + " AND InvoiceDate LIKE ? AND (?='' OR Country=?) GROUP BY InvoiceNo",
                (m + "-%", c, c),
            )
        ]
    if len(vals) != d["orders"] or abs(sum(vals) - d["total"]) > 0.005:
        raise ValueError("Invoice totals failed reconciliation.")
    return [
        m,
        d["total"],
        d["orders"],
        d["total"] / d["orders"],
        statistics.median(vals),
        d["customers"],
        d["units"],
    ], d


def build(cfg):
    a, b = cfg.get("a", "2011-10"), cfg.get("b", "2011-11")
    c = cfg.get("market", "")
    if a not in MONTHS or b not in MONTHS or a >= b:
        raise ValueError("Select two complete months in chronological order.")
    title = clean(cfg.get("title", "Sales review")) or "Sales review"
    if len(title) > 48:
        raise ValueError("Use a title of at most 48 characters.")
    x, left = month(a, c)
    y, right = month(b, c)
    scope = f"{c or 'All markets'}   /   {a} to {b}"
    delta = y[1] - x[1]
    growth = delta / x[1]
    dim = "products" if c else "markets"
    key = "Stock code" if c else "Market"
    l, r = [{row[0]: row[1] for row in z[dim]} for z in (left, right)]
    parts = [
        [k, l.get(k, 0), r.get(k, 0), round(r.get(k, 0) - l.get(k, 0), 2)]
        for k in l.keys() | r.keys()
    ]
    parts.sort(key=lambda v: (-abs(v[3]), v[0]))
    if abs(sum(t[3] for t in parts) - delta) > 0.005:
        raise ValueError("Contribution totals failed reconciliation.")
    lead = parts[0]
    count_effect = (y[2] - x[2]) * x[3]
    value_effect = delta - count_effect
    facts = {
        "volume": f"Order count moved from {x[2]:,} to {y[2]:,} ({y[2] / x[2] - 1:+.1%}).",
        "basket": f"Average order value moved from {gb(x[3])} to {gb(y[3])} ({y[3] / x[3] - 1:+.1%}).",
        "mix": f"{lead[0]} had the largest absolute change at {signed(lead[3])}.",
    }
    choice = (
        team.model_choice(
            "Choose the lead for an executive sales review. Prioritise the most material change. "
            + str(facts),
            list(facts),
        )
        if cfg.get("ai")
        else None
    )
    first = choice or ("volume" if abs(count_effect) >= abs(value_effect) else "basket")
    mode = (
        "Qwen selected the lead"
        if choice
        else ("Offline fallback" if cfg.get("ai") else "Rule-based summary")
    )
    summary = [facts[first]] + [v for k, v in facts.items() if k != first]
    action = (
        "Check staffing and fulfilment capacity against the higher order count."
        if y[2] > x[2]
        else "Review repeat purchases and order frequency before changing prices."
    )
    if y[3] < x[3]:
        action += " Review the product mix behind smaller orders."
    pages = []
    sheets = {}

    def page(tag, heading, description, rows, comment, scope=scope, bars=False):
        pages.append(
            dict(
                tag=tag,
                heading=heading,
                description=description,
                rows=rows,
                comment=comment,
                scope=scope,
                bars=bars,
            )
        )

    def sheet(name, cols, rows):
        sheets[name] = [cols, *rows]

    page(
        "Executive summary",
        title,
        f"Gross sales changed by {growth:+.1%}, from {gb(x[1])} to {gb(y[1])}.",
        [["Sales change", signed(delta)], ["Orders", f"{y[2]:,}"], ["Average order", gb(y[3])]],
        " ".join(summary) + " " + action,
    )
    sheet(
        "Summary",
        ["Report", title],
        [
            ["Scope", scope],
            ["Summary method", mode],
            ["Gross sales change GBP", delta],
            ["Growth", growth],
            *[[k, t] for k, t in zip(["Lead", "Finding", "Finding"], summary)],
            ["Next step", action],
            ["Source", SOURCE],
            [
                "Definition",
                "Positive quantity and price, excluding C invoices. Postage and repeated lines retained.",
            ],
        ],
    )
    sheet(
        "Sales",
        ["Month", "Gross GBP", "Orders", "Mean GBP", "Median GBP", "Known buyers", "Units"],
        [x, y],
    )
    sheet("Changes", [key, a + " GBP", b + " GBP", "Change GBP"], parts)
    daily = [[k, *v] for z in (left, right) for k, *v in z["series"]]
    sheet("Daily", ["Day", "Gross GBP", "Orders", "Units"], daily)
    page(
        "Sales analysis",
        "Order volume and basket size",
        "The calculation holds the earlier average order value fixed for the volume effect, then applies the change in basket size to the later order count.",
        [
            ["Volume effect", signed(count_effect)],
            ["Basket effect", signed(value_effect)],
            ["Net change", signed(delta)],
        ],
        f"The median invoice moved from {gb(x[4])} to {gb(y[4])}. Known buyers moved from {x[5]:,} to {y[5]:,}. These figures describe the change without identifying its cause.",
    )
    page(
        "Contribution analysis",
        "Largest changes by " + key.lower(),
        f"The remaining {max(len(parts) - 6, 0)} groups contributed {signed(delta - sum(v[3] for v in parts[:6]))} in total.",
        [[v[0], v[3]] for v in parts[:6]],
        "Gross purchases include postage and repeated lines. Returns are excluded. Review large changes against invoices before acting.",
        bars=True,
    )
    full = cfg.get("template", "management") == "management" and not c
    if full:
        s = json.loads((ROOT / "snapshot.json").read_text(encoding="utf8"))
        global_scope = "All markets   /   6 Dec 2010 to 4 Dec 2011   /   historical model snapshot"
        f = s["sales"]
        w = f["winner"]
        actual = sum(f["actual"][39:])
        estimate = sum(f["test"])
        page(
            "Forecast validation",
            "How well did the forecast hold up?",
            f"{w} won on validation. Its 13-week estimate was {estimate / actual - 1:+.1%} off the observed total in the final test period.",
            [
                ["Observed", gb(actual)],
                ["Estimated", gb(estimate)],
                ["Weekly error", gb(f["errors"][w][1])],
            ],
            f"The 13-week scenario starting 5 Dec 2011 totals {gb(sum(f['forecast']))}. With just one year of sales, check seasonal demand before committing inventory. Weekly error is mean absolute error.",
            global_scope,
        )
        sheet(
            "Models",
            ["Method", "Validation MAE GBP", "Test MAE GBP"],
            [[k, *v] for k, v in f["errors"].items()],
        )
        sheet(
            "Forecast",
            ["Week starting", "Actual GBP", "Test GBP", "Projected GBP"],
            [
                [
                    k,
                    f["actual"][i] if i < 52 else None,
                    f["test"][i - 39] if 39 <= i < 52 else None,
                    f["forecast"][i - 52] if i >= 52 else None,
                ]
                for i, k in enumerate(s["dates"])
            ],
        )
        risk = s["risk"]
        seg = risk["segments"]
        page(
            "Customer segments",
            "Recent buyers by segment",
            f"{len(risk['records']):,} identified customers purchased in the last 90 days. Segments are ordered by median spend.",
            [[v[0], v[1]] for v in seg],
            f"{risk['winner']} estimates the chance of no purchase in the next 30 days. The highest segment average was {max(v[-1] for v in seg):.1%}. Check purchase cadence before targeting customers.",
            global_scope,
            True,
        )
        sheet(
            "Segments",
            ["Segment", "Buyers", "Median days", "Median orders", "Median GBP", "Mean risk"],
            seg,
        )
        flags = s["flags"]
        page(
            "Invoice review",
            "Unusual orders worth checking",
            f"Isolation Forest flagged {len(flags):,} of {s['invoices']:,} invoices. The following invoices have the highest anomaly scores.",
            [[v[0], gb(v[3])] for v in flags[:3]],
            "Review units, line counts and order history. The detector flags roughly 1% of invoices by design. Scores do not establish fraud.",
            global_scope,
        )
        sheet("Flags", ["Invoice", "Date", "Units", "Gross GBP", "Lines", "Score"], flags)
        sheet(
            "Model scope",
            ["Coverage", "All markets, 6 Dec 2010 through 4 Dec 2011"],
            [
                ["Test period", "Final 13 observed weeks. MAE measures mean absolute error."],
                ["Projection", "13 weeks from 5 Dec 2011. Historical scenario only."],
                [
                    "Customers",
                    "Known IDs active in the final 90 days. Risk is estimated 30-day inactivity.",
                ],
                ["Flags", "Isolation Forest review queue. No fraud labels."],
            ],
        )
    turns = cfg.get("turns", [])
    if turns:
        if not isinstance(turns, list) or len(turns) > 30:
            raise ValueError("Select one conversation of up to 30 turns.")
        log = []
        for i, t in enumerate(turns, 1):
            msg = str(t["message"])
            if t.get("aligned"):
                msg += "\n" + json.dumps([t.get("pair"), t["aligned"]], ensure_ascii=False)
            for j in range(0, max(1, len(msg)), 20000):
                log.append([i, clean(t["q"]), msg[j : j + 20000]])
        sheet("Conversation", ["Turn", "Question", "Saved response"], log)
        for t in turns[-3:]:

            def excerpt(v, n):
                v = clean(v)
                return v if len(v) <= n else v[: n - 3] + "..."

            page(
                "Conversation appendix",
                "Saved analyst exchange",
                excerpt(t["q"], 125),
                [],
                excerpt(t["message"], 380),
                "Saved chat   /   original filters may differ   /   excerpt",
            )
    return dict(
        pages=pages,
        sheets=sheets,
        mode=mode,
        scope=scope,
        summary=summary,
        action=action,
        title=title,
        color="235492" if cfg.get("theme") == "blue" else "10695E",
        growth=growth,
        delta=delta,
    )


def document(report, kind):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from pptx import Presentation
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_AUTO_SIZE

    buf = io.BytesIO()
    pdf = kind == "pdf"
    if pdf:
        canvas = Canvas(buf, pagesize=(960, 540))
        canvas.setTitle(report["title"])
    else:
        deck = Presentation()
        deck.slide_width = Pt(960)
        deck.slide_height = Pt(540)
    ink = "142F40"
    muted = "405A67"
    accent = report["color"]
    light = "EAF2F5"

    def box(x, y, w, h, c):
        if pdf:
            canvas.setFillColor(HexColor("#" + c))
            canvas.rect(x, 540 - y - h, w, h, fill=1, stroke=0)
        else:
            rect = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(x), Pt(y), Pt(w), Pt(h))
            rect.fill.solid()
            rect.fill.fore_color.rgb = RGBColor.from_string(c)
            rect.line.fill.background()
            rect.shadow.inherit = False

    def text(x, y, s, size=16, c=ink, bold=False, width=850, lines=1):
        font = "Helvetica-Bold" if bold else "Helvetica"
        v = clean(s)
        if pdf:
            v = v.encode("cp1252", "replace").decode("cp1252")

        def wrap(sz):
            out = []
            line = ""
            for word in v.split():
                if stringWidth(line + " " + word, font, sz) > width * 0.95 and line:
                    out.append(line)
                    line = ""
                while stringWidth(word, font, sz) > width * 0.95:
                    j = max(1, int(len(word) * width * 0.90 / stringWidth(word, font, sz)))
                    out.append(word[:j])
                    word = word[j:]
                line = (line + " " + word).strip()
            return out + [line]

        while len(wrap(size)) > lines and size > 9:
            size -= 0.5
        for line in wrap(size)[:lines]:
            if pdf:
                canvas.setFont(font, size)
                canvas.setFillColor(HexColor("#" + c))
                canvas.drawString(x, 540 - y - size, line)
            else:
                tf = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(size * 1.35)).text_frame
                tf.margin_left = tf.margin_top = tf.margin_bottom = tf.margin_right = 0
                tf.auto_size = MSO_AUTO_SIZE.NONE
                tf.word_wrap = False
                run = tf.paragraphs[0].add_run()
                run.text = line
                run.font.name = "Arial"
                run.font.size = Pt(size)
                run.font.bold = bold
                run.font.color.rgb = RGBColor.from_string(c)
            y += size * 1.3

    for i, p in enumerate(report["pages"], 1):
        if not pdf:
            slide = deck.slides.add_slide(deck.slide_layouts[6])
        box(0, 0, 960, 7, accent)
        text(46, 25, "RETAILMIND    /    " + p["tag"].upper(), 12, accent, True)
        text(855, 25, f"{i:02} / {len(report['pages']):02}", 12, muted, width=90)
        text(46, 55, p["heading"], 32, ink, True)
        text(46, 103, p["scope"], 14, muted)
        text(46, 136, p["description"], 18, ink, False, 860, 2)
        if p["bars"]:
            peak = max(1, max(abs(v) for k, v in p["rows"]))
            for n, (k, v) in enumerate(p["rows"]):
                y = 200 + n * 30
                text(46, y, k, 14, ink, True, 207)
                box(270, y + 4, 420, 12, light)
                if v:
                    box(270, y + 4, 420 * abs(v) / peak, 12, accent if v >= 0 else "B74D32")
                text(
                    709,
                    y,
                    signed(v) if p["tag"] == "Contribution analysis" else f"{v:,} buyers",
                    14,
                    ink,
                    True,
                    210,
                )
        elif p["rows"]:
            for n, (label, v) in enumerate(p["rows"]):
                x = 46 + 294 * n
                box(x, 211, 277, 126, accent if not n else light)
                text(x + 16, 230, label, 15, "FFFFFF" if not n else muted, False, 245)
                text(x + 16, 263, v, 27, "FFFFFF" if not n else ink, True, 245)
        y = 390 if p["bars"] else 365 if p["rows"] else 205
        text(46, y, "SAVED RESPONSE" if not p["rows"] else "MANAGEMENT NOTE", 11, accent, True)
        text(
            46,
            y + 20,
            p["comment"],
            16,
            ink,
            False,
            866,
            3 if p["bars"] else 5 if p["rows"] else 11,
        )
        box(46, 491, 867, 1, "CBDADD")
        text(46, 501, SOURCE, 10, muted, width=615)
        text(705, 501, report["mode"], 10, muted, width=220)
        if pdf:
            canvas.showPage()
    if pdf:
        canvas.save()
    else:
        deck.save(buf)
    return buf.getvalue()


def workbook(report):
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    header = book.add_format(
        dict(bg_color="#" + report["color"], font_color="white", bold=True, valign="vcenter")
    )
    money = book.add_format({"num_format": '"£"#,##0.00;[Red]("£"#,##0.00)'})
    rate = book.add_format({"num_format": "0.00%"})
    wrap = book.add_format(dict(text_wrap=True, valign="vcenter"))
    for name, rows in report["sheets"].items():
        ws = book.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.freeze_panes(1, 1)
        ws.set_row(0, 30)
        ws.set_column(0, len(rows[0]) - 1, 21)
        ws.set_column(0, 0, 30)
        if name in ("Summary", "Model scope", "Conversation"):
            ws.set_column(1, 2, 75)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                fmt = None
                if not i:
                    fmt = header
                elif name in ("Summary", "Model scope", "Conversation") and isinstance(v, str):
                    fmt = wrap
                    ws.set_row(i, 60 if name != "Conversation" else 120)
                elif rows[0][j] == "Mean risk" or row[0] == "Growth":
                    fmt = rate
                elif "GBP" in rows[0][j] or row[0] == "Gross sales change GBP":
                    fmt = money
                if i and name == "Changes" and j == 3:
                    ws.write_formula(i, j, f"=ROUND(C{i + 1}-B{i + 1},2)", money, v)
                elif i and name == "Sales" and j == 3:
                    ws.write_formula(i, j, f"=B{i + 1}/C{i + 1}", money, v)
                else:
                    ws.write(i, j, v, fmt)
        if name not in ("Summary", "Model scope"):
            ws.autofilter(0, 0, len(rows) - 1, len(rows[0]) - 1)
        if name in ("Daily", "Forecast", "Sales"):
            chart = book.add_chart({"type": "column" if name == "Sales" else "line"})
            for j in range(1, 4 if name == "Forecast" else 2):
                chart.add_series(
                    {
                        "name": [name, 0, j],
                        "categories": [name, 1, 0, len(rows) - 1, 0],
                        "values": [name, 1, j, len(rows) - 1, j],
                        "fill": {"color": "#" + report["color"]},
                        "line": {"color": ["#" + report["color"], "#BA512E", "#4965BC"][j - 1]},
                    }
                )
            chart.set_title({"name": name + " • gross sales (GBP)"})
            ws.insert_chart("A6" if name == "Sales" else "F2", chart)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
        ws.repeat_rows(0)
    book.close()
    return buf.getvalue()


def export(r, kind):
    if kind in ("pdf", "pptx"):
        return document(r, kind)
    if kind == "xlsx":
        return workbook(r)
    if kind != "zip":
        raise ValueError("Unknown format.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ext in ("pdf", "pptx", "xlsx"):
            z.writestr("RetailMind." + ext, export(r, ext))
    return buf.getvalue()
