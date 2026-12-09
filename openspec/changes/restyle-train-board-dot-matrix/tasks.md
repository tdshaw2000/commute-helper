# Tasks

## 1. Font

- [ ] 1.1 Download `Dot Matrix Regular.ttf` and `Dot Matrix Bold.ttf` from `DanielHartUK/Dot-Matrix-Typeface` (master), convert to woff2 with fontTools, and commit them with `OFL.txt` and a `README.md` (source repo, commit, conversion command) under `commute_helper/static/fonts/`; verify a test checks the three files exist and each woff2 names the SIL Open Font License in its name table
- [ ] 1.2 Add `@font-face` rules for Regular and Bold with `font-display: block`; verify a Playwright check that `document.fonts.check('19px "Dot Matrix"')` is true after load and that the page made no request outside its own origin

## 2. Server: short names and wording (train-departures, dashboard-page)

- [ ] 2.1 Red then green: `short_name()` with the spec's table, full name for anything else, each part shortened for a joined "A & B" destination; verify unit tests for every row of the table, "High Wycombe" unchanged and a joined name
- [ ] 2.2 Red then green: add `destinationShort` to the trains JSON; verify `tests/test_web.py` asserts it for the recorded AYS and MYB fixtures
- [ ] 2.3 Red then green: `directionLabel` reads "Aylesbury to Marylebone" / "Marylebone to Aylesbury"; verify the updated assertions in `tests/test_web.py`

## 3. Board markup and style (train-departures, dashboard-page)

- [ ] 3.1 Move `#dir-label` into a board top line with the clock; keep the toggle, direction note and Updated/Stale marker above the board; verify existing toggle and freshness page checks pass with the new heading text
- [ ] 3.2 Render each train as the four-column grid from design §2 with the line beneath (wording from design §5), the short name visible and the full name visually hidden; verify a Playwright check that a screen-reader name for an Aylesbury Vale Parkway train contains the full name and the visible text is "Aylesbury VP"
- [ ] 3.3 Board colours fixed at `#FFA500` on `#000`, confirmed platform inverted, plain number when not confirmed, "-" when unknown, no red/green/fade/line-through on the train panel; verify Playwright checks of computed colours for each platform state and for a cancelled train in both light and dark colour schemes
- [ ] 3.4 Expanded calling points inside the board in the dot-matrix font (Regular, 15 px, extra line spacing), full station names; verify the existing calling-points page check still passes and a check that the calling-point table's computed font family is the dot-matrix font

## 4. Clock (train-departures)

- [ ] 4.1 Implement the clock from design §6; verify Playwright checks with `page.clock`: shows London time with the browser time zone set to America/New_York, shows 08:09:41 at 2026-07-01T07:09:41Z, advances one second after `clock.run_for(1000)`, and is current straight after the page is hidden and shown again

## 5. Fit and accessibility checks

- [ ] 5.1 Verify the existing no-scroll check (390x844, 6 trains, good Tube) still passes, and add one at 320 px wide asserting no horizontal scroll, every status inside its column and no destination clipped (`scrollWidth <= clientWidth`)
- [ ] 5.2 Add a fixture train whose destination has no short form and is too long for 320 px; verify it wraps and is shown in full
- [ ] 5.3 Verify keyboard expand still works and every board text/background pair is at least 4.5:1 (computed in the Playwright check from the CSS colours)
- [ ] 5.4 Run lint and the full suite: `uv run ruff check . && uv run ruff format --check .` and `uv run pytest`; verify both pass

## 6. Ship

- [ ] 6.1 Open the code PR as a draft, run the reviewer, merge once review and CI pass, and follow the deploy run until it is green
- [ ] 6.2 Owner checks the live board on their phone in light and dark mode; tick when the owner confirms
