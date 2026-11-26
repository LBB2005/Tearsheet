"""The fixed lines every report, download and log carries, in one place so they read the same
everywhere (docs/launch/launch-readiness.md, S1 and S6). The app keeps its own copy of the same
words in app/src/shared/wording.ts; a test on each side checks they match."""

from __future__ import annotations

# The one "not advice" wording (S6). The short form sits under the rating and in every download's
# footer; the long form opens a report file and closes the report in the app.
ADVICE_SHORT = "General research, not personalised investment advice."
ADVICE_LINE = ADVICE_SHORT + " Check the sources and make your own decisions."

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
