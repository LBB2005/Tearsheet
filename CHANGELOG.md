# Changelog

All notable changes to Tearsheet are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- New report: the globe keeps its size and place whichever list or sector you point at or pick. The
  list's companies light up where they are, and a short list has its tickers on.
- The sidebar lights Reports or Chats, never the Ask row as well, and follows whatever you open. Dig
  deeper lights its company's row.
- Going from one report or page to another: the one on show stays until the next is ready, then the
  title, toolbar and page change together, with no empty page in between.
- Headings, margins, hover and picked looks, switches and ratings look the same on every page.

## [0.4.0-beta] - 2026-12-31

### Added

- A new start: dots gather into a globe, become the Tearsheet icon's sheet, and fly past as the app
  opens. It never holds the app back, and it isn't shown with Reduce motion or Animations off.
- Ask (⌘E): questions about your companies in plain words, answered with tables, charts and pages from
  the filings, each figure with its source. Fast answers from what is saved on your Mac. In depth
  also checks SEC for new filings and checks the answer a second time. It is general research, not
  personal advice.
- When the AI can't answer, Ask still starts with the figures you asked for, from what is saved, then
  shows the filings and ratings.
- Ask also chats: greetings, writing help and everyday questions get a normal reply, marked as not from
  your data. Facts about companies still come only from the data.
- Ask works out the debt, earnings per share and score parts of older reports again with the newest
  rules, from the filings each report read, and says so where they differ. The reports themselves
  never change.
- Chats beside Reports in the sidebar: every chat is kept, and can be searched, renamed, pinned to
  the top, and deleted with Undo.
- [How Tearsheet's results will be judged](docs/how-we-will-judge-it.md): what will count as a pass
  and as a failure, written before any prediction was graded.
- [What leaves your Mac](docs/what-leaves-your-mac.md): every site Tearsheet contacts or opens in your
  browser, and what the list cannot promise. A test fails when the code names a site that is not listed.
- Analyst ratings from Massive's paid analyst add-on, as a second choice in Settings, Data keys. They
  show only in a report's Analyst ratings view and are never saved. Not yet tested with a real paid
  plan.
- A lock on the rule files. A changed rule file with no new version fails a test, and a report made
  under edited rating rules logs no official prediction and says so.

### Changed

- Several reports at once: the report line writes a few reports side by side, so a long line takes a
  fraction of the time. Each report makes the same AI calls and checks as before. The page shows
  every report being written, and a click shows any of them.
- Analyst ratings are off until you choose a source for them in Settings, Data keys. One choice is
  a helper program of your own on your Mac.
- The prediction log shows its totals batch by batch as soon as grades exist, with a margin of error
  beside every figure that has one, under one of five labels that starts at "Too early to tell". Only
  a batch's 12-month result is judged. A prediction that could not be graded says so.
- The table of price moves on that page is now headed "Price moves since each report" and says it is
  not judged. The `grade` command prints the same label and totals.
- Grading rules version 2: a company's first prediction counts in each batch, in place of one a year
  across every method version. Grades are worked out as before.

### Security

- If your Mac's Keychain doesn't save a new data key, the old one is put back, and the message says
  so. When Tearsheet can't be sure of the old one, it says that instead. If you paste a second key
  while the first is still being checked, the second one is kept, and Cancel stops a key from being
  saved.
- A link in a report to a site that isn't on Tearsheet's list asks first, and shows the real address.
- Text that can't be a key is refused before it is sent or saved. If a service repeats your key in its
  answer, the key is taken out before the answer is stored. An answer that points to another address
  is never followed for a service that is sent a key.
- Data keys go only in the macOS Keychain, whatever other key store the Mac is set up with.
- The data folder, the database and the logs can be opened only by you. Folders from earlier versions
  are put right the next time Tearsheet starts.
- The window is refused every permission it could check for without asking, and any device. An update
  never goes back to an older version.
- The download page runs only its own script, and can contact only GitHub.
- Packages with known holes are updated, and every push is now checked for new ones.

### Fixed

- What Tearsheet says about its update check is now true of every copy: one that installs its own
  updates also downloads the new version and sends GitHub a random ID.
- Earnings per share over the last 12 months comes out right when a stock split falls between two
  of the filings it is added up from.
- Dividend yield comes out right after a stock split: dividends paid before it are counted in the
  shares of the day the price is from.
- A report made on the evening a stock split takes effect, before that day's price has arrived, no
  longer sets a price in old shares beside earnings per share and a share count in new ones. The
  price, earnings per share, share count, market value and price range are all in the shares of the
  day the price is from. That holds for the companies it is compared with too, and the chart, the
  watchlist, the downloads and later grading all read the report by that day.
- Reports from now on carry method version 5, because of these three fixes. No stored report, rating
  or grade is changed.
- A company with almost no book value, often after years of buybacks, no longer gets an impossible
  residual income value, such as millions of dollars a share. That method is left out when return on
  equity is above 100% or below -100%, or when average book value is zero or below. The report and
  the Excel download say so and why. This is method version 6. No stored report, rating or grade is
  changed.
- The cash flow valuation no longer takes a company's profit margin all the way to its peers' when
  that is far from today's. Over five years a margin can at most double or halve.
- Total debt is read from many more of the names companies file it under, always from one balance
  sheet, and never counted twice. It was missing or badly wrong for dozens of companies: Oracle's
  read as $7.2 billion instead of about $135 billion.
- Finance leases count as debt, because the company owes them like a loan. Microsoft's debt goes from
  about $35 billion to about $106 billion. Companies that already keep them inside a debt line are not
  counted twice.
- When a company pays more interest than the debt found in its filings' data explains, its value is no
  longer worked out as if it owed nothing. The cash flow valuation, EV/EBIT and the scores that count
  debt are left out, and the key numbers and the Excel download say why.
- A company that files no interest expense is no longer scored as if it paid none. The interest it
  paid, or its net interest expense, is used.
- Splits are checked against the share counts in the filings, so one missing from the price data no
  longer mixes old and new shares in earnings per share, as it did for Honeywell. These changes are
  method version 7. No stored report, rating or grade is changed.

## [0.3.1-beta] - 2026-12-30

### Changed

- New report opens at once. Its lists, the globe and what has happened since you were last here took
  one to two seconds to fill in with a large library, and now take about a tenth of a second.
- Tearsheet opens in about a quarter of the time it took.

## [0.3.0-beta] - 2026-12-29

### Added

- **Type a ticker** in the sidebar (it was Look up, ⌘K). Type a company from any page and press
  Return: its report opens, or Tearsheet writes one if there is none yet.
- On New report, Return adds a company and Return again starts its report. A longer list still
  waits for its button.

### Changed

- New report has a new look. Beside the field, every company in the S&P 500 is a dot on a globe,
  grouped by sector, with its rating's colour once it has a report. Point at the globe to magnify
  the companies there, press one to add it, drag to turn it. Pointing at a list (your watchlist,
  never researched, out of date and the rest) lights its companies. The lists are larger, and the
  sectors open in their place.
- While a report is written, the same dots show the companies it is compared with, then the AI
  reads, the sections and the checks as each is done, and spell the rating at the end. Under Reduce
  motion, or Animations set to Off, nothing moves.

## [0.2.2-beta] - 2026-12-22

### Changed

- Dig deeper matches the rest of the app. Its parts lie flat on the page with thin lines between
  them, in place of white boxes. Ratings are words in their colour, the past-year bars are thinner,
  and Refresh is a word until the mouse is on it. Every number and button is the same.

### Fixed

- The two small gaps behind the main sheet's rounded corners, beside the sidebar, take the
  sidebar's colour in place of a darker patch.
- In Dig deeper, a report with no price range stored shows one dash under "Low – base – high",
  not three in a row.

## [0.2.1-beta] - 2026-12-19

### Changed

- First-time setup has a new look: the question sits in a sky over a lit horizon, with what is done
  on the ground under it, and the three plan choices stand side by side. Every word, button and
  step is the same, and it follows the look and the light or dark shade picked on Appearance.

## [0.2.0-beta] - 2026-12-19

### Added

- Refresh, section by section. **Refresh** now makes a new, dated version of a report that rewrites
  only the sections that are out of date and carries the rest over with their dates, their
  citations and any open flags. The rating, range, score and valuation are always worked out again
  from today's data, so an updated version makes the same prediction a full report would, and it is
  official by the same 30-day rule. The confirm lists each section with when it was written and why
  it is out of date (a newer 10-K or 10-Q, an earnings release, a peer's 10-K, News older than 7
  days, Trends older than 90 days, a newer prompt), with a tick box each, the AI calls and time, and
  "Write a full report instead". Nothing out of date offers **Update the numbers only** (no AI
  calls). A carried section is checked again by the skeptic when the rating has moved.
- Each section of an updated version shows its date under its heading, in the report and in the
  PDF, Excel and slide-deck downloads: "Written 5 Nov · no new 10-K since · figures as of 5 Nov",
  "Updated 27 Nov".
- The report's date menu labels each version "full" or "updated (4 of 6 sections)" and lists every
  version of the company.
- The line plans updates. For companies that already have a report, the plan card offers **Update
  what's out of date** (the default), **Write full reports** or **Leave out**, counts each kind,
  gives the AI calls and time, and says when the next official slots open. A new quick add,
  **Out of date (N)**, queues an update for every company with something out of date, oldest first.
- The Watchlist's **Queue** plans updates too, and when nothing needs one it says why and when the
  next official slot opens ("All 11 are up to date. The next official slot opens Dec 9.").
- The engine CLI's `run --full --update [--sections risks,news]`, for tests.

- Export all data: **File → Export All Data…**, or **Export… → Excel, all data** in the
  prediction log, saves one Excel file to Downloads with every company's latest prediction, every
  prediction, the report's key numbers with peer medians and percentiles, the factor scores, and
  the stored daily closes. It is made from what Tearsheet has stored, with no AI. The log's CSV is
  unchanged, under **Export… → CSV**.
- An update banner: at launch and at most once a day, Tearsheet asks GitHub for the newest version
  and shows "Tearsheet X is out · Download · What's new · Dismiss" when a newer one is out. Turn it
  off with **Check for updates** in Settings → About and help.
- Signing with an Apple Developer ID, notarization and electron-updater are wired in and switch on
  only when the signing variables are set ([docs/launch/signing.md](docs/launch/signing.md)). Builds
  are still signed ad hoc.
- Contributing guide, code of conduct, security policy, issue forms and a pull-request template.
- A secret scan (gitleaks) in CI, and an optional pre-commit hook.
- **Esc** or **⌘,** on Settings goes back to the page you opened it from. Esc in a field, a menu or
  a pop-up still only closes that.
- A move note: one sentence on how the stock has moved since its report, beside the S&P 500 over
  the same days, and whether the move agrees with the rating. It shows above each report, in the
  sidebar's hover and in the Watchlist's detail, with a small line of the move.
- The app runs on Electron 45.

### Changed

- Tearsheet is signed with an Apple Developer ID and notarized by Apple. macOS opens it like any
  other app from the web, with no Open Anyway steps. Coming from 0.1.0-beta, macOS asks once for
  your Mac password so Tearsheet can use the keys it saved: type it and click Always Allow.
- From this version on, a new version downloads in the background and installs when you quit
  Tearsheet, instead of a line under the toolbar. **Check for updates** in Settings → About and help
  still turns it off. Copies of 0.1.0-beta still show the line and need this download once.
- First-time setup asks one question at a time, in large type, with three bars at the top and what
  is done at the foot. The clicks are the same. The install commands open with **Show the
  commands**, and **Start Tearsheet** shows on the last screen.

### Fixed

- Test builds, and builds with no certificate set, are signed ad hoc again on a Mac whose keychain
  holds a Developer ID with a hyphen in its name. electron-builder had matched the hyphen and signed
  them with that Developer ID, which took about an hour a build.
- A signed build takes minutes instead of about an hour. It signs only the engine's programs, not
  its 8,000-odd data files, which the app's signature already covers.
- Setup no longer says "You're ready" while a Claude sign-in is still open.
- **Get a free key**, in setup and in Settings → Data keys, opens Massive's sign-up and keys page, not
  its front page.
- The report's date at the top shows the day it was written where you are: a report written at
  10 pm on Nov 27 no longer reads Nov 28.
- Time and AI-call estimates for the line come from your own finished reports, not a fixed 40
  calls a report.
- A REIT that tags its rent only as lease income now has the right revenue. Camden's read $15M
  for $1.55B (an operating margin of 8,627.9%), and Equity Residential's was blank. A REIT with no
  total revenue tag now takes the larger of its lease income and its contract revenue. Other
  companies are unchanged. METHOD_CODE_VERSION is 4.
- CI's engine lint step (a formatting slip in a test file).

## [0.1.0-beta] - 2026-11-11

The first download, a beta for a few friends. Apple silicon only; signed ad hoc, so macOS asks you
to click **Open Anyway** the first time.

### Added

- **One cited report per company.** Type an S&P 500 ticker or name. Code makes every number from
  SEC filings, Massive prices and FRED data; your own Claude Code or Codex reads the filings and
  writes the text, and checks remove any claim its sources don't support. Each point links to the
  filing section or press release it came from, with a **Flag** link to report a wrong one.
- **A code-made rating.** Buy, Hold or Sell from six factor scores, with a 12-month bear, base and
  bull price range and how uncertain it is. The AI is never asked for a number.
- **The prediction log.** The first rated report on each company in any 30 days is logged as an
  official prediction that can't be changed, and graded at 3, 6 and 12 months.
- **The report line.** Queue several companies, a sector, or the whole S&P 500; it waits for usage
  limits and carries on by itself, and never goes past 80% of a usage window without asking.
- **Downloads:** a PDF company note, a slide deck and an Excel workbook from each report.
- **20+ looks, light and dark,** with every colour, font and size adjustable in Settings → Appearance.
- **One setup screen** that finds or installs Claude Code or Codex, signs it in, runs a safety check,
  and helps you get the free Massive and FRED keys. Keys live in the macOS Keychain.
- **Settings → About and help:** the versions, Send feedback (opens your own Mail), Copy diagnostics
  (scrubbed of emails, keys and your home folder), the terms, privacy and how to uninstall.
- A packaged `Tearsheet.app` with its own Python 3.12 inside, and `scripts/release.sh` for the DMG
  and zip.

### Security

- Release builds ignore every development and test switch, refuse Chromium's remote-debugging
  switches, and turn off `ELECTRON_RUN_AS_NODE`, `NODE_OPTIONS` and Node's `--inspect` with
  Electron's fuses. The window runs sandboxed with context isolation and a strict content-security
  policy.
- Your AI tool runs with no tools, no user settings and its session history off, and text from
  filings and web pages is fenced so it can't pose as instructions.
- An online off switch for the Install button, for copies already handed out.

[Unreleased]: https://github.com/LBB2005/Tearsheet/compare/v0.4.0-beta...HEAD
[0.4.0-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.3.1-beta...v0.4.0-beta
[0.3.1-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.3.0-beta...v0.3.1-beta
[0.3.0-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.2.2-beta...v0.3.0-beta
[0.2.2-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.2.1-beta...v0.2.2-beta
[0.2.1-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.2.0-beta...v0.2.1-beta
[0.2.0-beta]: https://github.com/LBB2005/Tearsheet/compare/v0.1.0-beta...v0.2.0-beta
[0.1.0-beta]: https://github.com/LBB2005/Tearsheet/releases/tag/v0.1.0-beta
