"""The links in the public pages: each one to a file points at a file that is there.

It opens no web address."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PASS_MARKS = "docs/how-we-will-judge-it.md"
ADDRESSES_PAGE = "docs/what-leaves-your-mac.md"
HARD_QUESTIONS = "docs/hard-questions.md"
PAGES = ["README.md", "SUPPORT.md", PASS_MARKS, ADDRESSES_PAGE, HARD_QUESTIONS]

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


def test_the_readme_headings_the_website_links_to_still_exist():
    site = (ROOT / "site/index.html").read_text()
    linked = set(re.findall(r"github\.com/LBB2005/Tearsheet#([\w-]+)", site))
    assert linked == {
        "faq",
        "how-accurate-is-it",
        "how-the-rating-works",
        "what-it-does",
        "what-leaves-your-mac",
        "what-you-need",
    }
    headings = re.findall(r"^#+ (.+)$", (ROOT / "README.md").read_text(), re.MULTILINE)
    # GitHub's address for a heading: lower case, no punctuation, a hyphen for each space.
    assert linked <= {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


def test_every_hard_question_says_what_backs_its_answer():
    questions = re.split(r"^## ", (ROOT / HARD_QUESTIONS).read_text(), flags=re.MULTILINE)[1:]
    assert len(questions) == 11
    for question in questions:
        title, _, answer = question.partition("\n")
        assert title.endswith("?"), title
        *words, backing = answer.strip().split("\n\n")
        assert words, title
        assert backing.startswith("Backed by:") and LINK.search(backing), title


def test_the_readme_and_the_website_link_to_the_hard_questions():
    assert f"]({HARD_QUESTIONS})" in section("README.md", "## FAQ")
    link = f"https://github.com/LBB2005/Tearsheet/blob/main/{HARD_QUESTIONS}"
    assert f'<a href="{link}">Hard questions</a>' in (ROOT / "site/index.html").read_text()
