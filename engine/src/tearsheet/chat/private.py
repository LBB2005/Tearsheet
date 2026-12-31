"""What no reply may hold: a key, an email address, a place on this computer, or the words the AI
was given to work by. None of it is ever sent to the AI but its own instructions; this is for a
filing, a message or a mistake that brings any in."""

from __future__ import annotations

import functools
import re

from tearsheet.prompts import load_prompt

EMAIL = re.compile(r"[\w.+%-]+\s?@\s?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
_KEY = re.compile(
    r"\b(?:sk|pk|rk)[-_][\w-]{12,}|\bAKIA[0-9A-Z]{12,}|\bgh[pousr]_\w{16,}|\bxox[a-z]-[\w-]{10,}"
    r"|\bBearer\s+[\w.~+/-]{12,}|\beyJ[\w-]{10,}\.[\w-]+|-----BEGIN [A-Z ]*PRIVATE KEY"
    # Any long run of letters and digits mixed, which no plain word or figure is.
    r"|\b(?=[A-Za-z_-]*\d)(?=[\d_-]*[A-Za-z])(?=\w*[A-Za-z]\w*\d\w*[A-Za-z]\w*\d)[A-Za-z0-9_]{24,}\b"
)
_PATH = re.compile(
    r"(?<![\w.])(?:~|/(?:Users|home|private|var|tmp|etc|opt|usr|Library|Applications|Volumes))/\S+"
    r"|\b[A-Za-z]:\\\S+|\bfile://\S+"
    r"|\b[\w-]+\.(?:sqlite3?|db|py|json|jsonl|log|env|yaml|yml|toml|md|pem|plist|app|asar)\b"
)
_WITHIN = re.compile(r"\{\{|\}\}|\"t\"\s*:|<source\b|</source", re.I)
RUN = 9  # words in a row that match the instructions word for word
_PROMPTS = ("chat_write", "chat_why", "chat_talk", "chat_plan", "chat_check")


def _runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return {tuple(words[n : n + RUN]) for n in range(len(words) - RUN + 1)}


@functools.cache
def _instructions() -> frozenset[tuple[str, ...]]:
    """The instructions in runs of words. Not what they give as an example of a reply, and not
    what they say Ask can do: a reply may use those."""
    runs: set[tuple[str, ...]] = set()
    for name in _PROMPTS:
        for part in load_prompt(name).text.split("\n\n"):
            if part.startswith("If they ask what you can do"):
                continue
            for piece in re.split(r"“[^”]*”|\"[^\"\n]*(?:\n[^\"\n]*)?\"", part):
                runs |= _runs(piece)
    return frozenset(runs)


def found(text: str, *, tags: bool = True) -> str | None:
    """What a reply's words hold that they may not, or None. `tags`: a figure's tag counts too."""
    for what, pattern in (("a key", _KEY), ("an email address", EMAIL), ("a file's place", _PATH)):
        if pattern.search(text):
            return what
    if tags and _WITHIN.search(text):
        return "its instructions"
    if _runs(text) & _instructions():
        return "its instructions"
    return None


def blanked(text: str) -> str:
    """A filing's words with any email address taken out."""
    return EMAIL.sub("[email left out]", text)
