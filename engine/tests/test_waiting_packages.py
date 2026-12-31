"""Packages with a known hole and no fixed version (scripts/audit_python.py prints them as
"waiting"): the engine never reaches the affected code. When one of these fails, or a fix comes
out, look at the package again."""

from __future__ import annotations

import re
import sys
from importlib.util import find_spec
from pathlib import Path

import orjson
import pytest

from tearsheet.data import sec

SRC = Path(sec.__file__).parents[1]


def _sources(folder: Path) -> dict[Path, str]:
    return {p: p.read_text(errors="replace") for p in folder.rglob("*.py")}


def test_orjson_reads_and_writes_nothing_of_the_engines(monkeypatch):
    """edgartools brings it in. The engine uses only edgartools' filing parser, which makes no
    requests and reads no JSON."""
    engine = "\n".join(_sources(SRC).values())
    assert "orjson" not in engine
    assert set(re.findall(r"(?:from|import) (edgar[\w.]*)", engine)) == {"edgar.documents"}

    def reached(*args, **kwargs):
        pytest.fail("the engine reached orjson")

    monkeypatch.setattr(orjson, "loads", reached)
    monkeypatch.setattr(orjson, "dumps", reached)
    filing = "<html><body>" + "".join(
        f"<p><b>Item {n}. {title}</b></p><p>{'Words about it. ' * 40}</p>"
        for n, title in (("1", "Business"), ("1A", "Risk Factors"), ("7", "MD&amp;A"))
    )
    sec.split_sections(filing + "</body></html>", "10-K")


def test_pillows_imagemath_is_never_loaded():
    """python-pptx brings Pillow in, to size pictures; the hole is in ImageMath."""
    import tearsheet.export.deck  # noqa: F401

    pptx = Path(find_spec("pptx").origin).parent
    for path, text in {**_sources(SRC), **_sources(pptx)}.items():
        assert "ImageMath" not in text, path
    assert "PIL.ImageMath" not in sys.modules
