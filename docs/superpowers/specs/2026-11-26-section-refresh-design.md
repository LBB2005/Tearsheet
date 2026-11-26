# Section refresh, a queue that always has something to do, and "update what's out of date"

Design, 26 Nov 2026. Brainstormed with Liam in the coordinator session.

## Why

Liam asked for three things:

1. "The queue up feature does not work well." He wants it to queue properly.
2. Queueing all the stocks should work better.
3. Refresh should work "section by section": when he opens a report, he can refresh the oldest parts of it.

Today every Refresh writes a whole new report. That costs about 30 AI calls and 2 minutes, and it rewrites sections that haven't changed. Most of a report's text comes from filings that only change once a quarter or once a year. The news is the part that goes stale fastest.

### What is going wrong with the queue today (my read; Liam hasn't confirmed it)

Every company has a report from the last 30 days, so the 30-day rule leaves the queue with nothing to do:

- **Watchlist.** "Queue N reports" (`watch/watch.ts toQueue`) only counts companies with no report, or whose official slot is open. All 11 Watchlist companies have a recent report, so the button is greyed out and says "Nothing to queue", with no reason given.
- **Home, "All S&P 500".** With "Skip companies with a recent report" ticked (the default, `home/LineParts.tsx useLinePlan`), the plan comes back empty. Unticking it queues 500 full reports that aren't official predictions, about 15,000 AI calls.
- **Wrong estimates.** `shell/refresh.ts` says about 40 AI calls per report (`CALLS_PER_REPORT`). Liam's 491 first reports averaged 29.9 calls (between 19 and 44).
- **When slots reopen.** The first official slots reopen on 7 Dec (3 companies), then 8 Dec (20), 9 Dec (94), 10 Dec (134), 11 Dec (19), 12 Dec (225) and 16 Dec (3). Nothing in the app says so.

If Liam meant that reports stalled or stopped part way, that is a different bug and this design doesn't cover it.

## What Liam decided

- **Approach A: an updated version.** A refresh makes a new, dated version of the report. Sections that are still current are carried over, and only the out-of-date ones are rewritten. Valuation, score, rating and range are always worked out again from today's data. The old version stays in the report's date menu.
- **Same 30-day rule (26 Nov 2026).** An updated version is logged as the official prediction exactly when a full report would be: it is the company's first rated version in 30 days. The prediction is built by code from freshly downloaded data before any AI step (`pipeline.STEPS`: every AI step comes after `rate`), so an update's prediction is as sound as a full report's.
- **All three pieces get built:** queue fixes, section refresh for one stock, and "update what's out of date" for every stock.

## Goals

- Refreshing one stock costs only what changed: about 3–5 AI calls for one section, against about 30 for a full report.
- Liam sees, section by section, how old each part is and why it would be rewritten, and he can tick sections on or off before anything starts.
- The queue always has something useful to offer, and when it can't make an official prediction it says when it can.
- One click queues "everything that's out of date" across all companies, oldest first, inside the usage limits the line already keeps.

## Non-goals

- No change to how a full report, the score, the rating or the range are worked out. `METHOD_CODE_VERSION` stays 4.
- No editing of an existing report. Reports, sections, claims and predictions stay write-once.
- No automatic refreshing in the background. AI calls only start after Liam clicks and confirms.
- No fix for reports that stall mid-run. That would be a separate bug, if it exists.

## Anti-goals (it fails even if it "works")

- **A section shows a date that isn't true.** A carried section must never look newly written.
- **A carried section quotes numbers that have moved a lot,** with nothing saying so.
- **An update's prediction differs from a full report's** on the same data. The rating, range, score and chance of beating peers must be identical.
- **The app spends AI calls Liam didn't confirm,** or goes past the line's usage limits.
- **A company with nothing out of date gets rewritten anyway,** wasting calls, unless Liam ticked it on.

## Approaches considered

| | How it works | Upside | Downside |
|---|---|---|---|
| **A. Updated version** (picked) | Refresh makes a new dated version. Current sections are carried over; out-of-date ones are rewritten. Valuation, score and rating are redone with today's data. The old version stays in the date menu. | About 3–5 AI calls per section, against about 30 for a full report. The rating keeps up with new results. | The biggest engine change. A report mixes dates, so each section shows its own date. |
| B. Update notes | The report never changes. A refreshed section is added as a dated note under the old one ("News update, 24 Nov"). | Cheapest and simplest. | A new quarter's results can't change the rating, and that's what Liam would most want to know. |
| C. Cheaper full refresh | No section choice. Refresh still writes a whole report but reuses what hasn't changed, and the app shows which reports are most out of date. | Least new code. | It isn't section by section. |

Liam picked A because it's what he asked for, and the rating keeps up with new results.

## How it works today (what this builds on)

- **A report** is one run through `pipeline.STEPS`: resolve, fetch, normalize, text, metrics, score, value, rate, news, extract, narrate, render, verify, save.
- **Only code before `rate`.** The AI only runs in news (the link search), extract (filing reads), narrate (one call per section) and verify (skeptic, plus at most one rewrite). All of them come after `rate`.
- **Six sections are AI-written** (`ai/schemas.py AI_WRITTEN_SECTIONS`): business, risks, results, news, trends and the risks part of watch. Each is written from its own sources (`pipeline.FULL_SOURCES`, `trend_sources`, `press_sources`), and the sections don't read each other.

  | Section | Its sources |
  |---|---|
  | The business | 10-K Item 1, 10-K Item 7 |
  | Risks | 10-K Item 1A, 10-Q Part II Item 1A |
  | Recent results | 10-K Item 7, 10-Q Part I Item 2, the latest earnings 8-K (Exhibit 99.1) |
  | News and views | the AI's allowlisted link search, plus company press releases (8-K Exhibit 99.1) |
  | Industry trends | 10-K Item 7 and peers' 10-K Item 7; FRED figures as numbers |
  | What to watch (AI part) | 10-K Item 1A, 10-Q Part II Item 1A |

- **Filing reads are already cached** by filing and section (`extract.py`, the `evidence_cache` table). So a filing that hasn't changed costs no read. What a refresh pays for today is the link search, six section writes, six skeptic checks and any rewrites.
- **A stored section** (`sections.json`) is finished text: each sentence with its citations, quoted source text and links. It can be copied into a new report as it is.
- **The line** (`batch.py ReportLine`) runs companies one at a time. It pauses on usage limits, keeps the last 20% of the 5-hour window, and asks before going past 80% of the weekly window. `plan()` says which entries will be official (`predictions.slot_open`).
- **Refresh** (`shell/refresh.ts`, `overlays/RefreshSheet.tsx`) shows a confirm, then puts a full report in the line. The report page's date menu switches between a company's reports.

## The design

### 1. When a section is out of date

A section is checked against what the new version's fetch finds. It is **out of date** when any of these is true:

| Section | Out of date when |
|---|---|
| The business | A newer 10-K than the one it was written from |
| Risks | A newer 10-K or 10-Q |
| Recent results | A newer 10-K, 10-Q or earnings 8-K |
| News and views | It is more than 7 days old |
| Industry trends | A newer 10-K from the company or any trend peer, or it is more than 90 days old |
| What to watch | Same as Risks (same sources) |

These apply to every section:

- **Rewritten when its prompt changed.** A section is out of date if the prompt it was written with (narrate, or the filing read behind it) has a newer version.
  - Runs don't record prompt versions today: `runs.prompt_versions_json` is never written. Every prompt has been at version 1 since 5 Nov, so existing runs count as version 1, and new runs start recording their versions.
  - A change to `METHOD_CODE_VERSION` alone doesn't make text out of date. That code makes the numbers, which every version works out again. The one change so far, the REIT revenue fix of 15 Nov (version 3 to 4), changed the numbers of two companies only (CPT and VMRK). Rewriting every report written before it would cost about 15,000 AI calls for nothing.
- **Where each section is carried from.** Each section comes from the newest version that is not hidden, in which that section was written and complete. A section cut by the call budget, or left empty, isn't a source. So if the latest version stopped part way, the fine sections of an earlier version can still be carried. A carried section keeps the date it was first written.
- **Reader flags.** A sentence flagged as a confirmed error stops its section being carried: the section is rewritten. An open flag follows its sentence into the new version, so it isn't lost.
- **Rating changes.** If the new rating differs from the one a carried section was checked against, the skeptic checks that section again against the new rating, at 1 AI call per section. The skeptic marks "tone", so prose that reads Buy under a Sell is caught. If it flags any sentence, the section is rewritten. This is the promise from approach A that sections get checked again when the rating moves.
- **Numbers check.** A carried section keeps its text exactly as written, numbers included.
  - From this build on, each version stores its sections' sentence templates and the values put into them. When a section is carried from such a version, any number that would now read more than 10% different, or would change sign, makes the section out of date.
  - Older reports stored only the filled-in text, so their sections can't be traced number by number. They are carried with the "figures as of" note and no numbers check. Their filing-based figures only change with a new filing, which the table above already catches.

The rules are general on purpose: "a newer filing for any of the section's sources", plus an age limit for the two sections that age by time. The table above is that rule written out.

### 2. Refreshing one stock

On the report page, Refresh (and "Refresh report…" in the stock menu) opens the confirm with one row per section:

```
Refresh AAPL
Latest version: 5 Nov, 21 days ago. This will be a new official prediction.

Section            Written   Why                          Rewrite
The business       5 Nov     No new 10-K                  [ ]
Risks              5 Nov     New 10-Q on 30 Oct           [x]
Recent results     5 Nov     New 10-Q on 30 Oct           [x]
News and views     5 Nov     21 days old                  [x]
Industry trends    5 Nov     No new peer 10-K             [ ]
What to watch      5 Nov     New 10-Q on 30 Oct           [x]
Rating, range, score and valuation are always worked out again from today's data.

About 14 AI calls, about 1 minute.         [Cancel]  [Rewrite 4 sections]
                                           Write a full report instead
```

- **Ticks start on the out-of-date sections.** Liam can tick any section on or off. "Write a full report instead" rewrites everything, which is today's Refresh.
- **The out-of-date check runs before the confirm opens.** It does one check of SEC's filing list for the company and compares it with the latest version's sources. The numbers check's price-based figures use the stored closes, which the price job keeps current.
- **A confirmed refresh rewrites exactly the ticked sections.** The run checks SEC again when it starts. If it finds a section out of date that Liam didn't tick, for example a 10-Q filed in between, it carries that section with a label saying so ("A new 10-Q came out on 27 Nov, after this refresh was confirmed"). It never spends calls that weren't confirmed.
- **Nothing out of date.** The button reads "Update the numbers only", at 0 AI calls. It still makes a new version with today's rating and range, and that version is official if the slot is open.
- **Sidebar.** Refresh on several selected companies uses the same confirm with one row per company, giving each company's count of sections and the total cost. Ticking per section is only offered for one company.

### 3. The updated version

- **A new run and a new report, like any refresh.**
  - All the code steps run on freshly downloaded data: resolve, fetch, normalize, text, metrics, score, value and rate.
  - The AI steps run only for the sections being rewritten. The link search runs only if News is rewritten, and filing reads only for the rewritten sections' sources. Most of those reads are cached anyway.
  - Verify (skeptic and rewrite) runs only on rewritten sections.
- **Carried sections are copied exactly:** their text, citations, claims and check results. The new version records, for each carried section, which report it came from and the date it was written.
- **The prediction follows the same 30-day rule.** It is logged through the same `log_if_official` path. It must be identical to the prediction a full report would make on the same data.
- **A rewrite that comes out empty.** If a rewritten section loses every sentence to the checks, the new version carries the old text instead. It is labelled: "Couldn't be updated on 26 Nov; this is the 5 Nov text."
- **A version that stops part way** (a usage limit, a quit) is saved and resumed like any stopped report. A section it hadn't rewritten yet is never shown as updated.
- **Goal 1 doesn't count updated versions.** `goal1.py` counts full reports in the current round, and updated versions stay out of that count. The Goal 1 test measures whole reports written from scratch.

### 4. How the report shows dates

Each section heading shows its date:

```
4  The business              Written 5 Nov · no new 10-K since
6  Recent results            Updated 26 Nov · new 10-Q
7  News and views            Updated 26 Nov
8  Industry trends           Written 5 Nov · figures as of 5 Nov
```

- **The date menu labels each version** "Full" or "Updated": "26 Nov · updated (4 of 6 sections)".
- **Exports show the same dates.** That covers PDF, HTML, Markdown and copy.
- **Code-written parts carry no per-section date,** because they're always current with the version's date. Those are the rating, score, valuation, key numbers and range.

### 5. The queue

Each line entry now has a kind: **full** (no report yet, or Liam chose a full report) or **update** (a company that has a report).

- **Watchlist "Queue N".**
  - Companies with no report get a full report. Companies with an out-of-date section get an update.
  - The button is greyed only when there's truly nothing to do, and then it says why. For example: "All 11 are up to date. The next official slot opens 9 Dec."
- **Home "All S&P 500", sectors and "The rest".**
  - The "Skip companies with a recent report" tick box is replaced by one choice for companies that already have a report: **Update what's out of date** (the default), **Write full reports** or **Leave out**.
  - The plan card counts each kind, for example: "312 updates, 12 full reports, 176 up to date. About 1,600 AI calls, about 9 hours. 3 will be official predictions; the next 20 open 8 Dec."
- **When nothing can be official,** the plan says when the first slots open again.
- **Estimates use measured numbers.**
  - Full reports use the line's typical calls and time from recent finished runs, which is already in `batch.py` and `home/line.ts`. `CALLS_PER_REPORT = 40` goes.
  - Updates use a per-section estimate, taken from those same runs' calls for each section's reads, write and check, until enough updates have run to measure them directly.

### 6. "Update what's out of date" for every stock

- **A new QuickAdd chip on Home:** "Out of date (N)". It queues updates for every company that has a report and at least one out-of-date section.
- **Order: oldest first,** by the date of each company's oldest out-of-date section. A company whose official slot is open, but has nothing else out of date, is queued as a numbers-only update (0 AI calls).
- **The plan checks SEC's filing list** once per company before the confirm. That is about 500 requests, about a minute at SEC's rate limit, shown as progress.
- **What Liam confirms here is "whatever is out of date when its turn comes".** This applies to every update the queue adds, the Watchlist included. Each run checks again when it starts, so a filing that arrives during a long line is picked up. The plan card's cost is an estimate, and the line's usage guards still apply. A numbers-only entry that finds a new filing when its turn comes rewrites that section.
- **It runs on a click, never by itself.** The line's usage rules apply as they are: the 5-hour 80% wait, the weekly 80% ask, and pauses on limits.

## Constraints

- **Write-once tables.** Reports, sections, claims and predictions get new rows only. Database changes only add tables or columns.
- **The protocol version goes up** (12 → 13) for any new calls, fields or line entry kinds.
- **Replay must stay exact.** `replay --all` must not change for existing runs. An update's carried sections must be stored with its own run, so a replay doesn't depend on another report still existing.
- **Never run a live full report or update on a real company while building.** It becomes an official prediction. Tests use fixtures; by-eye checks use a hidden test build on a copy of the data.
- **The repo is public.** No keys, personal email addresses or home paths in code, tests or docs.

## My calls (Liam can overrule)

- News goes out of date after **7 days**; Industry trends after **90 days** or a new 10-K from any trend peer.
  - Cost: with article reading off (the default), a News rewrite mostly refreshes the list of links and press releases, at about 3–4 AI calls. A weekly "Out of date" run over 500 companies would spend about 1,500–2,000 calls on News alone.
- **A method code change alone doesn't rewrite text**, because the numbers are always worked out again. Only a newer prompt version does.
- **When the rating changes**, carried sections get one skeptic check each against the new rating, and are rewritten if it flags anything.
- **A confirmed-error flag** stops a section being carried. Open flags follow their sentence.
- **Updated versions don't count toward Goal 1.**
- **Each section is carried from the newest visible version** in which it was written and complete.
- **A one-stock refresh rewrites exactly the ticked sections.** Queue entries rewrite whatever is out of date when their turn comes.
- The numbers check rewrites a carried section when a quoted number moves **more than 10%** or changes sign. It runs only on versions written after this build; older reports are carried with the "figures as of" note.
- A rewrite that comes out empty **carries the old text, labelled**, instead of leaving a gap.
- "Update the numbers only" (0 AI calls) is offered when nothing is out of date, and it **can be official**, by the same 30-day rule.
- The queue's default for companies with a report is **update**, not a full report.
- "Out of date (N)" runs **on a click** and goes **oldest first**.
- Ticking single sections is offered for **one company at a time**. For several companies, it's their out-of-date sections or a full report.
- Out-of-date checks ask **SEC's filing list fresh** at the confirm, and again when each run starts.

## Left to the builder

- **How carried sections are stored:** a new step output, a column, or a table. Any of these works if replay stays exact and the new version lists each carried section's source report and date.
- **The run's mode.** Either a new `mode` value or a flag on a full run. These filter on `mode = 'full'` today:
  - `typical_seconds` and the line's typical figures, which must keep measuring full reports only;
  - Goal 1's `counted_reports`, which must not count updates.
- **What gets recorded on a numbers-only version.** The `predictions` table needs `ai_tool` and `model_ids_json`, but a numbers-only version makes no AI calls. The builder picks honest values and documents them.
- **How sentence templates and their values are stored** for the numbers check, from this build on.
- **How an open reader flag is moved** to its sentence's new claim ID: copy the `claim_reviews` row, or link the old and new claims.
- **The exact wording**, kept in `wording.py` and `wording.ts` like the rest.
- **Whether the CLI gets an `update` command** for fixture testing.

## Risks

- **Mixed dates confuse.** A rating from today beside a business section from August. The dated headings and the "figures as of" notes are the guard. They need checking by eye.
- **The numbers check could rewrite too often.** If price-based numbers appear in many sections, a 10% move could send most sections to a rewrite after a volatile month. Measure it on fixtures and on a copy of Liam's data, and tune it.
- **Filing-list checks for 500 companies** share SEC's rate limit with any running report. They must go through the shared SEC limiter.
- **Estimates for updates start as guesses** until real updates run.

## Checks

- **App:** `npm run typecheck`, `npx vitest run --coverage`, `npm run build`, and `npm run gen-types` with nothing changed after it.
- **Engine:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -q`, and `replay --all` unchanged.
- **Engine tests:**
  - On fixture data, an update and a full report make the **same prediction**: rating, range, score and probability.
  - Carried sections are **byte-identical** to their source, and their claims are copied.
  - Each out-of-date rule fires and doesn't fire, on fixtures with and without a newer filing.
  - The numbers check fires at just over 10% and on a sign change, and is skipped for older reports.
  - A rating change sends carried sections to the skeptic, and a flagged sentence rewrites its section.
  - A confirmed-error flag stops a section being carried; an open flag follows its sentence.
  - A section is carried from an earlier version when the latest one stopped, and never from a hidden version.
  - A section found out of date at run time, but not ticked, is carried with its label and costs no calls.
  - Updated versions don't change Goal 1's count.
  - An empty rewrite carries the old text with its label.
  - A stopped update resumes, and never shows an unwritten section as updated.
  - The 30-day rule logs exactly one official prediction.
  - The line plans full, update and numbers-only entries, with correct counts and slot dates.
- **App tests:** the refresh confirm's rows and ticks, the Watchlist's queue with its reasons, the QuickAdd choice and the "Out of date" chip, and the section date headings and date-menu labels.
- **By eye:** a hidden test-build window on a copy of the data. Refresh 2–3 companies, check the confirm, the dated headings and the date menu, then send Liam screenshots.
