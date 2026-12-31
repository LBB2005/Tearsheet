<div align="center">

<img src="docs/images/icon.png" width="96" alt="Tearsheet's app icon">

# Tearsheet

**Type an S&P 500 ticker. Get one research report in which every claim is cited.**

A free Mac app. Code works out the numbers and the Buy/Hold/Sell rating from public data.<br>
Your own Claude Code or Codex reads the filings and writes the text.

[![Latest release](https://img.shields.io/github/v/release/LBB2005/Tearsheet?include_prereleases&label=release)](https://github.com/LBB2005/Tearsheet/releases)
[![CI](https://github.com/LBB2005/Tearsheet/actions/workflows/ci.yml/badge.svg)](https://github.com/LBB2005/Tearsheet/actions/workflows/ci.yml)
[![macOS 15+ on Apple silicon](https://img.shields.io/badge/macOS-15%2B%20%C2%B7%20Apple%20silicon-111111?logo=apple&logoColor=white)](#what-you-need)
[![Free](https://img.shields.io/badge/price-free-2ea44f)](#faq)
[![AI: Claude Code or Codex](https://img.shields.io/badge/AI-Claude%20Code%20or%20Codex-6e56cf)](#what-you-need)
[![MIT licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

[Get it](#get-tearsheet) · [How the rating works](#how-the-rating-works) · [How accurate is it?](#how-accurate-is-it) · [What leaves your Mac](#what-leaves-your-mac) · [FAQ](#faq)

</div>

<br>

<!-- Hero GIF: recorded from a hidden test build on a copy of the data (docs/launch/prelaunch-checklist.md).
     Replace docs/images/hero.gif to change it; keep it under about 5 MB. -->
<p align="center">
  <img src="docs/images/hero.gif" width="100%" alt="Tearsheet in use: on a report for Prudential, Look up opens, TGT is typed, Target's report appears with a Buy rating and a score of 95, and the numbers column scrolls down to Key metrics against the peer median.">
</p>

> [!WARNING]
> **General research, not personalised investment advice.** Tearsheet doesn't know your goals or your portfolio. It doesn't claim to beat the market, and it doesn't trade. Check the sources and make your own decisions.

## What it does

- **One report per company.** Type a ticker or a name, like NVDA or Nvidia, and get a full report. Your first one takes about 20 minutes, because free price data comes in slowly; after that, each takes a few minutes.
- **Every claim is cited.** Each point links to the filing section or press release it came from, so you can check it in one click.
- **Code makes the rating, not AI.** The score, the Buy/Hold/Sell rating and the 12-month price range all come from code and public data. The AI is never asked for a number.
- **An honest range.** Each report gives a bear, base and bull price for 12 months from now, and says how uncertain it is.
- **A record you can't edit.** The first report on each company is logged as a prediction and graded at 3, 6 and 12 months.
- **Runs on your Mac.** No account, no server, no tracking. It uses the Claude or ChatGPT plan you already pay for and free data (SEC, Massive, FRED).

## Why Tearsheet?

There are good free places to look up a stock. Tearsheet does a different job: it writes the report you would write yourself after reading the filings, and shows its working.

- **Compared with Yahoo Finance and other quote sites:** they give you prices, ratios and headlines, and leave the reading and the conclusion to you. Tearsheet reads the 10-K, 10-Q and press releases for you and writes a report where each point links to the sentence it came from.
- **Compared with Seeking Alpha:** its articles come from many authors with many views, and many of its ratings and tools need a paid subscription. Tearsheet's rating comes from one method that is written down in this repository, the same for every company, and any past report can be replayed to check its numbers.
- **Compared with asking ChatGPT or Claude directly:** a chat can mix up figures or quote a number it can't source. In Tearsheet, code works out every number from SEC, Massive and FRED data, the AI is never asked for one, and checks remove any claim its sources don't support. It still uses the plan you already pay for.
- **What it is not:** a trading tool, personal advice, or proven. It covers the S&P 500 only, a report takes a few minutes (about 20 for your first), and the prediction log has no graded results yet ([How accurate is it?](#how-accurate-is-it)).

## A closer look

### The report

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/report-dark.webp">
  <img src="docs/images/report-light.webp" alt="A Tearsheet report for Target (TGT): a Buy rating with a score of 95, the price, the estimated value, a chart of the past year and the 12-month bear, base and bull range, the six factor scores, and a summary in which each point links to the SEC filing it came from.">
</picture>

A summary up top, then the full report: the business, risks, recent results, news and views, industry trends, and what to watch. Open the chart beside it to see the price, its peers, the S&P 500, the filings the report read and the price that would change the rating. **Key numbers** under the chart compare the company with the median of its peers.

<table>
  <tr>
    <td width="64%"><img src="docs/images/report-chart.webp" alt="The report with the chart open beside it: a year of Target's price, the filings the report read marked on the timeline, the buy-trigger price as a dashed line, and the trading volume."></td>
    <td width="36%"><img src="docs/images/key-numbers.webp" alt="The Key numbers table: size and value, profit and cash, each figure next to the peer median, for example P/E 17.2 against peers' 28.3."></td>
  </tr>
</table>

### Downloads: PDF, slide deck and Excel

Every report saves as a PDF company note, a slide deck or an Excel workbook with the numbers behind it.

<p align="center">
  <img src="docs/images/pdf-page.webp" width="560" alt="Page 1 of a downloaded PDF company note for Target: the rating, the 12-month range, six key points with footnotes to their sources, a price chart and a Key numbers table.">
</p>

### The prediction log

Every official prediction, with filters, its due grades, and a chart that compares any of them with the S&P 500. Totals show as soon as grades exist, under a label that starts at "Too early to tell". Export the whole log as a CSV.

<img src="docs/images/prediction-log.webp" alt="The prediction log: 251 predictions, none graded yet, a table with each company's rating, its 3-month grade date and its range, and a chart of six companies' returns against the S&P 500.">

### The report line

Queue a few companies, a whole sector or all of the S&P 500. Tearsheet writes the reports a few at a time, side by side, skips companies with a recent report, and waits for your AI plan's usage limit to reset when it runs low.

<img src="docs/images/report-line.webp" alt="The home screen with a plan to write 247 reports one after another: about 7 hours, skipping 253 companies that have a report from the last 30 days.">

### 20+ looks, light and dark

Pick a look, then change the accent colour, text size, glow and corners. Or import a theme from a file.

<img src="docs/images/looks.webp" alt="The same report in four looks: Amber (dark), Evergreen (light), Dusk (dark) and Graphite (light).">

<table>
  <tr>
    <td><img src="docs/images/appearance-light.webp" alt="Settings, Appearance, in light mode: six looks, More looks, and Import a theme."></td>
    <td><img src="docs/images/appearance-dark.webp" alt="Settings, Appearance, in dark mode."></td>
  </tr>
</table>

### One setup screen

The first time you open it, setup asks one question at a time. It finds your AI tool, or installs it if it's missing, and asks for your free price key. It fills in the rest by itself when it can.

<p align="center">
  <img src="docs/images/first-run-setup.webp" width="640" alt="The first setup question, Which AI do you pay for?, with three choices: a Claude plan, a ChatGPT plan, or both.">
</p>

## Get Tearsheet

### What you need

- **A Mac with Apple silicon** (M1 or later) **running macOS 15 Sequoia or later.** Intel Macs aren't supported. The Python libraries Tearsheet ships with need macOS 15.
- **Claude Code or Codex,** signed in with a paid Claude or ChatGPT plan. Setup can install either one for you. With both, each report's draft is also checked by the other tool.
- **A free Massive key** for prices. Without it, reports can't be rated. Setup links you to the sign-up page; it takes about a minute.
- **A free FRED key** for economic figures. Optional: reports leave those figures out without it.
- **Analyst ratings,** optional and off by default. They need Massive's paid analyst add-on on the same Massive key. Not yet tested with a real paid plan.
- **A contact email for SEC,** which asks every program that downloads filings for one. Setup fills it in from your Claude sign-in, and it goes only to SEC.

Keys are kept in your Mac's Keychain, never in a file.

### Download

Download the `.dmg` from [Releases](https://github.com/LBB2005/Tearsheet/releases), open it, drag Tearsheet to Applications, and double-click it there.

Tearsheet is signed with an Apple Developer ID and notarized by Apple (from 0.2.0-beta), so macOS opens it like any other app from the web: the first time, it asks whether to open it, and you click **Open**.

Coming from 0.1.0-beta, macOS asks once for your Mac password so Tearsheet can use the keys it saved. Type it and click **Always Allow**. Your reports and settings stay.

### Build from source

You need macOS on Apple silicon, Node.js and npm, Python 3.12 and [`uv`](https://docs.astral.sh/uv/). From the repository root:

```bash
cd engine && uv sync && cd ../app && npm install && npm run build && npm start
```

To make a `Tearsheet.app` you can double-click (about 760 MB, with its own Python inside):

```bash
cd app && npm run package
```

It lands in `app/dist/mac-arm64/`. This build is signed ad hoc, so it is for the Mac it was built on. [For developers](#for-developers) has the rest.

## How the rating works

Code makes the rating. The AI only writes the text around it.

1. **Data.** Code downloads the company's filings from SEC, daily prices from Massive and economic series from FRED.
2. **Peers.** The company is compared with the 40 largest companies in its sector.
3. **Score (0–100).** Six factors, each ranked against the peers: profitability (30%), momentum (25%), valuation (20%), capital discipline (10%), balance sheet (7.5%) and earnings quality (7.5%). A score of 95 means it ranks in the 95th percentile of its peer group.
4. **Value gap.** Code estimates what the company is worth three ways (discounted cash flow, residual income and peer multiples) and compares that with the price. The 12-month base case assumes a third of the gap closes in a year. The bear and bull cases are the 10th and 90th percentiles of a range set by the stock's volatility.
5. **Rating.** It is relative to the peers, over 12 months:
   - **Buy:** the value gap ranks near the top of the peer group, and the score is at least 60.
   - **Sell:** the value gap ranks near the bottom, and the score is 40 or less.
   - **Hold:** everything else.

   The more uncertain the stock, the bigger the lead it needs. Red flags (a restatement, a material weakness, going-concern doubt, or a big change in the risk factors) cap the rating at Hold.
6. **Text.** Your AI tool reads the filings and press releases and writes the six sections. It runs with no tools and is never asked for a number. Code, and a second AI pass, check every claim against its source before you see it.
7. **Record.** Each company's first rated report in any 30 days is an official prediction. It can't be changed afterwards, and it is graded against the peers at 3, 6 and 12 months.

"Buy" means "expected to do better than its sector peers", not "expected to go up". Every number can be traced back, and a past run can be replayed from its stored inputs to check that the numbers come out the same. The full method is in the design doc, [§7 Score, range and rating](docs/designs/tearsheet.md#7-score-range-and-rating).

## How accurate is it?

**We don't know yet, and Tearsheet says so.**

- **There is no track record yet.** The first official predictions were logged in November 2026, and their first 3-month grades come due in February 2027.
- **Expect modest results.** For large US stocks, the best published models explain under 5% of a stock's 12-month return. Tearsheet aims to be accurate, traceable and honest about uncertainty, not to out-predict anyone.
- **Graded in the open.** A Buy is a hit if it beats its peers; a Sell, if it trails them; a Hold, if it ends close to them. The log also checks how often prices end inside the bear-to-bull range (the target is 80%), and compares the ratings with random ratings and with "always Hold".
- **Labelled from the first grade.** The Log page shows its totals as soon as grades exist, with a margin of error beside every figure that has one, under one of five labels: "Too early to tell", "Cannot tell yet", "Works so far", "Works so far, after a failed batch" or "Does not work". Only 12-month results are judged. The 3- and 6-month figures are shown early and are not a verdict. What this page says about results is about the author's own log. The label in your own app describes the log on your Mac.
- **Judged by marks written first.** What will count as a pass and as a failure is in [How Tearsheet's results will be judged](docs/how-we-will-judge-it.md), written before any prediction was graded.

## FAQ

**Is this financial advice?**
No. Reports are general research about public companies, not advice for your situation. Tearsheet doesn't know your goals or your portfolio, and it doesn't trade.

**What does it cost?**
The app is free and open source. The data is free. The AI runs on your own paid Claude or ChatGPT plan, so reports use some of that plan's usage. A full report makes about 25 to 45 AI calls.

**Which companies does it cover?**
The S&P 500: large US companies. The list ships with each release.

**Where does my data go?**
It stays on your Mac, apart from the requests listed in [What leaves your Mac](#what-leaves-your-mac). Tearsheet sends nothing to its author.

**Can I check a claim?**
Yes. Every point links to its source. If one looks wrong, click **Flag** next to it.

**Why does macOS ask before opening it?**
It asks the first time you open any app from the web. Tearsheet is signed with an Apple Developer ID and notarized by Apple, so click **Open**.

**Does it work on Windows, on an Intel Mac or on an older macOS?**
No. Only on Macs with Apple silicon running macOS 15 or later.

**How do I send feedback or report a bug?**
In the app, choose **Help → Send Feedback…** (or **Settings → About and help → Send feedback**). It opens an email to [lbb.aifinance@gmail.com](mailto:lbb.aifinance@gmail.com) in your own Mail app, with the version numbers filled in. For a bug, press **Copy diagnostics** on the same page first and paste it into the email. Nothing is sent until you send it.

Harder questions, such as who wrote the code and whether a lawyer has reviewed it, are answered in [Hard questions](docs/hard-questions.md).

## What leaves your Mac

Nothing leaves your Mac except what this table lists (design, Technical Plan §12; Settings → Privacy shows the same list, from `SERVICES` in `engine/src/tearsheet/server.py`). Tearsheet sends nothing to its author: no accounts, no usage tracking, no crash reports. Reports, the prediction log, raw downloads and keys stay on your computer.

| Service | Key needed | Cost | What is sent |
| :-- | :-- | :-- | :-- |
| SEC EDGAR | None. Each request carries your contact email, which goes only to SEC | Free | Requests for the company's and its peers' filings |
| Massive | Your free key | Free plan | The tickers researched and their peers, and whole-market daily prices. If you choose Massive's analyst add-on in Settings (paid; not yet tested with a real paid plan): also requests for analyst ratings on a company when you open its Analyst ratings view. |
| FRED | Your free key | Free | Requests for five economic series |
| Claude Code (Anthropic) or Codex (OpenAI) | Your own sign-in | Your existing plan | The text of filings and press releases, the numbers sent with that text, draft sections, a web search for recent news about the company, when you ask for a Dig deeper take, that page's numbers, news and analysts' ratings, and, when you ask a question in Ask, the question, the last few in that chat with their answers, and the parts of your reports, filings, prices and watchlist that answer it. Your plan's own privacy terms apply. Codex also loads your own `~/.codex/AGENTS.md` and sends it to OpenAI with each call (Codex has no setting to stop it). Tearsheet turns each tool's session history off. |
| News sites | None | Free | Nothing unless you open a link. Tearsheet lists their articles as links and doesn't download them. |
| A helper program on your own Mac | None | Free | Nothing unless you choose it in Settings, Data keys. Then requests for analyst ratings go to `127.0.0.1:8765` on your Mac and do not leave it |
| GitHub (Tearsheet's off switch) | None | Free | One plain request at each launch, with no personal data |
| GitHub (update check) | None | Free | At most once a day, asks GitHub for the newest version number. A copy that installs its own updates also downloads the new version from GitHub and sends a random ID that it made and keeps on this Mac. Nothing about you or your reports is sent. Turn it off with **Check for updates** in Settings, About and help. |
| claude.ai and chatgpt.com install scripts | None | Free | A download of Claude Code's or Codex's install script, only when you press Install |

The same list, site by site, and what it cannot promise: [What leaves your Mac](docs/what-leaves-your-mac.md).

Most news sites' terms forbid automated reading, so by default section 7 reads only the company's own press releases from SEC and lists other coverage as links. `tearsheet-engine set-setting news_articles on` turns article reading back on for the allowlisted sites; use it only where their terms allow it. Tearsheet also no longer downloads the iShares holdings file (BlackRock's site terms forbid automated copying): the S&P 500 list ships with each release. The checks behind these choices are in [docs/launch/launch-readiness.md](docs/launch/launch-readiness.md).

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis. FRED's terms of use: <https://fred.stlouisfed.org/docs/api/terms_of_use.html>.

## Status

### Beta (0.3.1-beta)

Tearsheet is an early public beta. What to expect:

- **Rough edges.** It works on the builder's Mac; yours is the real test. Reports take a few minutes (about 20 for your first), and a step can fail and need a retry.
- **The numbers aren't settled.** The rating rules use first-draft settings, so treat ratings and ranges as a work in progress.
- **Updates install themselves.** From 0.2.0-beta, a new version downloads in the background (at most one check a day) and installs when you quit Tearsheet. Turn it off with **Check for updates** in Settings → About and help. Your reports, settings and keys stay. On 0.1.0-beta, a line under the toolbar says a new version is out: download its `.dmg` from [Releases](https://github.com/LBB2005/Tearsheet/releases) once and drag Tearsheet onto Applications again.
- **Nothing is sent to the builder.** Feedback only arrives if you send it.

**To send feedback:** choose **Help → Send Feedback…** in the app, or email [lbb.aifinance@gmail.com](mailto:lbb.aifinance@gmail.com). For a bug, say what you did and what happened, and paste in **Settings → About and help → Copy diagnostics** (versions and the end of the log, with emails, keys and your home folder taken out).

Tearsheet is young. It was built for personal use and is now an early public beta. The rating rules use first-draft settings that are still being checked, and the Goal 1 test (10 real reports, checked by hand) is under way. Progress and open questions: [docs/phase1-progress.md](docs/phase1-progress.md). The design: [docs/designs/tearsheet.md](docs/designs/tearsheet.md).

## For developers

<details>
<summary><b>Terminal mode</b></summary>

<br>

The engine also runs from the terminal. From the repository root:

```bash
cd engine && uv sync && cd ..
uv run --project engine tearsheet-engine set-key massive
uv run --project engine tearsheet-engine set-setting sec_contact_email you@example.com
uv run --project engine tearsheet-engine lockdown-check
```

Then:

```bash
uv run --project engine tearsheet-engine run AAPL --full
uv run --project engine tearsheet-engine replay <run ID>
uv run --project engine tearsheet-engine spot-check
uv run --project engine tearsheet-engine goal1
uv run --project engine tearsheet-engine grade
```

`run` prints the path of the HTML report. `replay` re-runs a run's code steps from its stored inputs and checks that the numbers are identical. `spot-check` walks you through the citations to check and asks the Goal 1 question, and `goal1` prints the tally. `set-key` reads the key from a hidden prompt. `lockdown-check` checks that Claude Code runs with no tools, no user settings and your subscription sign-in (`--tool codex` checks Codex). Every command takes `--data-dir`. The default data folder is `~/Library/Application Support/Tearsheet/`.

The Phase 0 test scripts and their commands are listed in [docs/phase0-results.md](docs/phase0-results.md).

</details>

<details>
<summary><b>The Mac app in development</b></summary>

<br>

```bash
cd app && npm install && npm run build && npm start
```

It starts the engine with `uv run tearsheet-engine serve` from this repository, and uses the same data folder as terminal mode. `npm run dev` runs it with hot reload.

`npm run package` makes `app/dist/mac-arm64/Tearsheet.app` with the engine and its own Python 3.12 inside (`scripts/build-engine.sh`), so it needs no `uv` or Python to run. It uses the same data folder and Keychain entries as `npm run dev`; run one or the other, not both. Signing with an Apple Developer ID, notarization and auto-update are wired in but switched off until the signing variables are set; [docs/launch/signing.md](docs/launch/signing.md) has the steps.

A packaged build ignores the development and test switches (`TEARSHEET_DATA_DIR`, stand-in AI tools, hidden windows and the rest). For hidden checks on a copy of the data, make a test build instead with `npm run package:test`; [docs/test-builds.md](docs/test-builds.md) says how the two differ.

</details>

<details>
<summary><b>Tests</b></summary>

<br>

```bash
cd engine
uv run pytest
uv run ruff check . ../scripts
```

The tests run offline. Tests marked `live` are skipped unless you run `uv run pytest -m live`. The app's tests run with `cd app && npm test`.

</details>

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the checks; the one rule is that tests never run a live report on a real company. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md), and report security problems privately ([SECURITY.md](SECURITY.md)). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Licence

MIT. See [LICENSE](LICENSE). The software Tearsheet includes or adapts is listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

The screenshots show real reports made with free public data, for illustration only. They aren't recommendations.
