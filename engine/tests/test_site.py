"""The download page's content rules (site/index.html): only its own script and style run."""

from __future__ import annotations

import base64
import hashlib
import re

from tests.test_docs_links import ROOT

PAGE = (ROOT / "site/index.html").read_text()


def _hash(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def _rules() -> dict[str, str]:
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', PAGE)
    assert policy, "the page has no Content-Security-Policy"
    return dict(part.strip().split(" ", 1) for part in policy[1].split(";"))


def test_only_the_pages_own_script_and_style_may_run():
    rules = _rules()
    scripts = re.findall(r"<script>(.*?)</script>", PAGE, re.S)
    styles = re.findall(r"<style>(.*?)</style>", PAGE, re.S)
    assert rules["script-src"] == " ".join(map(_hash, scripts))
    assert rules["style-src"] == " ".join(map(_hash, styles))
    assert len(re.findall(r"<script\b", PAGE)) == len(scripts)  # none from another site
    assert not re.search(r"<[^>]+\s(?:on[a-z]+|style)=", PAGE)  # the policy would block these


def test_everything_else_is_shut_and_its_one_request_goes_to_github():
    rules = _rules()
    assert rules["default-src"] == rules["base-uri"] == rules["form-action"] == "'none'"
    assert rules["img-src"] == rules["font-src"] == "'self'"
    assert rules["connect-src"] == "https://api.github.com"
    assert "unsafe" not in " ".join(rules.values())


def test_the_policy_comes_before_anything_it_covers():
    first = min(PAGE.index(tag) for tag in ("<link", "<style", "<script", "<img"))
    assert PAGE.index("Content-Security-Policy") < first


def test_a_download_link_only_ever_points_at_this_projects_releases():
    assert "startsWith(`https://github.com/${repo}/releases/download/`)" in PAGE
