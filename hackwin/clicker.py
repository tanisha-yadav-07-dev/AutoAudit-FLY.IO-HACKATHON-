"""Playwright UI checks against a disposable localhost-only generated project."""

from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright


VIEWPORTS = ((375, 812, "mobile"), (768, 1024, "tablet"), (1440, 900, "desktop"))


def run(port):
    base = "http://127.0.0.1:" + str(port) + "/"
    fails = set()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height, label in VIEWPORTS:
            page = browser.new_page(
                viewport={"width": width, "height": height},
                service_workers="block",
            )
            page.on("pageerror", lambda _error, current=label: fails.add("uncaught JavaScript error at " + current))
            page.on(
                "console",
                lambda message, current=label: fails.add("browser console error at " + current)
                if message.type == "error" else None,
            )

            def guard(route, current=label):
                url = route.request.url
                if url.startswith(base):
                    route.continue_()
                    return
                host = urlsplit(url).hostname or "unknown-host"
                fails.add("external network request blocked at " + current + ": " + host)
                route.abort()

            page.route("**/*", guard)
            try:
                page.goto(base, wait_until="networkidle", timeout=15000)
            except Error:
                fails.add("page did not load at " + label)
                page.close()
                continue

            if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                fails.add("horizontal overflow at " + label)
            if page.evaluate("document.documentElement.scrollHeight < document.body.scrollHeight"):
                fails.add("document height mismatch at " + label)

            controls = page.locator("button:visible, a:visible, input:visible, textarea:visible, select:visible")
            for index in range(min(controls.count(), 60)):
                control = controls.nth(index)
                try:
                    name = (
                        control.get_attribute("aria-label")
                        or control.get_attribute("title")
                        or control.inner_text(timeout=1000).strip()
                        or control.get_attribute("placeholder")
                    )
                    if not name:
                        fails.add("unnamed interactive control at " + label)
                    box = control.bounding_box()
                    if box and (box["width"] < 24 or box["height"] < 24):
                        fails.add("interactive target smaller than 24px at " + label)
                except Error:
                    fails.add("interactive control inspection failed at " + label)

            page.keyboard.press("Tab")
            focused = page.evaluate("document.activeElement && document.activeElement !== document.body")
            if not focused:
                fails.add("keyboard focus did not reach a control at " + label)

            buttons = page.locator("button:visible:not([disabled])")
            for index in range(min(buttons.count(), 20)):
                page.goto(base, wait_until="domcontentloaded", timeout=15000)
                posts = []
                page.on(
                    "request",
                    lambda request, seen=posts: seen.append(request.url)
                    if request.method == "POST" else None,
                )
                try:
                    button = page.locator("button:visible:not([disabled])").nth(index)
                    button.dblclick(timeout=2500)
                    page.wait_for_timeout(350)
                    if len(posts) > 1 and len(set(posts)) < len(posts):
                        fails.add("button double-click repeated a POST at " + label)
                except Error:
                    # The page may change after an earlier button action; report only if the
                    # indexed control still exists and is enabled.
                    if page.locator("button:visible:not([disabled])").count() > index:
                        fails.add("button interaction failed at " + label)

            page.close()
        browser.close()
    return sorted(fails)
