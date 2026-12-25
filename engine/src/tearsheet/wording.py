"""The fixed lines every report, download and log carries, in one place so they read the same
everywhere (docs/launch/launch-readiness.md, S1 and S6). The app keeps its own copy of the same
words in app/src/shared/wording.ts; a test on each side checks they match."""

from __future__ import annotations

# The one "not advice" wording (S6). The short form sits under the rating and in every download's
# footer; the long form opens a report file and closes the report in the app.
ADVICE_SHORT = "General research, not personalised investment advice."
ADVICE_LINE = ADVICE_SHORT + " Check the sources and make your own decisions."

# Said in every place that describes Massive's analyst add-on as a source of analyst ratings
# (data/analyst_massive.py), until someone whose Massive plan has it has seen the side view work.
ANALYSTS_UNTESTED = "Not yet tested with a real paid plan."

# Massive's terms forbid passing its data on (S1), and the PDF, deck and workbook hold prices.
PRICES_LINE = "Prices from Massive, for your own use."

# Under Dig deeper's AI take, in its Next move box (Liam, 17 Nov 2026).
TAKE_LINE = "The Buy price is the report’s, worked out by code. The AI never sets a price."

# An updated version of a report (a section refresh): its mode note, before the line saying
# whether a prediction was logged, and its line in the methodology.
UPDATED_NOTE = "Updated version: {rewritten} of {sections} sections rewritten. "
UPDATED_FROM = (
    "Updated from the report of {day}; the other sections are carried over with their dates."
)

# Why an updated version's section says what it does (its `origin`): a section left unticked
# that a filing out after the refresh was confirmed dates; a carried section whose figures moved
# (section_refresh.NUMBER_MOVE); one rewritten because its check against the new rating flagged it.
LATE_FILING = "A new {label} came out on {filed:%-d %b}, after this refresh was confirmed"
FIGURES_MOVED = "Its figures moved more than 10%"
RECHECKED = "Checked again against the new rating"
# A section the update was to rewrite that carries its old text instead: the rewrite came out
# with no sentence left (or couldn't be written), or the run stopped before drafting it.
KEPT_OLD = "Couldn't be updated on {today:%-d %b}; this is the {written:%-d %b} text."
NOT_UPDATED_YET = "Not updated yet: the run stopped. This is the {written:%-d %b} text."

# The app's Refresh confirm, under its sections (app/src/shared/wording.ts): an updated version
# rewrites only the sections ticked, and code works out the rest again.
ALWAYS_REDONE = "Rating, range, score and valuation are always worked out again from today’s data."

# add_to_line's answer when Cancel all came while it was asking SEC what is out of date: the
# companies it was checking aren't added (server.m_add_to_line).
LINE_CLEARED_WHILE_CHECKING = (
    "The line was cleared while this was being checked, so nothing was added."
)

# Why a News or Industry trends section that is current has no sentence (section_refresh.check):
# the version it comes from had nothing to write it from. The Refresh confirm shows it in its
# Why column, and an updated version's heading after the date.
NOTHING_FOR_NEWS = "No press releases or articles to write from"
NOTHING_FOR_TRENDS = "No peer filings to write from"

# The date line under each section heading of an updated version (render.origin_line), e.g.
# "Written 5 Nov · no new 10-K since" or "Updated 26 Nov · new 10-Q · figures as of 5 Nov".
HEADING_JOIN = " · "
HEADING_UPDATED = "Updated {day}"
HEADING_WRITTEN = "Written {day}"
HEADING_SINCE = "{why} since"
HEADING_FIGURES = "figures as of {day}"

# Why the line's plan leaves a company with a report out (batch.Skip): Leave out (existing
# "leave") names its newest report's day, on the Mac's calendar ("Nov 2", as the line's other
# reasons do); an update with nothing out of date and no official slot open; and one whose
# filing list SEC didn't give (server._check_updates), so it couldn't be checked.
LINE_HAS_REPORT = "{ticker} has a report from {day}."
LINE_UP_TO_DATE = "{ticker} is up to date."
LINE_UNCHECKED = (
    "SEC's filing list didn't answer for {ticker}, so it wasn't checked. Try again later."
)
# The plan's SEC check stopped: SEC itself isn't answering (a 5xx or a 429, after the retries,
# for server.SEC_DOWN_AFTER companies in a row), so it doesn't wait out every company's retries.
LINE_SEC_NOT_ANSWERING = (
    "SEC isn't answering right now, so the plan couldn't be checked. Try again later."
)
