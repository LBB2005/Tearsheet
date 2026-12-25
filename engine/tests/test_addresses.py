"""The list of every site Tearsheet contacts or opens (docs/addresses.json): the engine's source
names no site outside it, and the page, the README and the in-app list agree with it. The app's
half of these checks is app/src/shared/addresses.test.ts."""

from __future__ import annotations

import json
import re
from pathlib import Path

from tearsheet import config, server
from tearsheet.wording import ANALYSTS_UNTESTED
from tests.test_docs_links import ADDRESSES_PAGE, ROOT, section

ENGINE = ROOT / "engine/src/tearsheet"
LISTED = json.loads((ROOT / "docs/addresses.json").read_text())
CONTACTED = {site: e for site, e in LISTED.items() if "contacted" in e["groups"]}
BROWSER = {site: e for site, e in LISTED.items() if "browser" in e["groups"]}

# Names the engine's source holds and never contacts.
IGNORED = {
    "example.com",  # a made-up address, bait in the AI tools' safety check (ai/lockdown.py)
    "www.ishares.com",  # one iShares file's address, for replaying a report that stored it
    "schemas.openxmlformats.org",  # the name of a file-format standard inside the slide deck
    "json-schema.org",  # the name of the schema standard the protocol is written in
}
SITE = re.compile(rb"https?://([A-Za-z0-9.-]*[A-Za-z0-9])")


def sites_in(folder: Path) -> dict[str, str]:
    """Each site named in a web address under `folder`, and one file that names it."""
    return {
        site.decode().lower(): str(path.relative_to(folder))
        for path in sorted(folder.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
        for site in SITE.findall(path.read_bytes())
    }


def test_the_engine_names_no_site_that_isnt_listed():
    named = sites_in(ENGINE)
    assert {"api.massive.com", "data.sec.gov", "127.0.0.1"} <= set(named)  # the search works
    unlisted = {site: where for site, where in named.items() if site not in {*LISTED, *IGNORED}}
    assert unlisted == {}, "Add each site to docs/addresses.json and docs/what-leaves-your-mac.md."


def test_no_ignored_name_is_listed():
    assert IGNORED.isdisjoint(LISTED)


def test_the_page_shows_every_listed_site_in_its_entrys_words():
    contacted = section(ADDRESSES_PAGE, "## Sites Tearsheet contacts")
    for site, e in CONTACTED.items():
        row = f"| {e['shown']} | {e['by']} | {e['when']} | {e['why']} | {e['depends_on']} |"
        assert row in contacted, site
    opened = section(ADDRESSES_PAGE, "## Sites opened in your browser")
    for site, e in BROWSER.items():
        assert f"| {e['shown']} | {e['opened_when']} |" in opened, site
    # And no row the list doesn't hold.
    assert contacted.count("\n| ") == len(CONTACTED) + 2
    assert opened.count("\n| ") == len(BROWSER) + 2


def test_every_contacted_site_has_its_readme_row():
    table = section("README.md", "## What leaves your Mac")
    for site, e in CONTACTED.items():
        assert f"\n| {e['readme_row']} |" in table, site


def test_every_contacted_site_has_its_in_app_row():
    rows = {r["name"] for r in (*server.SERVICES, server.NEWS_READ, server.HELPER)}
    assert {site: e["app_row"] for site, e in CONTACTED.items() if e["app_row"] not in rows} == {}


def test_the_massive_entry_and_the_page_name_analyst_ratings_with_the_honesty_line():
    line = ANALYSTS_UNTESTED.rstrip(".")
    words = " ".join(str(v) for v in LISTED["api.massive.com"].values())
    page = " ".join((ROOT / ADDRESSES_PAGE).read_text().split())
    for text in (words, page):
        assert "analyst ratings" in text and line in text
        for path in (config.MASSIVE_ANALYST_COUNTS, config.MASSIVE_ANALYST_CHANGES):
            assert path.removesuffix("/{ticker}") in text
    assert (
        "Massive's analyst add-on carries Benzinga's ratings. For analyst ratings Tearsheet asks "
        "Massive only." in page
    )


def test_the_news_sites_entry_points_at_the_shipped_list():
    assert (ROOT / LISTED["news sites"]["list"]).samefile(ENGINE / "methodology/allowlist.yaml")
