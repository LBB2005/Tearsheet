"""The links in the public pages: each one to a file points at a file that is there.

It opens no web address."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PASS_MARKS = "docs/how-we-will-judge-it.md"
ADDRESSES_PAGE = "docs/what-leaves-your-mac.md"
PAGES = ["README.md", "SUPPORT.md", PASS_MARKS, ADDRESSES_PAGE]

LINK = re.compile(r"""\]\(([^)\s]+)[^)]*\)|(?:src|srcset|href)="([^"]+)\"""")
WEB = re.compile(r"[a-z][a-z0-9+.-]*:|#|//", re.IGNORECASE)


def file_links(page: str) -> list[str]:
    found = (a or b for a, b in LINK.findall((ROOT / page).read_text()))
    return [link.split("#")[0] for link in found if not WEB.match(link)]


def section(page: str, heading: str) -> str:
    text = (ROOT / page).read_text()
    assert f"\n{heading}\n" in text, f"{page} has no heading {heading!r}"
    return re.split(r"\n## ", text.split(f"\n{heading}\n", 1)[1])[0]


@pytest.mark.parametrize("page", PAGES)
def test_every_link_to_a_file_points_at_one_that_exists(page):
    base = (ROOT / page).parent
    assert [link for link in file_links(page) if not (base / link).exists()] == []


def test_the_links_are_found():
    links = file_links("README.md")
    assert {"LICENSE", "docs/designs/tearsheet.md", "docs/images/report-dark.webp"} <= set(links)


def test_the_readme_says_how_results_will_be_judged():
    assert f"]({PASS_MARKS})" in section("README.md", "## How accurate is it?")


def test_the_readme_links_to_the_full_list_of_sites():
    assert f"]({ADDRESSES_PAGE})" in section("README.md", "## What leaves your Mac")
