# Tasks

Test-first throughout: write the failing test, then the code. Tests stay offline (fixtures under
`tests/fixtures/`).

## 1. Dot patterns from the font

- [ ] 1.1 Add `scripts/dot_glyphs.py` that reads `static/fonts/dot-matrix-bold.woff2` and prints the 7-row dot patterns for `0-9` and `A-Z`; commit its output as the table used by the page (with the font and OFL credit); verify with a test in `tests/test_fonts.py` that the committed table equals the script's output, that every pattern is 7 rows of equal width, and that bold "3" is 6 dots wide

## 2. Page: draw the confirmed platform in dots

- [ ] 2.1 `platformCell` draws a confirmed platform as an `aria-hidden` inline SVG: characters with one unlit column between, a 2-dot lit border, one circle per lit dot, sized 0.1em per dot; verify with Playwright tests that platform "3" gives an SVG 10 × 11 dots whose lit dots exclude exactly the bold "3" pattern, and that "12" gives 15 × 11 (Confirmed platform, Dot block size, Two-digit platform scenarios)
- [ ] 2.2 Fallback to today's solid block for a character outside the table or a block wider than 20 dots; verify with Playwright tests for a lower-case or symbol character (e.g. "2b") and a 4-character platform (Platform that cannot be drawn in dots)
- [ ] 2.3 CSS: SVG fill amber, centred in `.platform`, `vertical-align: middle`; `forced-colors` fallback; verify with a Playwright test that a confirmed row is no taller than an unconfirmed row at 320, 390 and 430 px widths, and the 390×844 no-scrolling test still passes
- [ ] 2.4 Update `test_board_colours_in_both_schemes` (confirmed is now a dot block, not an amber background; nothing but amber on the board apart from the fallback block) and keep the screen-reader words tests passing in light and dark

## 3. Integration

- [ ] 3.1 Run `uv run ruff check . && uv run ruff format --check .` and `uv run pytest`; all pass
- [ ] 3.2 After deploy, on the owner's phone in light and dark mode: confirmed platforms look right and are readable; owner confirms

## Workflow follow-up

- Code PR goes through the reviewer loop in CLAUDE.md and is merged by Claude once review and CI pass.
- Archive the change after the owner confirms 3.2 (OpenSpec PR, owner merges).
