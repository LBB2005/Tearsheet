# The Floating design

Built Dec 15–16, 2026, from the design kit "Tearsheet Floating" (look 9). Liam asked for the new look on every page with all of the app's features and data kept.

## What it is

- **Frame:** a flush sidebar on a soft coloured ground, and one contained sheet for the page, with a 52 px toolbar. Light and dark follow Settings → Appearance.
- **Looks:** Floating is the first and default look. The 26 earlier looks stay as colour choices on the same layout (Liam, Dec 15). A look kept from before moves to Floating once; one changed by hand is first saved as "My earlier look".
- **Fonts:** Geist and Geist Mono, shipped with the app (`app/src/renderer/fonts`, OFL).
- **New report:** the "Unfold" design. Companies are added to one box, the plan unfolds under it, and a button starts the line, now, tonight or when usage resets.
- **Watchlist and Prediction log:** the "Signal, open" design: flat lists with bars from each report's price.
- **Report page:** flat: a numbers column and the reading text, with the chart opening beside the text.
- **Dig deeper and Settings:** cards.
- **Pop-ups:** the look-up box, the sheets and menus cover the whole window, the sidebar too.

## Where things are

| Part | Files |
| --- | --- |
| Colours and looks | `app/src/renderer/appearance/` (`looks.ts`, `tokens.ts`) |
| Frame, sidebar, menus, pop-ups | `app/src/renderer/styles.css`, `shell/`, `overlays/` |
| Report page | `engine/src/tearsheet/templates/report*`, styled in the frame by `appearance/report.ts` |
| Starting the line later | `engine/src/tearsheet/batch.py` (`SCHEDULED`), `home/when.ts` |

## Rules kept

- The shared scale (`shared.test.ts`): text sizes, corners and motion times come from the names in `styles.css`.
- `shell/clicks.test.tsx` and `test/dragMap.ts` check that every control in the top strips can be clicked.
- The report frame runs one script, allowed by its hash. When `FRAME_SCRIPT` in `render.py` changes, update the hash in `app/src/renderer/index.html`.

## Starting the line later

- The wait is a pause with the code `SCHEDULED`. It survives closing the app.
- If its time passes while Tearsheet is closed, the line waits for a click, so reports meant for the night never start in the morning by themselves.
- A pause for a problem (a usage limit, no internet) is never replaced by a set time.
- "When usage resets" can be picked only once an AI tool has said when that is.

## Left out on purpose

Settings the kit drew with nothing behind them, such as one at a time, crash reports, a reports folder, peer group size and the prediction window; the chart's candles (only closing prices are stored); and the chart's Ask box.
