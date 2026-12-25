"""Settings → What leaves your Mac (design §12; docs/launch/launch-readiness.md, M10)."""

from __future__ import annotations

from tearsheet import config, server
from tests.test_docs_links import ROOT


def names(rows) -> list[str]:
    return [r["name"] for r in rows]


def test_the_list_names_both_ai_tools_and_only_services_still_used(database):
    settings = config.Settings(database.conn)
    with database.conn:  # the default: article reading never turned on
        database.conn.execute("DELETE FROM settings WHERE key = 'news_articles'")
    rows = server.services(settings)
    text = " ".join(f"{r['name']} {r['key']} {r['sent']}" for r in rows)
    assert "Codex (OpenAI)" in text and "Claude Code (Anthropic)" in text
    assert "web search" in text  # the AI tool searches the web for news links
    assert "goes only to SEC" in text
    # No longer contacted: iShares (M3) and Alpha Vantage (unused). Benzinga never is: for analyst
    # ratings Tearsheet asks Massive, whose add-on carries Benzinga's.
    for gone in ("iShares", "Alpha Vantage", "Benzinga"):
        assert gone not in text
    # Codex always sends the user's own instruction file (ai/codex.py, USER_INSTRUCTION_FILES).
    assert "~/.codex/AGENTS.md" in text
    # The off switch's file and the install scripts.
    assert "GitHub" in text and "claude.ai and chatgpt.com" in text
    # The update banner's check (app/src/main/updates.ts), which can be turned off.
    update = next(r for r in rows if r["name"] == "GitHub (update check)")
    assert "a day" in update["sent"] and "Check for updates" in update["sent"]
    # A copy that installs its own updates does more than ask once. The page adds the full stop.
    assert update["sent"] == (
        "At most once a day, asks GitHub for the newest version number. A copy that installs its "
        "own updates also downloads the new version from GitHub and sends a random ID that it "
        "made and keeps on this Mac. Nothing about you or your reports is sent. Turn it off with "
        "Check for updates in Settings, About and help"
    )
    for page in ("README.md", "docs/what-leaves-your-mac.md"):
        assert f"{update['sent']}." in (ROOT / page).read_text().replace("**", ""), page
    news = next(r for r in rows if r["name"] == "News sites")
    assert "doesn't download" in news["sent"]


def test_turning_article_reading_on_changes_the_news_row(database):
    settings = config.Settings(database.conn)
    settings.set("news_articles", "on")
    rows = server.services(settings)
    assert "News sites" not in names(rows)
    assert server.NEWS_READ in rows
    assert len(rows) == len(server.SERVICES)


def test_the_helper_is_listed_only_while_it_is_chosen(database):
    settings = config.Settings(database.conn)
    assert server.HELPER not in server.services(settings)
    settings.set("analyst_source", "helper")
    rows = server.services(settings)
    assert server.HELPER in rows and len(rows) == len(server.SERVICES) + 1
    assert server.HELPER == {
        "name": "A helper program on this Mac",
        "key": "None",
        "cost": "Free",
        "sent": "Requests for analyst ratings on the companies you research go to "
        "127.0.0.1:8765 on this Mac. They do not leave it",
    }
    settings.set("analyst_source", "off")
    assert server.HELPER not in server.services(settings)


def test_the_massive_row_names_analyst_ratings_only_while_it_is_the_source(database):
    settings = config.Settings(database.conn)

    def massive() -> dict[str, str]:
        (row,) = (r for r in server.services(settings) if r["name"] == "Massive")
        return row

    plain = {
        "name": "Massive",
        "key": "Your free key",
        "cost": "Free plan",
        "sent": "The tickers researched and their peers, and whole-market daily prices",
    }
    for source in ("off", "helper"):
        settings.set("analyst_source", source)
        assert massive() == plain
    settings.set("analyst_source", "massive")
    assert massive() == {
        **plain,
        "cost": "Free plan. The analyst add-on is paid",
        "sent": f"{plain['sent']}. With Massive's analyst add-on chosen: also requests for analyst "
        "ratings on a company when you open its Analyst ratings view. Not yet tested with a real "
        "paid plan",
    }
    rows = server.services(settings)
    assert len(rows) == len(server.SERVICES) and "Benzinga" not in str(rows)
