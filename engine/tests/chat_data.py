"""Invented reports, filings and figures for the Ask tests (chat/)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from tearsheet import METHOD_CODE_VERSION
from tearsheet.chat import filings
from tearsheet.chat.history import FACTS_URL
from tearsheet.chat.index import SearchIndex
from tearsheet.chat.lookups import Lookups
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Pack
from tests.test_companies import add_close
from tests.test_watchlist import report as old_report

AAPL, NVDA, JPM, XOM, OLD_XOM = 320193, 1045810, 19617, 2115436, 34088
# 8pm in New York on Monday 9 Nov 2026.
NOW = datetime(2026, 11, 10, 1, 0, tzinfo=UTC)

SENTENCES = {
    "business": ["The company sells phones and earns fees from its stores."],
    "risks": ["Supply of memory chips is short and costs are rising."],
    "results": ["Revenue rose 21% on strong phone sales."],
}


def report(conn, *args, run_id: str = "run-a", method: int = METHOD_CODE_VERSION, **kwargs) -> None:
    """A stored report by today's method, unless `method` says an older one."""
    old_report(conn, *args, run_id=run_id, **kwargs)
    with conn:
        conn.execute("UPDATE runs SET method_code_version = ? WHERE run_id = ?", (method, run_id))


def sections_json(sentences: dict[str, list[str]] | None = None, *, rating="Hold") -> dict:
    """A stored report's sections (as Run.save writes them), cut to what the lookups read."""
    out = [
        {
            "key": "rating",
            "number": 1,
            "title": "Rating",
            "paragraphs": [f"Rating: {rating}."],
            "sentences": [],
        }
    ]
    for n, (key, texts) in enumerate((sentences or SENTENCES).items(), 2):
        out.append(
            {
                "key": key,
                "number": n,
                "title": key.capitalize(),
                "paragraphs": [],
                "sentences": [
                    {
                        "id": f"{key}-{i}",
                        "text": text,
                        "note": "",
                        "citations": [
                            {
                                "id": f"0000320193-26-000001#Item_1#p{i}@1",
                                "text": "The filing's words.",
                                "url": "https://www.sec.gov/x",
                            }
                        ],
                    }
                    for i, text in enumerate(texts, 1)
                ],
            }
        )
    return {"company": "Apple Inc.", "ticker": "AAPL", "run_at": "3 Nov 2026", "sections": out}


def add_sections(conn, report_id: str, data: dict) -> None:
    with conn:
        conn.execute(
            "INSERT INTO sections (report_id, key, json) VALUES (?, 'report', ?)",
            (report_id, json.dumps(data)),
        )


def add_stance(conn, report_id: str, rows: list[tuple[str, str, str]], removed=0) -> None:
    """The report's checked claims: (section, sentence id, stance)."""
    with conn:
        conn.executemany(
            "INSERT INTO claims (claim_id, report_id, section, sentence_id, stance,"
            " citations_json, check_results_json, removed) VALUES (?, ?, ?, ?, ?, '[]', '{}', ?)",
            [
                (f"{report_id}:{sid}", report_id, section, sid, stance, removed)
                for section, sid, stance in rows
            ],
        )


def add_passage(conn, accession: str, section: str, ordinal: int, text: str, marked=0) -> str:
    id_ = f"{accession}#{section.replace(' ', '_')}#p{ordinal}@1"
    with conn:
        conn.execute(
            "INSERT INTO paragraphs (id, source_id, section, ordinal, text, parser_version, marked)"
            " VALUES (?, ?, ?, ?, ?, 1, ?)",
            (id_, accession, section, ordinal, text, marked),
        )
    return id_


def add_filing(conn, cik: int, accession: str, form: str, filed: str, passages: dict) -> None:
    """`passages`: section -> its paragraphs, in order."""
    for section, texts in passages.items():
        for n, text in enumerate(texts, 1):
            add_passage(conn, accession, section, n, text)
    with conn:
        filings.link(conn, accession=accession, cik=cik, form=form, filed=filed)


def add_measure(conn, run_id: str, cik: int, name: str, value: float | None) -> None:
    with conn:
        conn.execute(
            "INSERT INTO metrics (run_id, cik, name, value, inputs_json) VALUES (?, ?, ?, ?, '{}')",
            (run_id, cik, name, value),
        )


def fact(start: str, end: str, val: float, filed: str, accn: str) -> dict:
    return {
        "start": start,
        "end": end,
        "val": val,
        "accn": accn,
        "fy": int(end[:4]),
        "fp": "",
        "form": "10-Q",
        "filed": filed,
    }


def facts_doc(name: str, revenue: list[dict]) -> dict:
    return {
        "entityName": name,
        "facts": {"us-gaap": {"Revenues": {"units": {"USD": revenue}}}},
    }


def put_facts(rawstore, cik: int, doc: dict) -> None:
    rawstore.put(
        json.dumps(doc).encode(), FACTS_URL.format(cik=cik), "sec", "application/json", "run-f"
    )


def sessions(first: date, count: int) -> list[date]:
    out, day = [], first
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def seed(conn) -> None:
    """Two reports on Apple, one on Nvidia, prices, filings and measures."""
    report(conn, run_id="run-old", report_id="rep-old", started="2026-09-02T01:00:00+00:00",
           price_date="2026-09-01", price=80.0, rating="Buy", score_percentile=70)  # fmt: skip
    report(conn)
    report(conn, NVDA, "NVDA", run_id="run-n", report_id="rep-n", rating="Buy",
           price=50.0, estimate=80.0, base=60.0, bear=30.0, bull=90.0)  # fmt: skip
    add_sections(conn, "rep-old", sections_json({"risks": ["An older worry about tariffs."]}))
    add_sections(conn, "rep-a", sections_json())
    weekly = [
        f"2026-{d}"
        for d in ("09-08", "09-15", "09-22", "09-29", "10-06", "10-13", "10-20", "10-27")
    ]
    for day, a, n in (("2026-09-01", 80.0, 45.0), *((d, 90.0, 48.0) for d in weekly), ("2026-11-03", 100.0, 50.0),
                      ("2026-11-06", 105.0, 52.0), ("2026-11-09", 110.0, 55.0)):  # fmt: skip
        add_close(conn, AAPL, day, a)
        add_close(conn, NVDA, day, n)
    add_filing(conn, AAPL, "0000320193-26-000001", "10-K", "2026-10-30", {
        "Item 1A": [
            "Memory chip prices have risen and the company expects them to keep rising.",
            "The company depends on a single supplier for some of its screens and sensors.",
        ],
        "Item 7": [
            "The following table shows net sales by category (dollars in millions):",
            "2026 Change 2025 Change 2024 iPhone $ 254,098 21 % $ 209,586 4 % $ 201,183",
        ],
    })  # fmt: skip
    add_filing(conn, NVDA, "0001045810-26-000002", "10-Q", "2026-08-27", {
        "Part I Item 2": ["Memory chip supply limits how many systems the company can ship."],
    })  # fmt: skip
    for cik, value in ((AAPL, 0.33), (NVDA, 0.66), (JPM, 0.41)):
        add_measure(conn, "run-a", cik, "operating_margin", value)


def lookups(database, tmp_path, pack: Pack | None = None, *, now=NOW) -> Lookups:
    index = SearchIndex(tmp_path / "data" / "tearsheet.sqlite")
    index.fill()
    return Lookups(
        database.conn,
        tmp_path / "data" / "raw",
        Names(database.conn),
        pack or Pack(),
        now=now,
        index=index,
    )


PARTS = {
    "profitability": 80,
    "momentum": 40,
    "valuation": 70,
    "capital discipline": 55,
    "balance sheet": 30,
    "earnings quality": 60,
}
RISK_FLAG = (
    "Red flag: Risk-factor change. Item 1A changed more than the 30% threshold from last year."
    " The rating is capped at Hold."
)
RISK_CHANGE = (
    "Item 1A changed 31.2% from last year by words in unmatched paragraphs (the red-flag line is"
    " 30.0%)."
)


def add_company(
    conn,
    cik: int,
    ticker: str,
    *,
    rating: str = "Buy",
    score: int | None = 80,
    price: float = 100.0,
    year_ago: float | None = 80.0,
    before: float = 100.0,
    margin: float | None = 0.25,
    eps: float | None = 5.0,
    parts: dict[str, int] | None = None,
    flag: bool = False,
    methods: dict[str, float] | None = None,
    started: str = "2026-11-04T02:00:00+00:00",
    **levels,
) -> str:
    """A company with everything an answer can use: a report with its score parts, risks and
    valuations, a year of prices up to Monday 9 Nov 2026, and its saved measures."""
    run_id, report_id = f"run-{ticker}", f"rep-{ticker}"
    report(conn, cik, ticker, run_id=run_id, report_id=report_id, started=started, rating=rating,
           score_percentile=score, price=price, **levels)  # fmt: skip
    data = sections_json(
        {
            "business": [f"{ticker} sells phones and earns fees from its stores."],
            "results": [f"Sales at {ticker} rose on strong phone demand."],
            "risks": [f"Memory chips are short at {ticker} and costs are rising."],
        },
        rating=rating,
    )
    for s in data["sections"]:
        if s["key"] == "risks":
            s["paragraphs"] = [RISK_FLAG, RISK_CHANGE] if flag else []
    rows = [[k, str(v), "16.7%"] for k, v in (parts or PARTS).items()]
    data["sections"].append({"key": "score", "number": 8, "title": "Score", "paragraphs": [],
                             "sentences": [], "table": [["Part", "Percentile", "Weight"], *rows]})  # fmt: skip
    data["sections"].append(
        {
            "key": "valuation",
            "number": 9,
            "title": "Valuation",
            "paragraphs": [f"Price: ${price:,.2f} on 3 Nov 2026."],
            "sentences": [],
            "table": [
                ["Method", "Value"],
                *[[k, f"${v:,.2f}"] for k, v in (methods or {"Cash flow": price * 1.1}).items()],
            ],
        }
    )
    add_sections(conn, report_id, data)
    add_stance(conn, report_id, [("results", "results-1", "positive"),
                                 ("risks", "risks-1", "negative")])  # fmt: skip
    with conn:
        conn.execute("DELETE FROM prices_daily WHERE cik = ?", (cik,))
    day = date(2025, 11, 7) if year_ago is not None else date(2026, 11, 2)
    while day < date(2026, 11, 6):
        add_close(conn, cik, day.isoformat(), year_ago if year_ago is not None else before)
        day += timedelta(days=7)
    add_close(conn, cik, "2026-11-06", before)
    add_close(conn, cik, "2026-11-09", price)
    add_measure(conn, run_id, cik, "operating_margin", margin)
    if eps is not None:
        with conn:
            conn.execute(
                "INSERT INTO metrics (run_id, cik, name, value, inputs_json) VALUES (?, ?, ?, ?, ?)",
                (run_id, cik, "earnings_yield", eps / price, json.dumps({"diluted_eps": eps})),
            )
    return report_id
