# Tasks

Test-first throughout: write the failing test, then the code. Tests stay offline (fixtures under
`tests/fixtures/`).

## 1. Server: fixed order and lines per request

- [ ] 1.1 Add the canonical line order next to `LINES` in `tfl/models.py` and sort any chosen set into it (built-in defaults first, then A to Z); verify with new tests in `tests/test_tfl.py` (Fixed order scenario, default set unchanged, `TUBE_LINES` set sorted)
- [ ] 1.2 Parse a `lines` value (trim, lower-case, de-duplicate, keep only known ids; empty value means no lines) and verify with unit tests, including unknown and duplicate ids
- [ ] 1.3 `/api/tube` accepts optional `lines`: absent = server default, `lines=` = empty `good`/`disrupted`, otherwise that set; verify with `tests/test_web.py` cases against the recorded TfL fixture, and that one TfL call is still made per cache period whatever `lines` is sent
- [ ] 1.4 Unknown ids from the browser are ignored without logging, while an unknown `TUBE_LINES` id still logs a warning; verify both in tests
- [ ] 1.5 Update README's `TUBE_LINES` row (now "default for devices with no saved choice", order is fixed) and `docs/runbook.md` if its wording needs it; verify `uv run pytest tests/test_repo_hygiene.py` still passes

## 2. Page: line data and picker

- [ ] 2.1 Render the line list (id, name, colour, text colour, canonical order) and the default ids into `index.html` as a `<script type="application/json">` element; verify with a `tests/test_web.py` check of the page HTML and that the CSP is unchanged
- [ ] 2.2 Add the Lines button to the Tube panel heading (`aria-expanded`, `aria-controls`, at least 44×44 px); verify with a Playwright test that the closed panel is no taller than before and the 390×844 no-scrolling test still passes
- [ ] 2.3 Build the picker in `app.js` (fieldset, two columns of labelled checkboxes with coloured chips, "Reset to defaults", "Saved on this device"); button reads "Done" while open; focus moves in on open and back on Done; verify with Playwright tests for Opening the picker, Closing the picker and Touch and keyboard
- [ ] 2.4 Save the choice under `localStorage` key `commute.tubeLines`, send `lines=` with each Tube poll when a choice is saved, refresh at once on a change; verify with Playwright tests for Ticking a line (no reload) and Choice is per device (survives reload; a fresh context shows defaults)
- [ ] 2.5 Reset to defaults removes the key and shows the server default ticked; a corrupt key falls back to defaults; verify with Playwright tests
- [ ] 2.6 "No lines chosen" state with Lines button and attribution still shown; verify with a Playwright test
- [ ] 2.7 Check light and dark mode and the 320 px width with the picker open (no sideways scroll, text contrast AA); verify with Playwright tests in both schemes

## 3. Integration

- [ ] 3.1 Run `uv run ruff check . && uv run ruff format --check .` and `uv run pytest`; all pass
- [ ] 3.2 After deploy, on the owner's phone: add a line, reload, reset to defaults; owner confirms

## Workflow follow-up

- Code PR goes through the reviewer loop in CLAUDE.md and is merged by Claude once review and CI pass.
- Archive the change after the owner confirms 3.2 (OpenSpec PR, owner merges).
