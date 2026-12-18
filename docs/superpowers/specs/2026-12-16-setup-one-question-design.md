# Setup, one question at a time

Liam picked this from three sketches on Dec 16, 2026 (B, "One question at a time"). It changes how the first-time setup looks. What setup does, and the rules in [first-run-setup.md](../../designs/first-run/first-run-setup.md), stay, except where "What changes in the rules" says so.

## Why

The setup card showed all three steps, the install commands and a greyed-out Start at once, in small type. It read as a form. One big question at a time is calmer and quicker to take in.

## The three designs

| Design | For | Against |
| --- | --- | --- |
| A, the steps beside an example report | Shows why each step matters | The most to build, and needs a second layout for small windows |
| **B, one question at a time (picked)** | The calmest | Doesn't show the product |
| C, the same card, polished | The least to build | Still a form |

## The screen

- **Top:** three bars show how far along the person is. The safety check's chip stays at the right.
- **Middle:** the mark, a small line ("Welcome to Tearsheet" on the first question, then the step), the question in large type, one line under it, and what to press.
  - The block hangs from a fixed height. A longer message grows downward, so the question never jumps.
- **Foot:** what is already done, as small ticked labels: the tool and plan, the price key, the SEC email. Change and Use another key are there on the last screen.
  - **A sign-in waiting in the browser** has a bar of its own at the very bottom, while the question moves on to the price key. Its Stop button is pinned to the bar's bottom right, and anything new opens above it, so it never moves under the pointer.

| Question | When |
| --- | --- |
| Which AI do you pay for? | Neither tool is on the Mac |
| Installing…, Sign in…, Update…, That didn't work | The same step, by the tool's state |
| Get a free price key | The AI is connected, or signing in |
| Last thing: your email | Only when the email can't be filled in |
| You're ready, or Almost there while a sign-in is still open | Start, and where data goes |

## What changes in the rules

- **The commands are one click away.** They were always on screen under the Install buttons. Now "Show the commands" opens them, in full rather than cut short. The line naming the official installers and their sites is always on screen.
- **Start shows only on the last screen,** not greyed out from the first.
- **No "ready" while a sign-in is open.** With the price key in and the Claude sign-in still waiting, setup says "Almost there" and doesn't ask for the email, because the sign-in fills it in.

Everything else holds: at most 3 clicks with a tool set up and 4 on a new Mac, no Terminal unless a step fails, nothing spent before the first click, and the tool, plan, email and where data goes all on screen before Start.

## Where things are

| Part | File |
| --- | --- |
| What shows | `app/src/renderer/setup/view.ts` |
| The question | `app/src/renderer/setup/Question.tsx` |
| The foot | `app/src/renderer/setup/Foot.tsx` (was `List.tsx`) |
| Words | `app/src/renderer/setup/words.ts` |
