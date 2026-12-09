"""Playwright checks of the page (task 7.3; specs/dashboard-page)."""

import os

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


def serve(tube="recorded"):
    app, _ = build(tube)
    return BackgroundServer(app, free_port())


def open_page(browser, server, width=390, height=844, scheme="light"):
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
    page = context.new_page()
    page.clock.install(time=ANCHOR)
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
        assert page.locator("#dir-label").inner_text() == "Aylesbury → Marylebone"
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
        assert page.locator("#dir-label").inner_text() == "Marylebone → Aylesbury"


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
