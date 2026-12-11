"""Playwright checks of the page (task 7.3; specs/dashboard-page)."""

import os
import re
from datetime import UTC, datetime, timedelta

import pytest

from tests.fake_server import ANCHOR, BackgroundServer, build, free_port

pytestmark = pytest.mark.browser
playwright_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable)
        yield browser
        browser.close()


def serve(tube="recorded", anchor=ANCHOR):
    app, _ = build(tube, anchor)
    return BackgroundServer(app, free_port())


def open_page(browser, server, width=390, height=844, scheme="light", anchor=ANCHOR, route=None):
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
    page = context.new_page()
    page.clock.install(time=anchor)
    if route:
        page.route("**/api/departures*", route)
    page.goto(server.url)
    page.wait_for_selector("#train-list li")
    page.wait_for_selector("#tube-good li")
    return page


def test_no_scrolling_on_a_phone_with_six_trains_and_good_tube(browser):
    with serve("all-good") as server:
        page = open_page(browser, server)
        assert page.locator("#train-list li").count() == 6
        assert page.locator("#tube-good li").count() == 5
        assert page.locator("#tube-disrupted li").count() == 0
        size = page.evaluate("() => [document.documentElement.scrollHeight, window.innerHeight]")
        assert size[0] <= size[1], size
        assert page.get_by_text("Powered by TfL Open Data").is_visible()


@pytest.mark.parametrize("tube", ["all-good", "multi"])
def test_nothing_cut_off_at_320_wide(browser, tube):
    with serve(tube) as server:
        page = open_page(browser, server, width=320, height=640)
        overflow = page.evaluate(
            """() => {
                const doc = document.documentElement;
                const wide = [...document.querySelectorAll('main *')]
                    .filter(e => e.getBoundingClientRect().right > doc.clientWidth + 0.5)
                    .map(e => e.className || e.tagName);
                return [doc.scrollWidth, doc.clientWidth, wide];
            }"""
        )
        assert overflow[0] <= overflow[1], overflow
        assert overflow[2] == [], overflow


def test_keyboard_expands_calling_points(browser):
    with serve() as server:
        page = open_page(browser, server)
        first = page.locator("button.train").first
        assert first.get_attribute("aria-expanded") == "false"
        first.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("text=Amersham")
        first = page.locator("button.train").first
        assert first.get_attribute("aria-expanded") == "true"
        assert page.locator("#details-0").is_visible()
        box = first.bounding_box()
        assert box["height"] >= 44 and box["width"] >= 44


def test_toggle_switches_direction_and_survives_reload(browser):
    with serve() as server:
        page = open_page(browser, server)
        assert page.locator("#dir-label").inner_text() == "Aylesbury to Marylebone"
        assert "Automatic" in page.locator("#dir-note").inner_text()
        page.click("#toggle")
        page.wait_for_function(
            "() => document.querySelector('#dir-label').textContent.startsWith('Marylebone')"
        )
        assert "Chosen manually" in page.locator("#dir-note").inner_text()
        assert "11:00" in page.locator("#dir-note").inner_text()
        page.reload()
        page.wait_for_function(
            "() => document.querySelector('#dir-label').textContent.startsWith('Marylebone')"
        )
        assert "Chosen manually" in page.locator("#dir-note").inner_text()
        page.click("#toggle")  # switching back ends the override
        page.wait_for_function(
            "() => document.querySelector('#dir-label').textContent.startsWith('Aylesbury')"
        )
        assert "Automatic" in page.locator("#dir-note").inner_text()


def test_stale_marking_when_data_ages(browser):
    with serve() as server:
        page = open_page(browser, server)
        updated = page.locator("#trains-updated")
        assert updated.inner_text().startswith("Updated 08:05")
        page.route("**/api/**", lambda route: route.abort())  # offline from now on
        page.clock.fast_forward(75_000)
        page.wait_for_function(
            "() => document.querySelector('#trains-updated').textContent.startsWith('Stale')"
        )
        assert updated.inner_text() == "Stale · 1 min old"
        assert page.locator("#train-list li").count() == 6  # last data kept


def test_disrupted_line_reason_expands(browser):
    with serve("multi") as server:
        page = open_page(browser, server)
        row = page.locator("#tube-disrupted button").first
        assert "Part Suspended · Severe Delays" in row.inner_text()
        assert not page.get_by_text("faulty train").is_visible()
        row.click()
        assert page.get_by_text("faulty train").is_visible()
        assert page.locator("#tube-disrupted button").first.get_attribute("aria-expanded") == "true"


def test_dark_mode(browser):
    with serve() as server:
        page = open_page(browser, server, scheme="dark")
        background = page.evaluate("getComputedStyle(document.body).backgroundColor")
        assert background == "rgb(0, 0, 0)"


def test_older_reply_cannot_undo_a_direction_switch(browser):
    with serve() as server:
        page = open_page(browser, server)
        # Hold the next automatic-direction reply until after the user has switched.
        held = []

        def hold(route):
            if "direction=" in route.request.url:
                route.continue_()
            else:
                held.append(route)

        page.route("**/api/departures*", hold)
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function("() => true")
        page.wait_for_timeout(200)
        assert held, "the refresh on visibility should have been held"
        page.click("#toggle")
        page.wait_for_function(
            "() => document.querySelector('#dir-label').textContent.startsWith('Marylebone')"
        )
        for route in held:
            route.continue_()
        page.wait_for_timeout(500)
        assert page.locator("#dir-label").inner_text() == "Marylebone to Aylesbury"


def _hide(page, hidden):
    page.evaluate(
        """(hidden) => {
            Object.defineProperty(document, 'hidden', {configurable: true, get: () => hidden});
            Object.defineProperty(document, 'visibilityState',
                {configurable: true, get: () => hidden ? 'hidden' : 'visible'});
            document.dispatchEvent(new Event('visibilitychange'));
        }""",
        hidden,
    )


def test_hidden_page_makes_no_requests_and_refreshes_on_return(browser):
    with serve() as server:
        page = open_page(browser, server)
        requests = []
        page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url else None)
        _hide(page, True)
        page.clock.run_for(10 * 60_000)  # ten minutes in a background tab
        assert requests == []
        _hide(page, False)
        page.wait_for_timeout(300)
        assert any("/api/departures" in url for url in requests)
        assert any("/api/tube" in url for url in requests)


def test_override_ends_at_the_next_change_point(browser):
    with serve() as server:
        page = open_page(browser, server)
        page.click("#toggle")
        page.wait_for_function(
            "() => document.querySelector('#dir-label').textContent.startsWith('Marylebone')"
        )
        # The page opened at 08:05 London; the override lasts until 11:00.
        page.clock.run_for(3 * 3600_000)
        page.wait_for_function(
            "() => document.querySelector('#dir-note').textContent.startsWith('Automatic')"
        )
        assert page.evaluate("() => localStorage.getItem('commute.override')") is None


def test_server_stale_flag_marks_recent_data_stale(browser):
    with serve() as server:
        page = open_page(browser, server)

        def stale_tube(route):
            response = route.fetch()
            body = response.json()
            body["stale"] = True
            route.fulfill(response=response, json=body)

        page.route("**/api/tube", stale_tube)
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function(
            "() => document.querySelector('#tube-updated').textContent.startsWith('Stale')"
        )
        assert page.locator("#tube-updated").inner_text() == "Stale · <1 min old"


# --- the dot-matrix departure board (change restyle-train-board-dot-matrix) -------------------

AMBER = "rgb(255, 165, 0)"
BLACK = "rgb(0, 0, 0)"
EVENING = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)


def edit_trains(edit):
    """A route handler that lets the real server answer, then edits its trains."""

    def handler(route):
        response = route.fetch()
        body = response.json()
        if body.get("trains"):
            edit(body["trains"])
        route.fulfill(response=response, json=body)

    return handler


def mixed_platforms(trains):
    trains[0].update(platform="3", platformState="confirmed")
    trains[1].update(platform="4", platformState="unconfirmed")
    trains[2].update(platform=None, platformState="unknown")
    trains[3].update(cancelled=True, status="Cancelled", reasons=["Signalling fault"])


def test_font_is_self_hosted_and_loaded(browser):
    with serve() as server:
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        urls = []
        page.on("request", lambda r: urls.append(r.url))
        page.clock.install(time=ANCHOR)
        page.goto(server.url)
        page.wait_for_selector("#train-list li")
        loaded = page.evaluate(
            """async () => {
                await document.fonts.ready;
                const faces = [...document.fonts].filter(
                    f => f.family.replace(/"/g, '') === 'Dot Matrix' && f.status === 'loaded');
                return [document.fonts.check('19px "Dot Matrix"'),
                        faces.map(f => f.weight).sort()];
            }"""
        )
        assert loaded == [True, ["400", "700"]], loaded
        assert urls and all(url.startswith(server.url + "/") for url in urls), urls
        assert any(url.endswith("/static/fonts/dot-matrix-bold.woff2") for url in urls)


def test_board_row_layout_short_name_and_delay(browser):
    with serve(anchor=EVENING) as server:
        page = open_page(browser, server, anchor=EVENING)
        assert page.locator("#dir-label").inner_text() == "Marylebone to Aylesbury"
        row = page.locator("button.train").first
        assert row.locator(".time").inner_text() == "17:27"
        assert row.locator(".dest .short").inner_text() == "Aylesbury VP"
        assert row.locator(".status").inner_text() == "Exp 17:35"
        assert row.locator(".note").inner_text() == "+8 min  Earlier signalling problems"
        named = page.get_by_role("button", name=re.compile("Aylesbury Vale Parkway"))
        assert named.count() == 1
        assert page.get_by_role("button", name=re.compile("Aylesbury VP")).count() == 0
        # time, destination, platform and status share one line, in that order
        boxes = [
            row.locator(sel).bounding_box() for sel in (".time", ".dest", ".platform", ".status")
        ]
        tops = {round(b["y"] + b["height"] / 2) for b in boxes}
        assert max(tops) - min(tops) <= 3, boxes
        lefts = [b["x"] for b in boxes]
        assert lefts == sorted(lefts), boxes


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_board_colours_in_both_schemes(browser, scheme):
    with serve() as server:
        page = open_page(browser, server, scheme=scheme, route=edit_trains(mixed_platforms))
        styles = page.evaluate(
            """() => {
                const css = (el) => { const s = getComputedStyle(el);
                    return {color: s.color, bg: s.backgroundColor, deco: s.textDecorationLine,
                            opacity: s.opacity, text: el.textContent}; };
                const rows = [...document.querySelectorAll('button.train')];
                return {
                    board: css(document.querySelector('#board')),
                    plats: rows.slice(1, 4).map(r => css(r.querySelector('.plat'))),
                    dots: (() => { const svg = rows[0].querySelector('svg.plat-dots');
                        return {fill: getComputedStyle(svg).fill,
                                circleFills: [...new Set([...svg.querySelectorAll('circle')]
                                    .map(c => getComputedStyle(c).fill))],
                                plat: rows[0].querySelector('.plat'), text: svg.textContent}; })(),
                    cancelled: ['.time', '.dest', '.status'].map(
                        s => css(rows[3].querySelector(s))),
                    cancelledRow: css(rows[3]),
                };
            }"""
        )
        assert styles["board"]["bg"] == BLACK and styles["board"]["color"] == AMBER
        unconfirmed, unknown, _ = styles["plats"]
        # a confirmed platform is a block of amber dots (no solid background, no text)
        assert styles["dots"] == {
            "fill": AMBER,
            "circleFills": [AMBER],
            "plat": None,
            "text": "",
        }, styles["dots"]
        assert unconfirmed["color"] == AMBER and unconfirmed["text"] == "4"
        assert unconfirmed["bg"] in ("rgba(0, 0, 0, 0)", BLACK)
        assert unknown["color"] == AMBER and unknown["text"] == "-"
        for part in styles["cancelled"] + [styles["cancelledRow"]]:
            assert part["color"] == AMBER and part["deco"] == "none" and part["opacity"] == "1"
        assert styles["cancelled"][2]["text"] == "Cancelled"
        # nothing on the board is any colour but amber (black only on the fallback solid block,
        # which these trains do not use)
        colours = page.evaluate(
            """() => [...document.querySelectorAll('#board *')]
                .filter(el => el.childNodes.length && [...el.childNodes].some(
                    n => n.nodeType === 3 && n.textContent.trim()))
                .map(el => [getComputedStyle(el).color, el.className])"""
        )
        for colour, name in colours:
            assert colour == AMBER, (colour, name)
        page_bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        assert page_bg == (BLACK if scheme == "dark" else "rgb(255, 255, 255)")


# --- confirmed platform drawn in dots (change restyle-confirmed-platform-dots) -------------------


def _bold_dots():
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "dot_glyphs.py"
    spec = importlib.util.spec_from_file_location("dot_glyphs", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_patterns()


def _confirm(platform, row=0):
    def edit(trains):
        trains[row].update(platform=platform, platformState="confirmed", platformChangedFrom=None)

    return edit


def _dot_block(page, row=0):
    """viewBox size, lit cells, unlit cells, box size in px, font size in px and words."""
    return (
        page.locator("button.train")
        .nth(row)
        .evaluate(
            """(row) => {
            const svg = row.querySelector('.platform svg.plat-dots');
            if (!svg) return null;
            const [,, w, h] = svg.getAttribute('viewBox').split(' ').map(Number);
            const lit = [...svg.querySelectorAll('circle')].map(
                c => [Number(c.getAttribute('cx')) - 0.5, Number(c.getAttribute('cy')) - 0.5,
                      Number(c.getAttribute('r'))]);
            const box = svg.getBoundingClientRect();
            const cell = svg.parentElement.getBoundingClientRect();
            return {w, h, lit, box: [box.width, box.height], aria: svg.getAttribute('aria-hidden'),
                    inCell: box.left >= cell.left - 0.5 && box.right <= cell.right + 0.5,
                    font: parseFloat(getComputedStyle(svg.parentElement).fontSize),
                    words: row.querySelector('.platform .visually-hidden').textContent};
        }"""
        )
    )


def _unlit(block):
    lit = {(x, y) for x, y, _ in block["lit"]}
    return {(x, y) for x in range(block["w"]) for y in range(block["h"])} - lit


def _pattern_cells(text, glyphs, left=2, top=2):
    cells, x = set(), left
    for char in text:
        rows = glyphs[char]
        cells |= {
            (x + c, top + r) for r, row in enumerate(rows) for c, d in enumerate(row) if d == "#"
        }
        x += len(rows[0]) + 1
    return cells


def test_confirmed_platform_is_a_block_of_dots_with_the_number_unlit(browser):
    glyphs = _bold_dots()
    with serve() as server:
        page = open_page(browser, server, route=edit_trains(_confirm("3")))
        block = _dot_block(page)
        assert block is not None
        assert (block["w"], block["h"]) == (10, 11)
        assert _unlit(block) == _pattern_cells("3", glyphs)
        assert {r for *_, r in block["lit"]} == {0.5}  # dots touch, as the font's do
        assert block["aria"] == "true"
        assert block["words"] == "Platform 3, confirmed"
        # dots are the lettering's size: 0.1em apart, so 1.0em x 1.1em
        width, height = block["box"]
        assert abs(width - 1.0 * block["font"]) < 0.5 and abs(height - 1.1 * block["font"]) < 0.5
        assert block["inCell"]


def test_every_single_digit_box_is_the_same_size(browser):
    glyphs = _bold_dots()

    def digits(trains):
        for i, train in enumerate(trains):
            train.update(platform=str(i + 1), platformState="confirmed", platformChangedFrom=None)

    with serve() as server:
        page = open_page(browser, server, route=edit_trains(digits))
        blocks = [_dot_block(page, row) for row in range(page.locator("button.train").count())]
        assert len(blocks) >= 2
        assert {(b["w"], b["h"]) for b in blocks} == {(10, 11)}
        assert len({round(b["box"][0], 1) for b in blocks}) == 1
        # the narrow "1" (4 dots) sits in the middle of the 6-dot space the other digits use
        assert _unlit(blocks[0]) == _pattern_cells("1", glyphs, left=3)
        assert _unlit(blocks[1]) == _pattern_cells("2", glyphs)


def test_two_digit_confirmed_platform(browser):
    glyphs = _bold_dots()
    with serve() as server:
        page = open_page(browser, server, width=320, height=640, route=edit_trains(_confirm("12")))
        block = _dot_block(page)
        assert (block["w"], block["h"]) == (15, 11)
        assert _unlit(block) == _pattern_cells("12", glyphs)
        assert block["inCell"], block
        assert block["words"] == "Platform 12, confirmed"


@pytest.mark.parametrize("platform", ["2b", "ABCD", "3-", "Q"])
def test_platform_that_cannot_be_drawn_in_dots_keeps_the_solid_block(browser, platform):
    with serve() as server:
        page = open_page(browser, server, route=edit_trains(_confirm(platform)))
        row = page.locator("button.train").first
        assert row.locator("svg").count() == 0
        box = row.locator(".plat.confirmed")
        assert box.inner_text() == platform
        assert box.get_attribute("aria-hidden") == "true"
        colours = box.evaluate(
            "b => [getComputedStyle(b).color, getComputedStyle(b).backgroundColor]"
        )
        assert colours == [BLACK, AMBER]
        words = row.locator(".visually-hidden", has_text=f"Platform {platform}, confirmed")
        assert words.count() == 1


@pytest.mark.parametrize("width", [320, 390, 430])
def test_confirmed_platform_does_not_make_the_row_taller(browser, width):
    def unconfirmed(trains):
        trains[0].update(platform="3", platformState="unconfirmed", platformChangedFrom=None)

    heights = {}
    with serve() as server:
        for name, edit in (("dots", _confirm("3")), ("plain", unconfirmed)):
            page = open_page(browser, server, width=width, route=edit_trains(edit))
            heights[name] = page.locator("button.train").first.bounding_box()["height"]
            page.context.close()
    assert heights["dots"] <= heights["plain"] + 0.5, heights


def test_dot_block_shows_in_forced_colours(browser):
    with serve() as server:
        context = browser.new_context(
            viewport={"width": 390, "height": 844}, forced_colors="active"
        )
        try:
            page = context.new_page()
            page.clock.install(time=ANCHOR)
            page.route("**/api/departures*", edit_trains(_confirm("3")))
            page.goto(server.url)
            page.wait_for_selector("svg.plat-dots")
            fill, text = page.evaluate(
                """() => {
                    const probe = document.createElement('span');
                    probe.style.color = 'CanvasText';
                    document.body.append(probe);
                    return [getComputedStyle(document.querySelector('svg.plat-dots')).fill,
                            getComputedStyle(probe).color];
                }"""
            )
        finally:
            context.close()
        assert fill == text, (fill, text)


def test_unconfirmed_platform_has_no_visible_note(browser):
    with serve() as server:
        page = open_page(browser, server, route=edit_trains(mixed_platforms))
        row = page.locator("button.train").nth(1)
        assert "not confirmed" not in row.inner_text().replace("not yet confirmed", "")
        assert row.locator(".visually-hidden", has_text="Platform 4, not yet confirmed").count()
        note = page.locator("button.train").nth(3).locator(".note")
        assert note.inner_text() == "Signalling fault"


def test_calling_points_use_the_dot_matrix_font(browser):
    with serve() as server:
        page = open_page(browser, server)
        page.locator("button.train").first.click()
        page.wait_for_selector("text=Amersham")
        family, size = page.evaluate(
            """() => { const s = getComputedStyle(document.querySelector('#details-0 table'));
                       return [s.fontFamily, s.fontSize]; }"""
        )
        assert family.startswith('"Dot Matrix"'), family
        assert size == "15px"
        assert page.locator(
            "#details-0 td", has_text="London Marylebone"
        ).is_visible()  # full names


def _clock_text(page):
    return page.locator("#board-clock").inner_text()


def test_board_clock(browser):
    with serve() as server:
        context = browser.new_context(
            viewport={"width": 390, "height": 844}, timezone_id="America/New_York"
        )
        page = context.new_page()
        summer = datetime(2026, 7, 1, 7, 9, 41, tzinfo=UTC)
        page.clock.install(time=summer - timedelta(seconds=5))
        page.goto(server.url)
        page.clock.pause_at(summer)
        assert _clock_text(page) == "08:09:41"
        assert page.locator("#board-clock").get_attribute("role") == "timer"
        page.clock.run_for(1000)
        assert _clock_text(page) == "08:09:42"
        _hide(page, True)
        page.clock.set_system_time(summer + timedelta(minutes=10, seconds=1))
        _hide(page, False)
        assert _clock_text(page) == "08:19:42"


def test_clock_keeps_time_when_data_is_stale(browser):
    with serve() as server:
        page = open_page(browser, server)
        page.route("**/api/**", lambda route: route.abort())
        page.clock.fast_forward(5 * 60_000)
        page.wait_for_function(
            "() => document.querySelector('#trains-updated').textContent.startsWith('Stale')"
        )
        page.clock.run_for(1000)
        expected = page.evaluate(
            """() => new Intl.DateTimeFormat('en-GB', {timeZone: 'Europe/London',
                hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'})
                .format(new Date())"""
        )
        assert _clock_text(page) == expected
        assert expected.startswith("08:1")


def _line_beneath_cases(trains):
    trains[0].update(
        bus=True,
        notCallingDestination=True,
        status="+8 min",
        expected="08:22",
        delayMinutes=8,
        platform="2",
        platformState="confirmed",
        platformChangedFrom="4",
        reasons=["Signalling fault"],
    )
    trains[1].update(altered="Altered: terminates at Princes Risborough", status="On time")
    trains[2].update(status="No report", reasons=[])
    trains[3].update(status="2 min early", expected="08:57", delayMinutes=-2, reasons=[])


def test_status_and_line_beneath_wording(browser):
    with serve() as server:
        page = open_page(browser, server, route=edit_trains(_line_beneath_cases))
        rows = page.locator("button.train")
        first = rows.nth(0)
        assert first.locator(".status").inner_text() == "Exp 08:22"
        assert first.locator("svg.plat-dots").count() == 1
        assert first.locator(".visually-hidden", has_text="Platform 2, confirmed").count() == 1
        assert (
            first.locator(".note").inner_text()
            == "Bus  Not calling  +8 min  Platform was 4  Signalling fault"
        )
        assert rows.nth(1).locator(".status").inner_text() == "On time"
        assert rows.nth(1).locator(".note").inner_text() == (
            "Altered: terminates at Princes Risborough"
        )
        assert rows.nth(2).locator(".status").inner_text() == "No report"
        assert rows.nth(2).locator(".note").count() == 0
        assert rows.nth(3).locator(".status").inner_text() == "Exp 08:57"
        assert rows.nth(3).locator(".note").inner_text() == "2 min early"


def _long_destination(trains):
    trains[0].update(cancelled=True, status="Cancelled", platform="12", platformState="confirmed")
    trains[2].update(status="+8 min", expected="23:59", delayMinutes=8, platform="10")
    trains[1].update(
        destination="Haddenham & Thame Parkway & Bicester Village",
        destinationShort="Haddenham & Thame Parkway & Bicester Village",
    )


def test_board_fits_320_wide_and_long_names_wrap(browser):
    with serve("all-good") as server:
        page = open_page(
            browser, server, width=320, height=640, route=edit_trains(_long_destination)
        )
        report = page.evaluate(
            """() => {
                const doc = document.documentElement;
                const rows = [...document.querySelectorAll('button.train')];
                return {
                    scroll: [doc.scrollWidth, doc.clientWidth],
                    statusOverflow: rows.map(r => { const s = r.querySelector('.status');
                        const b = s.getBoundingClientRect(), rb = r.getBoundingClientRect();
                        return s.scrollWidth > s.clientWidth || b.right > rb.right + 0.5; }),
                    destClipped: rows.map(r => { const d = r.querySelector('.dest');
                        return d.scrollWidth > d.clientWidth; }),
                    longText: rows[1].querySelector('.dest').textContent,
                    longHeight: rows[1].querySelector('.dest').getBoundingClientRect().height,
                    oneLine: rows[0].querySelector('.dest').getBoundingClientRect().height,
                };
            }"""
        )
        assert report["scroll"][0] <= report["scroll"][1], report
        assert not any(report["statusOverflow"]), report
        assert not any(report["destClipped"]), report
        assert report["longText"] == "Haddenham & Thame Parkway & Bicester Village"
        assert "…" not in report["longText"]
        assert report["longHeight"] > 1.5 * report["oneLine"], report


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_board_text_contrast(browser, scheme):
    with serve() as server:
        page = open_page(browser, server, scheme=scheme, route=edit_trains(mixed_platforms))
        page.locator("button.train").first.click()
        page.wait_for_selector("text=Amersham")
        pairs = page.evaluate(
            """() => {
                const rgb = (c) => c.match(/[\\d.]+/g).map(Number);
                const lum = ([r, g, b]) => { const f = (v) => { v /= 255;
                    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
                    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
                const background = (el) => { for (; el; el = el.parentElement) {
                    const c = rgb(getComputedStyle(el).backgroundColor);
                    if (c.length < 4 || c[3] > 0) return c.slice(0, 3); } return [255, 255, 255]; };
                return [...document.querySelectorAll('#board *')]
                    .filter(el => [...el.childNodes].some(
                        n => n.nodeType === 3 && n.textContent.trim()))
                    .map(el => { const a = lum(rgb(getComputedStyle(el).color)),
                                       b = lum(background(el));
                        return [el.textContent.slice(0, 20),
                                (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)]; });
            }"""
        )
        assert pairs
        low = [p for p in pairs if p[1] < 4.5]
        assert low == [], low


# --- choosing Tube lines (change choose-tube-lines-in-app) -------------------------------------

DEFAULT_NAMES = ["Hammersmith & City", "Circle", "Metropolitan", "Jubilee"]  # Central is disrupted
CHOICE_KEY = "commute.tubeLines"


def shown_lines(page):
    return page.locator("#tube-good .chip, #tube-disrupted .chip").all_inner_texts()


def shown_names(page):
    return [text.removeprefix("✓ ") for text in shown_lines(page)]


def open_picker(page):
    page.click("#lines-button")
    page.wait_for_selector("#tube-picker input[type=checkbox]")


def checkbox(page, name):
    return page.get_by_role("checkbox", name=name, exact=True)


def wait_for_lines(page, names):
    page.wait_for_function(
        """(names) => JSON.stringify([...document.querySelectorAll(
                '#tube-good .chip, #tube-disrupted .chip')]
                .map(c => c.textContent.replace(/^✓ /, ''))) === JSON.stringify(names)""",
        arg=names,
    )


def test_lines_button_opens_the_picker(browser):
    with serve() as server:
        page = open_page(browser, server)
        button = page.locator("#lines-button")
        assert button.inner_text() == "Lines"
        assert button.get_attribute("aria-expanded") == "false"
        assert page.locator("#tube-picker").is_hidden()
        open_picker(page)
        assert button.inner_text() == "Done"
        assert button.get_attribute("aria-expanded") == "true"
        assert button.get_attribute("aria-controls") == "tube-picker"
        boxes = page.locator("#tube-picker input[type=checkbox]")
        assert boxes.count() == 11
        labels = page.locator("#tube-picker label").all_inner_texts()
        assert [t.strip() for t in labels] == [
            "Hammersmith & City",
            "Circle",
            "Metropolitan",
            "Central",
            "Jubilee",
            "Bakerloo",
            "District",
            "Northern",
            "Piccadilly",
            "Victoria",
            "Waterloo & City",
        ]
        ticked = [boxes.nth(i).is_checked() for i in range(11)]
        assert ticked == [True] * 5 + [False] * 6
        assert page.evaluate("() => document.activeElement.type") == "checkbox"
        assert page.get_by_text("Saved on this device").is_visible()
        assert page.get_by_role("button", name="Reset to defaults").is_visible()
        # Each line name is shown in its line colour.
        chip = page.locator("#tube-picker label", has_text="Central").locator(".chip")
        assert chip.evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(227, 32, 23)"


def test_done_closes_the_picker_and_keeps_the_choice(browser):
    with serve() as server:
        page = open_page(browser, server)
        open_picker(page)
        page.click("#lines-button")
        button = page.locator("#lines-button")
        assert page.locator("#tube-picker").is_hidden()
        assert button.inner_text() == "Lines"
        assert button.get_attribute("aria-expanded") == "false"
        assert page.evaluate("() => document.activeElement.id") == "lines-button"
        assert sorted(shown_names(page)) == sorted(DEFAULT_NAMES + ["Central"])


def test_ticking_and_unticking_change_the_panel_without_reload(browser):
    with serve() as server:
        page = open_page(browser, server)
        requests = []
        page.on("request", lambda r: requests.append(r.url) if "/api/tube" in r.url else None)
        page.evaluate("() => { window.__sameDocument = true; }")
        open_picker(page)
        checkbox(page, "Northern").check()
        wait_for_lines(
            page, ["Hammersmith & City", "Circle", "Metropolitan", "Jubilee", "Northern", "Central"]
        )
        assert any("lines=" in url and "northern" in url for url in requests)
        checkbox(page, "Circle").uncheck()
        # Hiding a line needs no round trip.
        assert "Circle" not in shown_names(page)
        assert page.evaluate("() => window.__sameDocument") is True
        saved = page.evaluate(f"() => JSON.parse(localStorage.getItem('{CHOICE_KEY}'))")
        assert saved == ["hammersmith-city", "metropolitan", "central", "jubilee", "northern"]


def test_choice_is_per_device_and_survives_reload(browser):
    with serve() as server:
        page = open_page(browser, server)
        open_picker(page)
        checkbox(page, "District").check()
        wait_for_lines(
            page, ["Hammersmith & City", "Circle", "Metropolitan", "Jubilee", "District", "Central"]
        )
        page.reload()
        wait_for_lines(
            page, ["Hammersmith & City", "Circle", "Metropolitan", "Jubilee", "District", "Central"]
        )
        other = open_page(browser, server)  # a fresh browser context is another device
        assert shown_names(other) == DEFAULT_NAMES + ["Central"]


def test_fixed_order_whatever_order_lines_are_ticked(browser):
    with serve() as server:
        page = open_page(browser, server)
        open_picker(page)
        for name in ["Hammersmith & City", "Metropolitan", "Central", "Jubilee"]:
            checkbox(page, name).uncheck()
        for name in ["Victoria", "Bakerloo"]:
            checkbox(page, name).check()
        wait_for_lines(page, ["Circle", "Bakerloo", "Victoria"])


def test_reset_to_defaults(browser):
    with serve() as server:
        page = open_page(browser, server)
        open_picker(page)
        checkbox(page, "Circle").uncheck()
        checkbox(page, "Victoria").check()
        wait_for_lines(
            page, ["Hammersmith & City", "Metropolitan", "Jubilee", "Victoria", "Central"]
        )
        page.get_by_role("button", name="Reset to defaults").click()
        wait_for_lines(page, DEFAULT_NAMES + ["Central"])
        assert page.evaluate(f"() => localStorage.getItem('{CHOICE_KEY}')") is None
        assert checkbox(page, "Circle").is_checked()
        assert not checkbox(page, "Victoria").is_checked()


@pytest.mark.parametrize("stored", ["not json", '{"a": 1}', "[1, 2]", '"central"'])
def test_corrupt_saved_choice_falls_back_to_defaults(browser, stored):
    with serve() as server:
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.add_init_script(f"localStorage.setItem('{CHOICE_KEY}', {stored!r})")
        page = context.new_page()
        urls = []
        page.on("request", lambda r: urls.append(r.url) if "/api/tube" in r.url else None)
        page.clock.install(time=ANCHOR)
        page.goto(server.url)
        page.wait_for_selector("#tube-good li")
        assert shown_names(page) == DEFAULT_NAMES + ["Central"]
        assert urls and all("lines=" not in url for url in urls)


def test_no_lines_chosen(browser):
    with serve() as server:
        page = open_page(browser, server)
        open_picker(page)
        for name in DEFAULT_NAMES + ["Central"]:
            checkbox(page, name).uncheck()
        page.click("#lines-button")
        page.wait_for_function(
            "() => document.querySelector('#tube-message').textContent === 'No lines chosen'"
        )
        assert shown_lines(page) == []
        assert page.locator("#lines-button").is_visible()
        assert page.get_by_text("Powered by TfL Open Data").is_visible()
        page.reload()
        page.wait_for_function(
            "() => document.querySelector('#tube-message').textContent === 'No lines chosen'"
        )


def test_tube_heading_no_taller_with_the_lines_button(browser):
    with serve("all-good") as server:
        page = open_page(browser, server)
        head = page.locator("#tube .panel-head").bounding_box()
        assert head["height"] <= 44.5, head
        train_head = page.locator("#trains .panel-head").bounding_box()
        assert head["height"] <= train_head["height"] + 0.5


def test_picker_touch_targets_and_keyboard(browser):
    with serve() as server:
        page = open_page(browser, server)
        button = page.locator("#lines-button")
        box = button.bounding_box()
        assert box["width"] >= 44 and box["height"] >= 44, box
        button.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#tube-picker input[type=checkbox]")
        assert button.get_attribute("aria-expanded") == "true"
        for label in page.locator("#tube-picker label").all():
            box = label.bounding_box()
            assert box["width"] >= 44 and box["height"] >= 44, box
        reset = page.get_by_role("button", name="Reset to defaults").bounding_box()
        assert reset["width"] >= 44 and reset["height"] >= 44, reset
        # Space on the focused (first) checkbox unticks Hammersmith & City.
        page.keyboard.press("Space")
        assert not checkbox(page, "Hammersmith & City").is_checked()
        assert "Hammersmith & City" not in shown_names(page)
        assert page.get_by_role("group", name="Tube lines to show").is_visible()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_picker_fits_320_wide_with_readable_text(browser, scheme):
    with serve("multi") as server:
        page = open_page(browser, server, width=320, height=640, scheme=scheme)
        open_picker(page)
        overflow = page.evaluate(
            """() => {
                const doc = document.documentElement;
                const wide = [...document.querySelectorAll('main *')]
                    .filter(e => e.getBoundingClientRect().right > doc.clientWidth + 0.5)
                    .map(e => e.className || e.tagName);
                return [doc.scrollWidth, doc.clientWidth, wide];
            }"""
        )
        assert overflow[0] <= overflow[1], overflow
        assert overflow[2] == [], overflow
        pairs = page.evaluate(
            """() => {
                const rgb = (c) => c.match(/[\\d.]+/g).map(Number);
                const lum = ([r, g, b]) => { const f = (v) => { v /= 255;
                    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
                    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
                const background = (el) => { for (; el; el = el.parentElement) {
                    const c = rgb(getComputedStyle(el).backgroundColor);
                    if (c.length < 4 || c[3] > 0) return c.slice(0, 3); }
                    return rgb(getComputedStyle(document.body).backgroundColor); };
                const els = [...document.querySelectorAll('#tube-picker *, #lines-button')];
                return els
                    .filter(el => [...el.childNodes].some(
                        n => n.nodeType === 3 && n.textContent.trim()))
                    .map(el => { const a = lum(rgb(getComputedStyle(el).color)),
                                       b = lum(background(el));
                        return [el.textContent.slice(0, 20),
                                (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)]; });
            }"""
        )
        assert len(pairs) >= 13, pairs
        low = [p for p in pairs if p[1] < 4.5]
        assert low == [], low
