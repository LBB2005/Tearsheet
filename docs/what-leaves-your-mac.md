# What leaves your Mac

Tearsheet runs on your Mac. This page lists every site the app or its engine contacts, and every
site it opens in your browser when you click a link. The same list is kept as one file,
[addresses.json](addresses.json), and a test fails when the app's code names a site that is not in
it.

## Sites Tearsheet contacts

| Site | Who contacts it | When | Why | Depends on |
| :-- | :-- | :-- | :-- | :-- |
| `api.massive.com` | The engine | When a report, Dig deeper, your watchlist, a price chart or grading needs prices, when you check your key, in the background to fill in past prices, and, only with Massive's analyst add-on chosen, when you open a report's Analyst ratings view | Daily prices, stock splits, dividends, and the news on the Dig deeper page. With the paid analyst add-on chosen, also analyst ratings, from its paths `/benzinga/v1/consensus-ratings` and `/benzinga/v1/ratings`. Not yet tested with a real paid plan. Each request carries your Massive key | Your Massive key. For analyst ratings, also Analyst ratings in Settings, Data keys |
| `www.sec.gov` | The engine | When a report is made or updated, when Dig deeper is refreshed, and when a question in Ask is answered In depth | The list of company tickers, and the filings themselves. Each request carries your contact email, which SEC asks for | Your contact email |
| `data.sec.gov` | The engine | When a report is made or updated, when an update is planned, when Dig deeper is refreshed, and when a question in Ask is answered In depth | Each company's list of filings and the figures from them. Each request carries your contact email, which SEC asks for | Your contact email |
| `api.stlouisfed.org` | The engine | When a report is made or updated, when Dig deeper is refreshed, and when you check your key | Five economic series from FRED. Each request carries your FRED key | Your FRED key |
| `127.0.0.1` | The engine | When you open a report or its analyst ratings, make its PDF, or refresh Dig deeper | Analyst ratings from a helper program of your own, on port 8765 of this same Mac. Nothing sent to it leaves your Mac | Analyst ratings in Settings, Data keys. Off unless you choose the helper |
| `api.github.com` | The app | At launch and at most once a day | At most once a day, asks GitHub for the newest version number. A copy that installs its own updates also downloads the new version from GitHub and sends a random ID that it made and keeps on this Mac. Nothing about you or your reports is sent. Turn it off with Check for updates in Settings, About and help. | Check for updates in Settings, on unless you turn it off |
| `github.com` | The app | In a copy that installs its own updates: at launch and at most once a day, and when a newer version is out | The same update check, and the download of the new version | Check for updates in Settings, on unless you turn it off |
| `raw.githubusercontent.com` | The app | At each launch | One small file that can switch the Install button off in copies already handed out. The request holds nothing about you | Nothing |
| `claude.ai` | The app | Only when you press Install for Claude Code | Claude Code's own install script | Nothing |
| `chatgpt.com` | The app | Only when you press Install for Codex | Codex's own install script | Nothing |
| News sites | The engine | When a report is made, only while article reading is on | The article pages a report reads, from the sites on the [shipped news list](../engine/src/tearsheet/methodology/allowlist.yaml) | The news_articles setting, off unless you turn it on |

Massive's analyst add-on carries Benzinga's ratings. For analyst ratings Tearsheet asks Massive only.

## Sites opened in your browser

| Site | Opened when |
| :-- | :-- |
| `www.sec.gov` | You open a company's filings from its right-click menu |
| `github.com` | You press Download or What's new in the line that says a new version is out |
| `claude.ai` | You sign in to Claude Code from Tearsheet |
| News sites | You click a news link to a site on the [shipped news list](../engine/src/tearsheet/methodology/allowlist.yaml) |
| `massive.com` | You follow the link to get a Massive key |
| `www.massive.com` | Allowed for the same link in its www form. No link uses it today |
| `fred.stlouisfed.org` | You open FRED's terms of use from the About page or the home page |
| `fredaccount.stlouisfed.org` | You follow the link to get a FRED key |
| `claude.com` | You sign in to Claude Code from Tearsheet |
| `auth.openai.com` | You sign in to Codex from Tearsheet |

## What this list cannot promise

- Pages you open by clicking a link inside a report. For a site that isn't in the table above,
  Tearsheet asks first and shows the address. They open in your browser, and each site sees
  what any site you visit sees.
- News sites you add to your own list, the file `allowlist.local.yaml` in Tearsheet's data folder.
- Whatever the Claude Code or Codex install script downloads when you press Install.
- Whatever your own AI tool contacts while it works. Tearsheet starts the tool, and the tool makes
  its own requests.
- This list is checked when the app is built, not while it runs. An address the app puts together
  while it runs, or one that a listed service passes a request on to, is not caught.
