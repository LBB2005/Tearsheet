"""Which company a person means: a ticker, a name, or a brand ("Google"). A name that fits no
company, or more than one, is said rather than guessed."""

from __future__ import annotations

import difflib
import re
import sqlite3
from collections.abc import Sequence

from tearsheet.companies import _aliases, display_name, normalise_ticker
from tearsheet.data import membership

# Words a company's name ends in that nobody types.
_FILLER = frozenset(
    "inc incorporated corp corporation co company companies plc ltd limited sa nv ag the class a"
    " b c group holdings holding us usa".split()
)
# Capital letters that are a word or a finance term far more often than a ticker.
_NOT_TICKERS = frozenset(
    "A AI ALL AM AN ARE AS AT BE BY CEO CFO DCF DO EBIT EPS ETF FCF FOR FY GAAP GDP GO HAS I IPO"
    " IT IS KEY LOW MA ME NOW OF OK ON OR PE PM Q ROE ROIC SEC SO TV UK US USA VS WELL YOY".split()
)


# Short names people use that neither the list nor aliases.yaml has.
_SHORT = {
    "exxon": "XOM",
    "exxon mobil": "XOM",
    "disney": "DIS",
    "jpmorgan": "JPM",
    "jp morgan": "JPM",
    "j p morgan": "JPM",
    "micron": "MU",
    "ge": "GE",
    "gm": "GM",
    "t mobile": "TMUS",
    "citi": "C",
    "amex": "AXP",
    "schwab": "SCHW",
    "coca cola": "KO",
    "goldman": "GS",
    "delta": "DAL",
    "berkshire": "BRK.B",
    "pg and e": "PCG",
    "p and g": "PG",
    "ups": "UPS",
    "wells": "WFC",
    "bofa": "BAC",
    "pepsi": "PEP",
    "raytheon": "RTX",
    "conoco": "COP",
    "tj maxx": "TJX",
    "heinz": "KHC",
    "marlboro": "MO",
    "philip morris": "PM",
    "taco bell": "YUM",
    "general electric": "GE",
    "estee lauder": "EL",
    "dr pepper": "KDP",
    "aetna": "CVS",
}

# First words of a company's name that are ordinary words, or shared with much else, so the word
# alone doesn't name the company: "Best Buy" is one, "Best" isn't.
_ORDINARY = frozenset(
    "a advanced air align alliant american analog apollo applied arch archer at atmos automatic"
    " baker bank best bio bloom boston bristol bunge c camden capital cardinal carrier charter"
    " church cincinnati citizens cms coca comfort consolidated crown d devon diamondback digital"
    " dominion duke east edison essex est expand extra fair federal fifth first franklin gen"
    " general genuine global globe henry home host illinois interactive intercontinental intuitive"
    " invitation iron jack kinder kraft l lam las live m mid monster monolithic new norfolk"
    " northern norwegian occidental old on packaging parker philip phillips pinnacle principal"
    " public quest ralph raymond realty regency regions republic royal s sherwin simon snap"
    " southwest stanley state steel t take target te union united universal u vertex vulcan walt"
    " waste west western zebra arthur becton cf conagra constellation cooper dollar edwards"
    " emerson estee eli eversource gilead international jacobs kimberly live martin marsh"
    " marathon morgan motorola otis palo pg ross science smurfit tractor trade trane tyler tyson"
    " wells willis".split()
)
# In small letters these are words, not companies ("a price target", "cooper").
_PLAIN_IN_SMALL = frozenset(
    "aon apa apple ball block booking carnival casey chase coherent coke comcast cooper copart"
    " corning costar coty crown cummins domino dominos dover dow equity everest evergy fair flex"
    " ford fox garmin gap hartford idex illumina insulet key linde loews lowe match mosaic news"
    " nike oracle paycom pool progressive sandisk snap southern stryker target tapestry travelers"
    " trimble ventas visa waters williams meta delta dell charles lilly hp ge gm crh cme aes ppl"
    " ptc rtx tjx tko udr uber square globe hershey"
    " f5 3m".split()
)


def _words(text: str) -> list[str]:
    text = re.sub(r"'s\b", "", text.casefold().replace("’", "'"))
    return re.findall(r"[a-z0-9]+", text.replace("'", "").replace("&", " and "))


_WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*|&")
_TICKER = re.compile(r"(\$?)\b([A-Z]{1,5}(?:[.\-][A-Z])?)\b")
_BREAK = re.compile(r"[,;:!?()\n]|\.\s")


def _fold(word: str) -> str:
    """One word as `_words` leaves it."""
    word = word.casefold().replace("’", "'")
    return "and" if word == "&" else word.removesuffix("'s").replace("'", "")


def _as_a_name(raw: str, known: tuple[str, ...]) -> bool:
    """Whether these words are written as a name: with a capital ("Target", "eBay"), or in small
    letters when they can't be anything else ("nvidia")."""
    whole = " ".join(known)
    if len(whole) < 3:
        return raw.isupper()
    if raw[0].isupper() or raw[0].isdigit() or any(c.isupper() for c in raw[1:]):
        return True
    return len(whole) >= 5 and whole not in _PLAIN_IN_SMALL and whole not in _ORDINARY


def simple(name: str) -> str:
    """A name's words without "Inc.", "Corporation", "(The)" and the like."""
    words = _words(re.sub(r"\((?:the|class \w)\)", " ", name, flags=re.I))
    while len(words) > 1 and words[0] == "the":
        words = words[1:]
    while len(words) > 1 and (words[-1] in _FILLER or words[-1] == "and"):
        words = words[:-1]
    return " ".join(words)


class Names:
    """The S&P 500's names and tickers, and every other company a report was written on."""

    def __init__(self, conn: sqlite3.Connection):
        self.holdings = membership.load_bundled()
        self.predecessors: dict[int, tuple[int, ...]] = _predecessors()
        self._by_first: dict[str, list[tuple[tuple[str, ...], int]]] | None = None
        self._names: dict[int, str] = {}
        self._tickers: dict[int, str] = {}
        self._by_ticker: dict[str, int] = {}
        self._by_simple: dict[str, set[int]] = {}
        # SEC's code for each company's line of business.
        self._trades: dict[int, int] = dict(
            tuple(r) for r in conn.execute("SELECT cik, sic FROM companies WHERE sic IS NOT NULL")
        )
        old = {c for olds in self.predecessors.values() for c in olds}
        for company in self.holdings.companies():
            self._add(company.cik, company.name, company.tickers)
        for r in conn.execute(
            "SELECT t.cik, t.ticker, c.name FROM tickers t LEFT JOIN companies c ON c.cik = t.cik"
            " WHERE t.cik IN (SELECT cik FROM runs) ORDER BY t.date_from"
        ):
            if r["cik"] not in self._names and r["cik"] not in old:
                name = display_name(self.holdings, r["cik"], r["name"]) or r["ticker"]
                self._add(r["cik"], name, (r["ticker"],))
        for alias, cik in _aliases().items():
            if cik in self._names:
                self._by_simple.setdefault(simple(alias), set()).add(cik)
        for short, ticker in _SHORT.items():
            if ticker in self._by_ticker:
                self._by_simple.setdefault(short, {self._by_ticker[ticker]})

        self._add_first_words()

    def _add_first_words(self) -> None:
        """ "Meta", "Goldman", "Lockheed": the first word of one company's name and no other's."""
        by_first: dict[str, set[int]] = {}
        for cik, name in self._names.items():
            by_first.setdefault(simple(name).split()[0], set()).add(cik)
        for word, ciks in by_first.items():
            if len(ciks) == 1 and len(word) > 2 and word not in _ORDINARY:
                self._by_simple.setdefault(word, set(ciks))

    def _add(self, cik: int, name: str, tickers: tuple[str, ...]) -> None:
        self._names[cik] = re.sub(r"\s*\((?:The|Class \w)\)", "", name).strip()
        self._tickers[cik] = tickers[0]
        for ticker in tickers:
            self._by_ticker.setdefault(normalise_ticker(ticker), cik)
        self._by_simple.setdefault(simple(name), set()).add(cik)
        if "'" in name or "’" in name:  # "McDonalds"
            self._by_simple.setdefault(simple(re.sub("['’]", "", name)), set()).add(cik)
        flipped = re.fullmatch(r"(.+?) \((\w+)\)", name)
        if flipped and flipped.group(2).lower() not in ("the",):  # "Lilly (Eli)"
            self._names[cik] = f"{flipped.group(2)} {flipped.group(1)}"
            self._by_simple.setdefault(simple(self._names[cik]), set()).add(cik)
            self._by_simple.setdefault(simple(flipped.group(1)), set()).add(cik)

    def name(self, cik: int) -> str:
        return self._names.get(cik, str(cik))

    def ticker(self, cik: int) -> str:
        return self._tickers.get(cik, str(cik))

    def knows(self, cik: int) -> bool:
        return cik in self._names

    def ciks(self) -> list[int]:
        return list(self._names)

    def sector(self, cik: int) -> str | None:
        return (self.holdings.company(cik).sector or None) if self.holdings.has(cik) else None

    def sectors(self) -> list[str]:
        return sorted({c.sector for c in self.holdings.companies() if c.sector})

    def with_old(self, ciks: list[int]) -> list[int]:
        """The companies' SEC numbers, with the ones they filed under before a move."""
        return [n for c in ciks for n in (c, *self.predecessors.get(c, ()))]

    def current(self, cik: int) -> int:
        """The company an old SEC number belongs to now."""
        return next((new for new, olds in self.predecessors.items() if cik in olds), cik)

    def find(self, text: str) -> int | None:
        """The one company `text` names, or None."""
        text = text.strip().lstrip("$")
        if not text:
            return None
        exact = self._by_ticker.get(normalise_ticker(text))
        if exact is not None:
            return exact
        wanted = simple(text)
        same = self._by_simple.get(wanted)
        if same:
            return next(iter(same)) if len(same) == 1 else None
        starts = {
            cik
            for known, ciks in self._by_simple.items()
            if known.startswith(wanted + " ")
            for cik in ciks
        }
        return next(iter(starts)) if len(wanted) >= 3 and len(starts) == 1 else None

    def could_be(self, text: str) -> list[str]:
        """The companies a word or two could stand for, when it is more than one: "United"."""
        ciks = self._starting(text)
        return sorted(self.name(c) for c in ciks) if len(ciks) > 1 else []

    def _starting(self, text: str) -> set[int]:
        wanted = simple(text)
        if len(wanted) < 3:
            return set()
        return {
            cik
            for known, found in self._by_simple.items()
            if known == wanted or known.startswith(wanted + " ")
            for cik in found
        }

    def beside(self, text: str, others: Sequence[int]) -> int | None:
        """The one company a short name means next to companies of its own line of business:
        "United" beside Delta and Southwest is the airline."""
        trades = {self._trades[c] for c in others if c in self._trades}
        same = {c for c in self._starting(text) if self._trades.get(c) in trades}
        return next(iter(same)) if len(same) == 1 else None

    def close(self, text: str) -> str | None:
        """The company a misspelt name was probably meant for: "Microsft", "Biotechne"."""
        wanted = simple(text).replace(" ", "")
        if len(wanted) < 5:
            return None
        whole = {k.replace(" ", ""): c for k, c in self._by_simple.items() if len(c) == 1}
        near = difflib.get_close_matches(wanted, whole, n=1, cutoff=0.85)
        return self.name(next(iter(whole[near[0]]))) if near else None

    def spans(self, text: str) -> list[tuple[int, int, int]]:
        """Where a text names a company, each time it does, in order: (start, end, SEC number).
        In full, by a short name, or by ticker in capitals. One pass over the words, so a long
        filing or a list of sixty companies takes no time to speak of."""
        words = [(m.start(), m.end(), m.group(0), _fold(m.group(0))) for m in _WORD.finditer(text)]
        tickers = {m.start(2): m for m in _TICKER.finditer(text)}
        out: list[tuple[int, int, int]] = []
        at = 0
        while at < len(words):
            start, end, raw, low = words[at]
            used = 1
            for known, cik in self._first().get(low, ()):
                last = at + len(known) - 1
                if last >= len(words) or any(
                    words[at + n][3] != word for n, word in enumerate(known)
                ):
                    continue
                if any(
                    _BREAK.search(text[words[n][1] : words[n + 1][0]])
                    and not (len(words[n][2]) == 1 and text[words[n][1]] == ".")
                    for n in range(at, last)
                ):
                    continue
                if not _as_a_name(raw, known):
                    continue
                out.append((start, words[last][1], cik))
                used = len(known)
                break
            else:
                match = tickers.get(start)
                if match is not None:
                    cik = self._by_ticker.get(normalise_ticker(match.group(2)))
                    sure = bool(match.group(1)) or (
                        len(match.group(2)) > 1 and match.group(2) not in _NOT_TICKERS
                    )
                    if cik is not None and sure:
                        out.append((match.start(), match.end(), cik))
                        while at + used < len(words) and words[at + used][0] < match.end():
                            used += 1
            at += used
        return out

    def _first(self) -> dict[str, list[tuple[tuple[str, ...], int]]]:
        """Every name that is one company's, by its first word, the longest first."""
        if self._by_first is None:
            self._by_first = {}
            for known in sorted(self._by_simple, key=lambda k: -len(k.split())):
                ciks = self._by_simple[known]
                if known and len(ciks) == 1:
                    words = tuple(known.split())
                    self._by_first.setdefault(words[0], []).append((words, next(iter(ciks))))
        return self._by_first

    def places(self, text: str) -> list[tuple[int, int]]:
        """Where a text names a company, each time it does, in order: (position, SEC number)."""
        return [(start, cik) for start, _, cik in self.spans(text)]

    def mentioned(self, text: str) -> list[int]:
        """The companies a text names, in the order they come."""
        return list(dict.fromkeys(cik for _, _, cik in self.spans(text)))


def _predecessors() -> dict[int, tuple[int, ...]]:
    from tearsheet.methodology import load

    return {
        int(k): tuple(int(x) for x in v)
        for k, v in (load().aliases.get("predecessors") or {}).items()
    }
