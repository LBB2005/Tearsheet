# Hard questions

Short answers to the questions a careful stranger should ask, each with the file that backs it.

## Who wrote the code?

An AI coding tool, Claude Code, wrote most of it, directed by one person.
The author decided what to build and approved what went in, and did not
write or read most of the code line by line. What checks the code is over a
thousand automated tests and a replay of stored test reports, which run on
every change. You can see this in the public history, where nearly every
commit names the AI as co-author.

Backed by: [the commit history](https://github.com/LBB2005/Tearsheet/commits/main) and [the test workflow file](../.github/workflows/ci.yml)

## Is this financial advice?

No. Tearsheet writes general research about public companies. It doesn't know your goals or your
portfolio, and it doesn't trade. Check the sources and make your own decisions.

Backed by: [the README's warning](../README.md) and the terms of use the app shows
([`About.tsx`](../app/src/renderer/settings/About.tsx)).

## Does it work?

Nobody knows yet. The first predictions were logged in November 2026, and their 12-month results
come due from November 2027. What will count as a pass and as a failure was written down before
any prediction was graded.

Backed by: [How Tearsheet's results will be judged](how-we-will-judge-it.md).

## What leaves my Mac?

The requests on one list, and nothing else that Tearsheet makes: data requests to SEC, Massive and
FRED, the text your own AI tool reads and writes, and a few requests to GitHub. Tearsheet sends
nothing to its author. Tests check the list against the code, not against the app while it runs,
and the page says what it cannot promise.

Backed by: [What leaves your Mac](what-leaves-your-mac.md) and [the list file](addresses.json).

## May I use my Claude or ChatGPT plan like this?

For Claude: the author asked Anthropic's support in November 2026, and
support answered that a free app is allowed to work this way if it meets the
conditions on Anthropic's legal and compliance page. Tearsheet runs your own
unchanged Claude Code, you sign in through Claude Code's own sign-in, and
Tearsheet never reads or stores your password or sign-in token. That is an answer from
support, not a formal approval. Still open: whether a long queue of reports
left running counts as ordinary use of a plan, and anything about ChatGPT
plans, because OpenAI has not been asked.

Backed by: [Anthropic's legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance)

## Has a lawyer reviewed it?

No. A check by a securities lawyer is on the project's launch list as a step still to take.
Tearsheet is general research, published as is, with no warranty, under the MIT licence.

Backed by: [the launch notes](launch/launch-readiness.md) and [the licence file](../LICENSE).

## Does it need a paid plan, and what does it cost?

The app is free and open source, and the data is free. The AI runs on your own paid Claude or
ChatGPT plan, so reports use some of that plan's usage. A full report makes about 25 to 45 AI
calls.

Backed by: [the README, "What you need"](../README.md#what-you-need) and [its
FAQ](../README.md#faq).

## How is this different from asking a chatbot?

Code makes the rating, and the AI only writes the text around it. The AI has no tools, except a web
search used only to find news links, and is never asked for a number. Code and a second AI pass
check every claim against its source before you see it, and every point links to that source.

Backed by: [the README, "How the rating works"](../README.md#how-the-rating-works).

## Why should I trust the numbers?

Check them rather than trust them. Every number can be traced back, and every point in the text
links to its source. A past report's numbers can be worked out again from its saved inputs, to
check that they come out the same, and the project's automatic checks do this for stored test
reports on every change. That shows the arithmetic repeats, not that the ratings are right.

Backed by: [the README, "How the rating works"](../README.md#how-the-rating-works), [the test
workflow file](../.github/workflows/ci.yml) and [How Tearsheet's results will be
judged](how-we-will-judge-it.md).

## Is it safe to install?

Releases from 0.2.0-beta are signed with an Apple Developer ID and checked by Apple (notarized),
so macOS opens them like any other app from the web. Your keys are kept in your Mac's Keychain,
never in a file. The code is public, so you can build the app yourself instead of downloading it.
A security problem can be reported privately.

Backed by: [the signing notes](launch/signing.md), [the README, "Build from
source"](../README.md#build-from-source) and [the security policy](../SECURITY.md).

## What happens if the author stops?

The copy on your Mac keeps working, because nothing in it depends on a
server of the author's. Your reports and prediction log stay on your Mac,
and the data and the AI come straight from the services you signed up for.
Updates would stop, so the company list would go out of date and nothing
would be fixed when one of those services changes. The code is under the
MIT licence, so anyone may copy it, change it and carry it on.

Backed by: [the licence file](../LICENSE)
