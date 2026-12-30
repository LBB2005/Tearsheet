"""The report downloads (export/, docs/superpowers/specs/2026-11-08-report-downloads-design.md):
the PDF's print page, the slide deck and the Excel workbook, each made from a saved report with
no AI. Every number and quote must be the saved report's, every file must carry the label, and
making them must never write to the store."""

from __future__ import annotations

import base64
import html
import io
import json

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from tearsheet import METHOD_CODE_VERSION, config
from tearsheet.export import data as export_data
from tearsheet.export import deck, pdf, style, workbook
from tearsheet.export.data import LABEL
from tearsheet.protocol import ExportResult
from tearsheet.wording import PRICES_LINE
from tests.test_pipeline import COMPANY, FakeData, company_facts
from tests.test_protocol import Harness, run
from tests.test_server_lookups import _one_report


def _report(tmp_path, *, facts: bool = True, data_cls=FakeData) -> tuple[Harness, dict]:
    """One saved report from the engine's fakes (company T0). With `facts`, the run's SEC
    company facts are put in the raw store too, as a live run stores them, for the workbook's
    Financials tab."""
    h = Harness(tmp_path, data_cls=data_cls)

    async def go():
        return await _one_report(h)

    ready = run(go())
    if facts:
        row = h.server.db.conn.execute(
            "SELECT u.run_id, u.cik FROM reports r JOIN runs u USING (run_id) WHERE r.report_id = ?",
            (ready["report_id"],),
        ).fetchone()
        h.server.rawstore.put(
            json.dumps(company_facts(row[1] - 1000)).encode(),
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{row[1]:010d}.json",
            "sec",
            "application/json",
            row[0],
        )
    return h, ready


def _export(h: Harness, report_id: str, kind: str) -> dict:
    async def go():
        return await h.call("export_report", {"report_id": report_id, "kind": kind}, id_=9)

    reply = run(go())
    assert "result" in reply, reply
    ExportResult.model_validate(reply["result"])
    return reply["result"]


def _load(h: Harness, report_id: str) -> export_data.ExportData:
    return export_data.load(h.server.db.conn, report_id, raw_dir=h.server.paths.raw)


# --- reading a saved report ------------------------------------------------------------------------


def test_each_citation_gets_its_own_note_in_report_order(tmp_path):
    h, ready = _report(tmp_path)
    d = _load(h, ready["report_id"])
    assert [n.number for n in d.notes] == list(range(1, len(d.notes) + 1))
    claimed = [x for s in d.sections for c in s.claims for x in c.notes]
    assert claimed == [n.number for n in d.notes]
    stored = json.loads(
        h.server.db.conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'",
            (ready["report_id"],),
        ).fetchone()[0]
    )
    quotes = [
        c.get("text")
        for s in stored["sections"]
        for sent in s.get("sentences") or []
        for c in sent.get("citations") or []
    ]
    assert [n.quote for n in d.notes] == quotes
    assert [c.text for _, c in d.key_points()] == [
        s["sentences"][0]["text"] for s in stored["sections"] if s.get("sentences")
    ]
    h.server.close()


def test_an_unknown_report_is_an_engine_error(tmp_path):
    h, _ = _report(tmp_path, facts=False)

    async def go():
        return await h.call("export_report", {"report_id": "rep-nope", "kind": "xlsx"}, id_=9)

    reply = run(go())
    assert reply["error"]["data"]["code"] == "ENGINE_ERROR"
    h.server.close()


def test_a_kind_the_engine_doesnt_make_is_refused(tmp_path):
    h, ready = _report(tmp_path, facts=False)

    async def go():
        return await h.call(
            "export_report", {"report_id": ready["report_id"], "kind": "docx"}, id_=9
        )

    assert "error" in run(go())
    h.server.close()


def test_making_every_file_writes_nothing_to_the_store(tmp_path):
    h, ready = _report(tmp_path)
    conn = h.server.db.conn
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    before = {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    changes = conn.total_changes
    for kind in ("pdf", "pptx", "xlsx"):
        _export(h, ready["report_id"], kind)
    assert conn.total_changes == changes
    assert {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables} == before
    h.server.close()


# --- the workbook ------------------------------------------------------------------------------


def test_the_workbook_holds_the_reports_numbers_and_every_check_passes(tmp_path):
    h, ready = _report(tmp_path)
    got = _export(h, ready["report_id"], "xlsx")
    assert got["file_name"].startswith("T0 Tearsheet ") and got["file_name"].endswith(".xlsx")
    assert got["html"] is None
    d = _load(h, ready["report_id"])
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    assert wb.sheetnames == ["Summary", "Financials", "Valuation", "Peers", "Sources & checks"]

    def named(name: str):
        sheet, cell = next(iter(wb.defined_names[name].destinations))
        return wb[sheet][cell.replace("$", "")].value

    n = d.numbers
    assert named("Price") == n["price"]["value"]
    assert named("ReportValue") == n["estimate"]["value"]
    for key in ("bear", "base", "bull"):
        assert named(key.capitalize()) == n["range"][key]
    assert named("Rating") == n["rating"]["call"]
    for m in d.methods:
        if m.value is not None:
            assert named(f"Method_{m.code}") == m.value
    checks = workbook._plan_checks(d)
    assert checks and all(c["result"] == "OK" for c in checks)
    # The Financials tab: three fiscal years from the stored company facts, then the LTM.
    fin = wb["Financials"]
    heads = [fin.cell(row=5, column=c).value for c in range(3, 7)]
    assert heads[-1] == "LTM" and all(str(x).startswith("FY") for x in heads[:-1])
    assert d.history is not None and any(
        c["what"].startswith("Revenue, last 12 months") for c in checks
    )
    # Every note, with its quote, in the Sources & checks tab.
    text = "\n".join(
        str(c.value)
        for row in wb["Sources & checks"].iter_rows()
        for c in row
        if c.value is not None
    )
    for note in d.notes:
        assert f"{note.number}.  {note.label}" in text
        if note.quote:
            assert note.quote in text
    summary = "\n".join(
        str(c.value) for row in wb["Summary"].iter_rows() for c in row if c.value is not None
    )
    assert LABEL in summary
    assert PRICES_LINE in summary
    for ws in wb.worksheets:
        # The "not advice" line and Massive's "own use" line (launch-readiness M5, S1, S6).
        assert LABEL in ws.oddFooter.left.text and PRICES_LINE in ws.oddFooter.left.text
        # On screen too: every tab's first row under the frozen header.
        assert f"{LABEL} {PRICES_LINE}" in [c.value for c in ws[4]], ws.title
    h.server.close()


def test_a_wrong_figure_fails_its_check(tmp_path):
    h, ready = _report(tmp_path)
    d = _load(h, ready["report_id"])
    d.numbers["estimate"]["value"] += 1.0
    wrong = [c for c in workbook._plan_checks(d) if c["result"] != "OK"]
    assert [c["what"] for c in wrong] == [
        "Estimated value: the median of the methods (formula) vs the report's"
    ]
    d = _load(h, ready["report_id"])
    assert any(c["what"].startswith("Revenue, last 12 months") for c in workbook._plan_checks(d))
    fig = d.history.ltm["revenue"]
    d.history.ltm["revenue"] = type(fig)(**{**fig.__dict__, "value": fig.value + 10_000_000})
    assert any(
        c["result"] == "CHECK" and c["what"].startswith("Revenue") for c in workbook._plan_checks(d)
    )
    h.server.close()


def _split_on(day: str):
    """The fakes, with a 2-for-1 split of company T0's stock on `day`."""

    class Split(FakeData):
        async def fill_prices(self, store, members, *, end):
            await super().fill_prices(store, members, end=end)
            split = {"ticker": "T0", "execution_date": day, "split_from": 1, "split_to": 2}
            store.store_splits({"results": [split]}, {"T0": (COMPANY, "")})

    return Split


def _eps_check(d: export_data.ExportData) -> dict:
    (row,) = [c for c in workbook._plan_checks(d) if c["what"].startswith("Diluted EPS, last 12")]
    return row


def test_the_eps_check_ties_when_the_split_came_after_the_newest_filing(tmp_path):
    # The newest filing is of 30 October 2026 and the report's price date is 4 November.
    h, ready = _report(tmp_path, data_cls=_split_on("2026-11-02"))
    d = _load(h, ready["report_id"])
    assert d.method_code_version == METHOD_CODE_VERSION
    assert d.history.ltm["diluted_eps"].value == pytest.approx(
        d.history.report_inputs["diluted_eps"]
    )
    assert _eps_check(d)["result"] == "OK"
    h.server.close()


def test_a_method_version_4_report_split_between_filings_shows_its_old_eps_error(tmp_path):
    # Split after the annual filing (February) and before the newest quarterly one (October).
    # Under method version 4 the report's figure was the plain sum of old and new share units.
    h, ready = _report(tmp_path, data_cls=_split_on("2026-06-15"))
    conn = h.server.db.conn
    rows = company_facts(0)["facts"]["us-gaap"]["EarningsPerShareDiluted"]["units"]["USD/shares"]
    year, before, now = (r["val"] for r in rows)
    mixed = year + now - before
    with conn:
        for name, text in conn.execute(
            "SELECT name, inputs_json FROM metrics WHERE run_id = ? AND cik = ?",
            (_run_of(conn, ready), COMPANY),
        ).fetchall():
            inputs = json.loads(text or "{}")
            if "diluted_eps" in inputs:
                conn.execute(
                    "UPDATE metrics SET inputs_json = ? WHERE run_id = ? AND cik = ? AND name = ?",
                    (
                        json.dumps({**inputs, "diluted_eps": mixed}),
                        _run_of(conn, ready),
                        COMPANY,
                        name,
                    ),
                )
        conn.execute(
            "UPDATE runs SET method_code_version = 4 WHERE run_id = ?", (_run_of(conn, ready),)
        )
    d = _load(h, ready["report_id"])
    assert d.method_code_version == 4
    # The report keeps the figure it stored; the download works its own out in today's shares.
    assert d.history.report_inputs["diluted_eps"] == pytest.approx(mixed)
    assert d.history.ltm["diluted_eps"].value == pytest.approx((year - before) / 2 + now)
    assert _eps_check(d)["result"] == "CHECK"
    h.server.close()


def _run_of(conn, ready: dict) -> str:
    return conn.execute(
        "SELECT run_id FROM reports WHERE report_id = ?", (ready["report_id"],)
    ).fetchone()[0]


def _section(ws, title: str) -> list[tuple]:
    """The rows under a Valuation-tab section band, as (label, value, note, comment, colour)."""
    rows = list(ws.iter_rows(min_col=2, max_col=5))
    start = next(i for i, row in enumerate(rows) if row[0].value == title)
    out = []
    for row in rows[start + 1 :]:
        label, value, _, meaning = row
        if label.value is None and value.value is None:
            break
        out.append(
            (
                label.value,
                value.value,
                meaning.value,
                value.comment.text if value.comment else None,
                value.font.color.rgb if value.font and value.font.color else None,
            )
        )
    return out


def test_the_valuation_tab_shows_each_methods_saved_assumptions(tmp_path):
    from tearsheet.valuation import saved

    h, ready = _report(tmp_path)
    got = _export(h, ready["report_id"], "xlsx")
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    rows = _section(wb["Valuation"], "Assumptions behind each method")
    stored = saved.load(h.server.db.conn, ready["run_id"])
    by_label = {r[0]: r for r in rows}
    labels = [r[0] for r in rows]
    for heading in (
        "Discounted cash flow (DCF)",
        "Residual income",
        "Peer multiples (P/E, EV/EBIT)",
        "12-month range",
    ):
        assert heading in labels
    methods = {m["method"]: m["details"] for m in stored["methods"]}
    for label, value in (
        ("Discount rate", methods["dcf"]["discount_rate"]),
        ("Terminal growth", methods["dcf"]["terminal_growth"]),
        ("Terminal value, share of firm value", methods["dcf"]["terminal_share"]),
        ("Operating margin today", methods["dcf"]["start_margin"]),
        ("Return on equity today", methods["residual_income"]["start_roe"]),
        ("Book value today, US$ millions", methods["residual_income"]["book_value"] / 1e6),
        ("Peer P/E", methods["multiples"]["pe_multiple"]),
        ("Peers kept for EV/EBIT", methods["multiples"]["ev_ebit_peers"]),
        ("Dividend yield", stored["range"]["dividend_yield"]),
        ("Peer median volatility", stored["range"]["peer_median_volatility"]),
        ("Volatility used for the range", stored["range"]["blended_volatility"]),
    ):
        row = by_label[label]
        assert row[1] == pytest.approx(value), label
        assert row[3] == workbook.SAVED_NOTE and row[4] == "FF0000FF", label  # typed, in blue
    # Two cost-of-equity rows (DCF and residual income) and one for the range, all the same.
    coe = [r[1] for r in rows if r[0] == "Cost of equity"]
    assert len(coe) == 3 and len(set(coe)) == 1
    # The rest of the workbook is unchanged: every check still passes.
    assert all(c["result"] == "OK" for c in workbook._plan_checks(_load(h, ready["report_id"])))
    h.server.close()


def test_the_valuation_tab_says_why_a_method_was_left_out(tmp_path):
    h, ready = _report(tmp_path)
    conn = h.server.db.conn
    where = (ready["run_id"],)
    (text,) = conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'valuation_inputs'", where
    ).fetchone()
    row = json.loads(text)
    method = next(m for m in row["methods"] if m["method"] == "residual_income")
    assert method["details"]
    method["value"], method["reason"] = None, "book value is too small next to the year's profit"
    with conn:
        conn.execute(
            "UPDATE step_outputs SET json = ? WHERE run_id = ? AND step = 'valuation_inputs'",
            (json.dumps(row), *where),
        )
    got = _export(h, ready["report_id"], "xlsx")
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    cells = [c for line in wb["Valuation"].iter_rows(values_only=True) for c in line if c]
    assert "Not used: book value is too small next to the year's profit" in cells
    assert "Return on equity today" in cells  # the figure that ruled it out is still shown
    h.server.close()


def test_the_valuation_tab_says_when_only_the_pe_was_used(tmp_path):
    h, ready = _report(tmp_path)
    conn = h.server.db.conn
    where = (ready["run_id"],)
    (text,) = conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'valuation_inputs'", where
    ).fetchone()
    row = json.loads(text)
    method = next(m for m in row["methods"] if m["method"] == "multiples")
    method["value"], method["details"]["debt_missing"] = 50.0, True
    with conn:
        conn.execute(
            "UPDATE step_outputs SET json = ? WHERE run_id = ? AND step = 'valuation_inputs'",
            (json.dumps(row), *where),
        )
    got = _export(h, ready["report_id"], "xlsx")
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    cells = [str(c) for line in wb["Valuation"].iter_rows(values_only=True) for c in line if c]
    assert any(c.startswith("P/E only. EV/EBIT is not used: the company pays") for c in cells)
    assert any("at most 2 times today's margin, and at least 1/2 of it" in c for c in cells)
    h.server.close()


def test_a_report_from_before_the_assumptions_were_saved_says_so(tmp_path):
    from tearsheet.valuation import saved

    h, ready = _report(tmp_path)
    conn = h.server.db.conn
    with conn:
        conn.execute(
            "DELETE FROM step_outputs WHERE run_id = ? AND step = ?", (ready["run_id"], saved.STEP)
        )
    got = _export(h, ready["report_id"], "xlsx")
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    rows = _section(wb["Valuation"], "Assumptions behind each method")
    assert [r[0] for r in rows] == [workbook.NOT_SAVED]
    assert workbook.NOT_SAVED == "Not saved for this report (made before 8 Nov 2026)."
    assert all(c["result"] == "OK" for c in workbook._plan_checks(_load(h, ready["report_id"])))
    h.server.close()


def test_without_the_raw_store_the_workbook_says_so(tmp_path):
    h, ready = _report(tmp_path, facts=False)
    got = _export(h, ready["report_id"], "xlsx")
    wb = load_workbook(io.BytesIO(base64.b64decode(got["data_base64"])))
    assert "can't be shown" in str(wb["Financials"]["B5"].value)
    h.server.close()


# --- the deck ----------------------------------------------------------------------------------


def _slide_texts(blob: bytes) -> list[str]:
    deck_ = Presentation(io.BytesIO(blob))
    out = []
    for slide in deck_.slides:
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if shape.has_table:
                parts.extend(cell.text for row in shape.table.rows for cell in row.cells)
        out.append("\n".join(parts))
    return out


def test_the_deck_has_12_main_slides_and_an_appendix_each_with_the_label(tmp_path):
    h, ready = _report(tmp_path)
    got = _export(h, ready["report_id"], "pptx")
    assert got["file_name"].endswith(".pptx")
    slides = _slide_texts(base64.b64decode(got["data_base64"]))
    assert len(slides) >= 17
    assert all(LABEL in s and PRICES_LINE in s for s in slides)
    d = _load(h, ready["report_id"])
    n = d.numbers
    cover = slides[0]
    assert n["rating"]["call"].upper() in cover
    # The disclaimer says the deck is not a recommendation, so no slide is labelled one.
    assert not any("Recommendation" in s for s in slides)
    assert f"${n['price']['value']:,.2f}" in cover and f"${n['range']['base']:,.2f}" in cover
    assert "Important information" in slides[-1]
    h.server.close()


def test_slides_copy_claims_whole_never_cut(tmp_path):
    h, ready = _report(tmp_path)
    d = _load(h, ready["report_id"])
    text = "\n".join(_slide_texts(deck.build(d)))
    claims = [c.text for s in d.sections for c in s.claims]
    shown = [c for c in claims if c in text]
    assert shown, "no claim made it onto a slide"
    for c in claims:
        # A claim is either there in full or not there at all: never its first words alone.
        assert c in text or c[:40] not in text
    h.server.close()


# --- the PDF's print page ------------------------------------------------------------------------


def test_the_print_page_has_the_call_every_claim_and_every_source(tmp_path):
    h, ready = _report(tmp_path)
    got = _export(h, ready["report_id"], "pdf")
    assert got["file_name"].endswith(".pdf") and got["data_base64"] is None
    page = html.unescape(got["html"])
    d = _load(h, ready["report_id"])
    n = d.numbers
    assert pdf.headline(d) in page
    assert f"${n['range']['base']:,.2f}" in page and f"${n['price']['value']:,.2f}" in page
    for s in d.sections:
        for c in s.claims:
            assert c.text in page
    for note in d.notes:
        assert f'value="{note.number}"' in got["html"]
        if note.quote:
            assert note.quote in page
    assert LABEL in page and LABEL in got["footer"]
    # Massive's "own use" line by each price exhibit and in the Important information (S1).
    assert page.count(PRICES_LINE) >= 2
    assert style.DISCLAIMER.startswith(LABEL) and PRICES_LINE in style.DISCLAIMER
    assert "<script" not in got["html"] and "tearsheet://" not in got["html"]
    assert "default-src 'none'" in got["html"]
    h.server.close()


def test_page_one_has_the_key_numbers_with_every_group_open(tmp_path):
    """The Key numbers table the app shows under the chart, all four groups open, in page 1's
    sidebar as Exhibit 4; the later exhibits count on from 5."""
    h, ready = _report(tmp_path)
    got = _export(h, ready["report_id"], "pdf")
    page = html.unescape(got["html"])
    d = _load(h, ready["report_id"])
    assert d.key_numbers is not None
    front, rest = page.split("The full report", 1)
    assert "Key numbers" in front and "Exhibit 4." in front
    for g in d.key_numbers["groups"]:
        assert g["name"] in front and g["summary"] in front
        for r in g["rows"]:
            assert r["label"] in front
            assert (r["text"] if r["text"] is not None else f"– {r['note']}") in front
    assert d.key_numbers["source"] in front
    # The sidebar's 12-month low–high and 12-month return table give way to the table's rows.
    assert "12-month low–high" not in front and "Total return, past 12 months" not in front
    assert "Exhibit 4:" not in rest and ("Exhibit 5:" in rest or "Exhibit" not in rest)
    h.server.close()


@pytest.mark.parametrize("text", ['<img src=x onerror="alert(1)">', "Q&A <b>bold</b>"])
def test_report_text_is_escaped_on_the_print_page(tmp_path, text):
    h, ready = _report(tmp_path, facts=False)
    d = _load(h, ready["report_id"])
    first = next(s for s in d.sections if s.claims)
    claim = first.claims[0]
    d.sections[d.sections.index(first)] = type(first)(
        **{
            **first.__dict__,
            "claims": (type(claim)(**{**claim.__dict__, "text": text}),) + first.claims[1:],
        }
    )
    page = pdf.render(d)
    assert text not in page
    assert "<img src=x" not in page and "<b>bold" not in page
    assert html.escape(text.split(" ")[0]) in page
    h.server.close()


def test_a_claim_that_looks_like_a_formula_is_stored_as_text(tmp_path):
    """AI-written text never becomes a formula Excel would run (formula injection)."""
    h, ready = _report(tmp_path, facts=False)
    d = _load(h, ready["report_id"])
    first = next(s for s in d.sections if s.claims)
    claim = first.claims[0]
    evil = '=HYPERLINK("https://example.com/x","click")'
    d.sections[d.sections.index(first)] = type(first)(
        **{
            **first.__dict__,
            "claims": (type(claim)(**{**claim.__dict__, "text": evil}),) + first.claims[1:],
        }
    )
    wb = load_workbook(io.BytesIO(workbook.build(d)))
    cells = [c for row in wb["Summary"].iter_rows() for c in row if c.value == evil]
    assert cells, "the claim should be on the Summary tab"
    assert all(c.data_type == "s" for c in cells)
    # Real formulas still are formulas.
    assert any(c.data_type == "f" for row in wb["Summary"].iter_rows() for c in row if c.value)
    h.server.close()


def test_the_report_page_ends_with_the_three_download_links(tmp_path):
    h, ready = _report(tmp_path, facts=False)

    async def go():
        return await h.call("get_report", {"report_id": ready["report_id"]}, id_=3)

    page = run(go())["result"]["html"]
    for kind, words in (
        ("pdf", "Download PDF"),
        ("pptx", "Download slide deck"),
        ("xlsx", "Download Excel"),
    ):
        assert f'href="tearsheet://download/{kind}/{ready["report_id"]}"' in page
        assert words in page
    h.server.close()


def test_a_report_file_has_no_download_links():
    from tearsheet.render import render_html

    page = render_html(
        {"company": "X", "ticker": "X", "sections": []}, mode="file", report_id="rep-1"
    )
    assert "tearsheet://download" not in page


def test_the_pdf_leaves_out_analystdb_where_it_doesnt_answer():
    """analystdb is Liam's own local service (launch-readiness S3): offline, the PDF has no
    street's-view box; with nothing for the company it keeps the quiet line."""
    assert (
        pdf._analysts({"state": "down", "note": "Analyst ratings: analystdb isn’t answering."})
        is None
    )
    assert pdf._analysts(None) is None
    assert pdf._analysts({"state": "link"}) is None  # Massive's figures never reach a download
    quiet = pdf._analysts({"state": "missing", "note": "Analyst ratings: analystdb has none."})
    assert quiet == {"state": "quiet", "note": "Analyst ratings: analystdb has none."}


def test_the_pdf_has_analyst_figures_only_while_a_source_is_chosen(tmp_path):
    from tests.test_analystdb import Service
    from tests.test_server_analysts import answers_for

    h, ready = _report(tmp_path, facts=False)
    service = Service(answers_for("T0"))
    h.server.analystdb = service.client()
    block = '<div class="ex analyst">'
    assert block not in _export(h, ready["report_id"], "pdf")["html"]
    assert service.requests == []
    config.Settings(h.server.db.conn).set("analyst_source", "helper")
    assert block in _export(h, ready["report_id"], "pdf")["html"]
    for source in ("off", "massive"):
        config.Settings(h.server.db.conn).set("analyst_source", source)
        assert block not in _export(h, ready["report_id"], "pdf")["html"]
    h.server.close()


def test_every_stored_valuation_method_has_a_plain_name():
    # The valuation table stores these codes (pipeline.py); the PDF showed PRICE_TO_FFO as
    # stored (UI sweep, 15 Nov 2026).
    for code in ("DCF", "RESIDUAL_INCOME", "MULTIPLES", "PE", "PRICE_TO_FFO"):
        assert code in export_data.METHOD_LABELS


# --- the date line under an updated version's section titles ---------------------------------------


def test_the_pdf_workbook_and_deck_show_section_dates(database, tmp_path):
    from tests.test_section_refresh import base_and_update

    _, update, _ = base_and_update(database, tmp_path, ticked={"risks"})
    d = export_data.load(database.conn, update.report_id)
    lines = {s.key: s.origin for s in d.sections}
    carried = [s for s in d.sections if s.origin and s.origin.startswith("Written ") and s.claims]
    assert carried, lines
    assert any((s.origin or "").startswith("Updated ") for s in d.sections), lines
    # Sections the AI doesn't write (the numbers) have no line.
    assert any(s.origin is None for s in d.sections)

    page = html.unescape(pdf.render(d))
    sheets = load_workbook(io.BytesIO(workbook.build(d)))
    cells = " ".join(
        str(c.value) for ws in sheets for row in ws.iter_rows() for c in row if c.value is not None
    )
    slides = "\n".join(_slide_texts(deck.build(d)))
    for s in d.sections:
        if s.origin:
            assert s.origin in page, s.origin
    first = carried[0].origin
    assert first in cells
    assert any(s.origin in slides for s in d.sections if s.origin)


def test_a_full_reports_sections_have_no_date_line(tmp_path):
    h, ready = _report(tmp_path)
    d = _load(h, ready["report_id"])
    assert all(s.origin is None for s in d.sections)
    h.server.close()


def test_the_pdf_key_points_never_print_two_full_stops(database, tmp_path):
    from dataclasses import replace

    from tests.test_section_refresh import base_and_update

    _, update, _ = base_and_update(database, tmp_path, ticked={"risks"})
    d = export_data.load(database.conn, update.report_id)
    label = "Couldn't be updated on 26 Nov; this is the 5 Nov text."
    d.sections = [replace(x, origin=label) if x.claims else x for x in d.sections]
    page = html.unescape(pdf.render(d))
    assert f"<small>{label}</small>" in page
    assert f"{label}." not in page
