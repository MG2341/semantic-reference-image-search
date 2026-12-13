import io
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import pytest
from PIL import Image, ImageStat
from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

PAGE_HTML = Path(__file__).resolve().parents[1] / "frontend" / "index.html"
FRONTEND_DIR = PAGE_HTML.parent
IMAGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200">'
    '<rect width="300" height="200" fill="#98714e"/></svg>'
)
PORTRAIT = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="400"/>'


def _image_body(path: str) -> str:
    return PORTRAIT if path.endswith("/portrait.svg") else IMAGE


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser):
    context = browser.new_context()
    yield context.new_page()
    context.close()


def _result(**overrides):
    return {
        "id": 7,
        "title": "A painting",
        "artist": "An artist",
        "date": "circa 1890-1900",
        "image_url": "https://images.example.test/full.svg",
        "thumbnail_url": "https://images.example.test/thumb.svg",
        "met_page_url": "https://museum.example.test/artwork/7",
        "museum": "Example museum",
        "object_name": "Painting",
        "medium": "Oil",
        "dimensions": "50 x 60 cm",
        "height": "50",
        "width": "60",
        "credit_line": "A gift",
        "department": "Art",
        "classification": "Painting",
        "culture": "French",
        "period": "Modern",
        "dynasty": "A dynasty",
        "reign": "A reign",
        "country": "France",
        "accession_number": "2020.1",
        "is_public_domain": False,
        "score": 1.0,
        **overrides,
    }


def _proxy_url(image_url: str) -> str:
    return f"/api/image-proxy?url={quote(image_url, safe='')}"


def _open_page(
    page: Page,
    results: list[dict],
    failed_images: set[str] | None = None,
    random_results: list[dict] | None = None,
    random_requests: list | None = None,
    delayed_random: list | None = None,
    random_error: bool = False,
    delayed_thumbnails: list | None = None,
    medium_options: list[str] | None = None,
    medium_failures: list[bool] | None = None,
    source_options: list[str] | None = None,
    source_failures: list[bool] | None = None,
    failed_proxies: set[str] | None = None,
):
    requests = []
    failed_images = failed_images or set()
    failed_proxies = failed_proxies or set()

    def handle(route: Route):
        request = route.request
        requests.append((request.method, request.url))
        url = urlparse(request.url)
        if url.netloc == "viewer.example.test" and url.path == "/":
            route.fulfill(content_type="text/html", body=PAGE_HTML.read_text(encoding="utf-8"))
        elif url.netloc == "viewer.example.test" and url.path.startswith("/static/"):
            asset = (FRONTEND_DIR / url.path.removeprefix("/static/")).resolve()
            if asset.is_file() and FRONTEND_DIR.resolve() in asset.parents:
                content_type = {".js": "text/javascript", ".css": "text/css"}.get(
                    asset.suffix, "application/octet-stream"
                )
                route.fulfill(
                    content_type=content_type, body=asset.read_text(encoding="utf-8")
                )
            else:
                route.abort()
        elif url.netloc == "viewer.example.test" and url.path.startswith("/api/warmup-"):
            route.fulfill(status=204)
        elif url.netloc == "viewer.example.test" and url.path == "/api/image-proxy":
            source = parse_qs(url.query).get("url", [""])[0]
            source_url = urlparse(source)
            if source in failed_proxies or source in failed_images:
                route.fulfill(status=404)
            else:
                route.fulfill(
                    content_type="image/svg+xml", body=_image_body(source_url.path)
                )
        elif url.netloc == "viewer.example.test" and url.path == "/api/filter-options":
            is_source = parse_qs(url.query).get("field") == ["source_institution"]
            failures = source_failures if is_source else medium_failures
            options = source_options if is_source else medium_options
            if failures and failures.pop(0):
                route.fulfill(status=500)
            else:
                route.fulfill(json=options if options is not None else [])
        elif url.netloc == "viewer.example.test" and url.path == "/gallery/random":
            body = request.post_data_json
            if random_requests is not None:
                random_requests.append(body)
            if delayed_random is not None and not delayed_random:
                delayed_random.append(route)
            elif random_error:
                route.fulfill(status=500)
            else:
                excluded = set(body["exclude_ids"])
                route.fulfill(json=[
                    result for result in (random_results or [])
                    if result["id"] not in excluded
                ][:100])
        elif url.netloc == "viewer.example.test" and url.path in {"/search", "/search/image"}:
            route.fulfill(json=results)
        elif url.netloc == "images.example.test" and request.url not in failed_images:
            if delayed_thumbnails is not None and url.path.endswith("/delayed.svg"):
                delayed_thumbnails.append(route)
            else:
                route.fulfill(content_type="image/svg+xml", body=_image_body(url.path))
        else:
            route.abort()

    page.route("**/*", handle)
    page.goto("https://viewer.example.test/")
    return requests


def _search(page: Page):
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.get_by_role("button", name="View artwork: A painting")).to_be_visible()


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 320, "height": 667},
])
def test_theme_switch_updates_ui_without_resetting_filters(page: Page, viewport):
    page.set_viewport_size(viewport)
    page.emulate_media(color_scheme="light")
    _open_page(page, [_result()], medium_options=["Oil", "Watercolor"])
    toggle = page.locator("#theme-toggle")
    expect(toggle).to_have_text("Light mode")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")

    def colors():
        return page.evaluate("""() => ({
          page: getComputedStyle(document.body).backgroundColor,
          text: getComputedStyle(document.documentElement).color,
          input: getComputedStyle(document.querySelector("#query")).backgroundColor,
          filter: getComputedStyle(document.querySelector("#medium-filter summary")).backgroundColor,
          card: getComputedStyle(document.querySelector(".card")).backgroundColor,
          dialog: getComputedStyle(document.querySelector("#artwork-dialog")).backgroundColor,
        })""")

    page.locator("#medium-filter summary").click()
    page.get_by_role("checkbox", name="Watercolor").uncheck()
    page.locator("#year-filter summary").click()
    page.get_by_label("From year").fill("1900")
    _search(page)
    dark = colors()

    toggle.click()
    expect(toggle).to_have_text("Dark mode")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    light = colors()
    assert all(light[key] != dark[key] for key in dark)
    expect(page.get_by_label("From year")).to_have_value("1900")
    expect(page.get_by_role("checkbox", name="Watercolor")).not_to_be_checked()
    expect(page.locator("#query")).to_have_value("a stormy sea at night")
    page.get_by_role("button", name="View artwork: A painting").click()
    expect(page.locator("#artwork-dialog")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).click()

    toggle.focus()
    page.keyboard.press("Space")
    expect(toggle).to_have_text("Light mode")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    assert colors() == dark
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _random_search(page: Page):
    page.locator("#query").fill("")
    page.get_by_role("button", name="Search", exact=True).click()


def test_random_gallery_loads_and_excludes_images_shown_during_visit(page: Page):
    results = [_result(id=i, title=f"Random {i}") for i in range(1, 155)]
    for result in results:
        del result["score"]
    random_requests = []
    _open_page(page, [_result()], random_results=results, random_requests=random_requests)
    expect(page.locator("#results-grid .card")).to_have_count(50)
    expect(page.locator("#results-grid .card").first).to_have_text("Random 1")
    page.get_by_role("button", name="View artwork: Random 1", exact=True).click()
    expect(page.get_by_role("dialog", name="Random 1")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).click()
    page.get_by_role("button", name="View more").click()
    expect(page.locator("#results-grid .card")).to_have_count(100)

    _random_search(page)
    expect(page.locator("#results-grid .card").first).to_have_text("Random 101")
    expect(page.locator("#results-grid .card")).to_have_count(50)
    assert set(random_requests[1]["exclude_ids"]) == set(range(1, 101))

    _search(page)
    _random_search(page)
    expect(page.locator("#results-grid .card").first).to_have_text("Random 151")
    expect(page.locator("#results-grid .card")).to_have_count(4)
    assert set(random_requests[2]["exclude_ids"]) == set(range(1, 151))

    _random_search(page)
    expect(page.locator("#status")).to_have_text(
        "You have seen all available random images during this visit."
    )
    expect(page.locator("#results-grid .card")).to_have_count(0)


def test_empty_search_sends_filters_to_random_gallery_and_text_wins(page: Page):
    random_items = [_result(id=5, title="Random 5")]
    del random_items[0]["score"]
    requests = _open_page(
        page, [_result()], random_results=random_items, source_options=["Met", "Whitney"]
    )
    expect(page.locator("#results-grid .card")).to_have_text("Random 5")
    page.locator("#source-filter summary").click()
    page.locator("#source-filter").get_by_role("checkbox", name="Whitney").uncheck()
    page.locator("#year-to").fill("1900")
    requests.clear()

    _random_search(page)
    expect(page.locator("#results-grid .card")).to_have_text("Random 5")
    random_url = next(url for method, url in requests
                      if method == "POST" and urlparse(url).path == "/gallery/random")
    query = parse_qs(urlparse(random_url).query)
    assert query["source_institution"] == ["Met"]
    assert query["date_to"] == ["1900"]

    page.locator("#query").fill("a storm")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.get_by_role("button", name="View artwork: A painting")).to_be_visible()
    assert any(urlparse(url).path == "/search" for _, url in requests)


def test_random_gallery_failure_is_reported(page: Page):
    _open_page(page, [], random_error=True)
    expect(page.locator("#status")).to_have_text(
        "Could not load random images. Please try again."
    )


def test_delayed_initial_random_gallery_does_not_replace_search(page: Page):
    delayed = []
    _open_page(page, [_result()], delayed_random=delayed)
    page.wait_for_function("() => document.querySelector('#status').textContent === 'Finding random images...'")
    _search(page)
    assert len(delayed) == 1
    with page.expect_response("**/gallery/random?*"):
        delayed[0].fulfill(json=[_result(id=99, title="Stale random")])
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(page.locator("#results-grid .card")).to_have_text("A painting")


def test_text_search_opens_image_details_and_restores_focus(page: Page):
    _open_page(page, [_result()])
    _search(page)
    expect(page.locator("#status")).to_have_text("1 visual references")
    expect(page.locator(".card")).to_have_text("A painting")

    card = page.get_by_role("button", name="View artwork: A painting")
    card.focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="A painting")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("img", name="A painting")).to_have_attribute(
        "src", _proxy_url("https://images.example.test/full.svg")
    )
    expect(page.locator("#artwork-image-status")).to_be_empty()
    expect(page.locator("#artwork-metadata dd")).to_have_text(
        [
            "An artist", "circa 1890-1900", "Example museum", "Painting", "Oil",
            "50 x 60 cm", "50", "60", "A gift", "Art", "Painting", "French",
            "Modern", "A dynasty", "A reign", "France", "2020.1", "No",
        ]
    )
    source = dialog.get_by_role("link", name="View original page")
    expect(source).to_have_attribute("href", "https://museum.example.test/artwork/7")
    expect(source).to_have_attribute("target", "_blank")
    expect(source).to_have_attribute("rel", "noopener noreferrer")

    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    expect(card).to_be_focused()


def test_viewer_loads_full_image_through_backend_proxy(page: Page):
    requests = _open_page(page, [_result()])
    _search(page)
    page.get_by_role("button", name="View artwork: A painting").click()
    image = page.locator("#artwork-image")
    expect(image).to_be_visible()
    expect(image).to_have_attribute(
        "src", _proxy_url("https://images.example.test/full.svg")
    )
    expect(page.locator("#artwork-image-status")).to_be_empty()
    assert not any(url == "https://images.example.test/full.svg" for _, url in requests)
    assert any(urlparse(url).path == "/api/image-proxy" for _, url in requests)


def test_viewer_uses_direct_image_when_proxy_fails(page: Page):
    full_url = "https://images.example.test/full.svg"
    _open_page(page, [_result()], failed_proxies={full_url})
    _search(page)
    page.get_by_role("button", name="View artwork: A painting").click()
    image = page.locator("#artwork-image")
    expect(image).to_be_visible()
    expect(image).to_have_attribute("src", full_url)
    expect(page.locator("#artwork-image-status")).to_be_empty()


def test_exposure_slider_brightens_and_darkens_the_rendered_image(page: Page):
    _open_page(page, [_result()])
    _search(page)
    page.get_by_role("button", name="View artwork: A painting").click()
    slider = page.locator("#filter-exposure")
    reset = page.get_by_role("button", name="Reset", exact=True)
    canvas = page.locator("#artwork-image-canvas")
    expect(slider).to_be_enabled()
    expect(reset).to_be_disabled()
    expect(canvas).to_be_hidden()

    def set_exposure(value):
        slider.evaluate(
            """(element, value) => {
                element.value = value;
                element.dispatchEvent(new Event("input", { bubbles: true }));
            }""",
            value,
        )
        expect(canvas).to_be_visible()
        image = Image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
        return sum(ImageStat.Stat(image).mean)

    bright = set_exposure("1")
    expect(reset).to_be_enabled()
    dark = set_exposure("-1")
    assert bright > dark + 10

    reset.click()
    expect(canvas).to_be_hidden()
    expect(reset).to_be_disabled()
    expect(slider).to_have_value("0")


def test_search_without_selected_filters(page: Page):
    requests = _open_page(page, [_result()])

    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.get_by_role("button", name="View artwork: A painting")).to_be_visible()
    text_request = next(
        url for method, url in requests
        if method == "GET" and urlparse(url).path == "/search"
    )
    assert parse_qs(urlparse(text_request).query) == {
        "q": ["a stormy sea at night"],
        "k": ["100"],
    }

    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    with page.expect_response("**/search/image?*"):
        page.get_by_role("button", name="Search", exact=True).click()
    image_request = next(
        url for method, url in requests
        if method == "POST" and urlparse(url).path == "/search/image"
    )
    assert parse_qs(urlparse(image_request).query) == {
        "k": ["100"],
    }


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 320, "height": 667},
])
def test_search_examples_below_search_bar_and_each_starts_search(page: Page, viewport):
    page.set_viewport_size(viewport)
    _open_page(page, [])
    search_controls = page.locator(".search-controls").bounding_box()
    examples = page.locator(".examples").bounding_box()
    filters = page.locator(".filter-controls").bounding_box()
    assert search_controls is not None and examples is not None and filters is not None
    assert search_controls["y"] + search_controls["height"] <= examples["y"]
    assert examples["y"] + examples["height"] <= filters["y"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    buttons = page.locator(".example")
    assert buttons.count() >= 5
    for button in buttons.all():
        query = button.inner_text()
        with page.expect_response("**/search?*") as response:
            button.click()
        assert parse_qs(urlparse(response.value.url).query)["q"] == [query]
        expect(page.locator("#query")).to_have_value(query)


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 320, "height": 667},
])
def test_filter_buttons_are_compact_and_aligned(page: Page, viewport):
    page.set_viewport_size(viewport)
    _open_page(page, [], medium_options=["Oil"])
    medium = page.locator("#medium-filter summary")
    year = page.locator("#year-filter summary")
    source = page.locator("#source-filter summary")
    def assert_aligned():
        medium_box = medium.bounding_box()
        year_box = year.bounding_box()
        source_box = source.bounding_box()
        assert medium_box is not None and year_box is not None and source_box is not None
        assert medium_box["y"] == pytest.approx(year_box["y"], abs=1)
        assert source_box["y"] == pytest.approx(year_box["y"], abs=1)
        assert medium_box["height"] == pytest.approx(year_box["height"], abs=1)
        assert source_box["height"] == pytest.approx(year_box["height"], abs=1)
        assert year_box["x"] + year_box["width"] <= medium_box["x"]
        assert medium_box["x"] + medium_box["width"] <= source_box["x"]

    assert_aligned()
    medium.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("checkbox", name="Oil")).to_be_checked()
    year.click()
    expect(page.get_by_label("From year")).to_be_visible()
    page.get_by_label("From year").fill("1900")
    expect(year).to_have_text("Year")
    assert_aligned()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_source_choices_apply_to_text_and_image_searches(page: Page):
    sources = ["Cleveland", "Met", "Whitney"]
    requests = _open_page(page, [_result()], source_options=sources)
    root = page.locator("#source-filter")
    root.locator("summary").click()
    select_all = root.get_by_role("checkbox", name="Select all reference source options")
    for source in sources:
        expect(root.get_by_role("checkbox", name=source)).to_be_checked()

    with page.expect_response("**/search?*") as response:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert "source_institution" not in parse_qs(urlparse(response.value.url).query)

    root.get_by_role("checkbox", name="Cleveland").uncheck()
    assert select_all.evaluate("(el) => el.indeterminate")
    expect(root.locator("summary")).to_have_text("Reference source")
    with page.expect_response("**/search?*") as response:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert parse_qs(urlparse(response.value.url).query)["source_institution"] == [
        "Met", "Whitney",
    ]

    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    with page.expect_response("**/search/image?*") as response:
        page.get_by_role("button", name="Search", exact=True).click()
    assert parse_qs(urlparse(response.value.url).query)["source_institution"] == [
        "Met", "Whitney",
    ]

    select_all.check()
    select_all.uncheck()
    expect(root.locator("summary")).to_have_text("Reference source")
    request_count = sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    )
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one reference source."
    )
    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one reference source."
    )
    assert sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    ) == request_count

    select_all.check()
    for source in sources:
        expect(root.get_by_role("checkbox", name=source)).to_be_checked()
    with page.expect_response("**/search?*") as response:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert "source_institution" not in parse_qs(urlparse(response.value.url).query)


def test_source_options_failure_can_be_retried(page: Page):
    _open_page(page, [], source_options=["Met"], source_failures=[True, False])
    root = page.locator("#source-filter")
    root.locator("summary").click()
    expect(root.locator(".filter-status")).to_have_text(
        "Could not load reference sources. Searches will not filter by source."
    )
    root.get_by_role("button", name="Retry").click()
    expect(root.get_by_role("checkbox", name="Met")).to_be_checked()
    expect(root.locator(".filter-status")).to_be_empty()


@pytest.mark.parametrize("image_search", [False, True])
def test_search_waits_for_source_options(page: Page, image_search):
    requests = _open_page(page, [_result()])
    page.evaluate("""() => {
        const originalFetch = window.fetch;
        window.fetch = (url, ...args) => {
          if (url === "/api/filter-options?field=source_institution") {
            return new Promise((resolve) => {
              window.resolveSourceOptions = () => resolve(
                new Response(JSON.stringify(["Met", "Whitney"]))
              );
            });
          }
          return originalFetch(url, ...args);
        };
    }""")
    page.get_by_role("checkbox", name="Select all reference source options").uncheck()
    if image_search:
        page.locator("#image-input").set_input_files(
            {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
        )
        page.get_by_role("button", name="Search", exact=True).click()
    else:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert not any(urlparse(url).path in {"/search", "/search/image"} for _, url in requests)
    page.evaluate("window.resolveSourceOptions()")
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one reference source."
    )
    assert not any(urlparse(url).path in {"/search", "/search/image"} for _, url in requests)


def test_medium_choices_apply_to_text_and_image_searches(page: Page):
    requests = _open_page(
        page, [_result()], medium_options=["Metal", "Textiles/Fiber", "Glass"]
    )
    page.locator("#medium-filter-label").click()
    expect(page.get_by_role("checkbox", name="Metal")).to_be_checked()
    expect(page.get_by_role("checkbox", name="Textiles/Fiber")).to_be_checked()
    expect(page.get_by_role("checkbox", name="Glass")).to_be_checked()
    _search(page)
    text_requests = [
        url for method, url in requests
        if method == "GET" and urlparse(url).path == "/search"
    ]
    assert "medium" not in parse_qs(urlparse(text_requests[-1]).query)

    page.get_by_role("checkbox", name="Glass").uncheck()
    expect(page.locator("#medium-filter-label")).to_have_text("Medium")
    with page.expect_response("**/search?*"):
        page.get_by_role("button", name="a stormy sea at night").click()
    text_requests = [
        url for method, url in requests
        if method == "GET" and urlparse(url).path == "/search"
    ]
    assert parse_qs(urlparse(text_requests[-1]).query)["medium"] == ["Metal", "Textiles/Fiber"]

    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    with page.expect_response("**/search/image?*"):
        page.get_by_role("button", name="Search", exact=True).click()
    image_request = next(
        url for method, url in requests
        if method == "POST" and urlparse(url).path == "/search/image"
    )
    assert parse_qs(urlparse(image_request).query)["medium"] == ["Metal", "Textiles/Fiber"]

    page.get_by_role("checkbox", name="Metal").uncheck()
    page.get_by_role("checkbox", name="Textiles/Fiber").uncheck()
    expect(page.locator("#medium-filter-label")).to_have_text("Medium")
    search_request_count = sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    )
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one medium."
    )
    expect(page.locator("#results-grid .card")).to_have_count(0)
    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one medium."
    )
    assert sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    ) == search_request_count

    page.get_by_role("checkbox", name="Metal").check()
    page.get_by_role("checkbox", name="Textiles/Fiber").check()
    page.get_by_role("checkbox", name="Glass").check()
    expect(page.locator("#medium-filter-label")).to_have_text("Medium")
    with page.expect_response("**/search?*"):
        page.get_by_role("button", name="a stormy sea at night").click()
    text_requests = [
        url for method, url in requests
        if method == "GET" and urlparse(url).path == "/search"
    ]
    assert "medium" not in parse_qs(urlparse(text_requests[-1]).query)


def test_medium_options_failure_can_be_retried(page: Page):
    _open_page(page, [], medium_options=["Oil"], medium_failures=[True, False])
    page.locator("#medium-filter-label").click()
    expect(page.locator("#medium-filter-status")).to_have_text(
        "Could not load medium options. Searches will not filter by medium."
    )
    page.get_by_role("button", name="Retry").click()
    expect(page.get_by_role("checkbox", name="Oil")).to_be_checked()
    expect(page.locator("#medium-filter-status")).to_be_empty()


def test_select_all_works_before_opening_and_tracks_individual_choices(page: Page):
    requests = _open_page(page, [_result()], medium_options=["Oil", "Watercolor"])
    root = page.locator("#medium-filter")
    select_all = root.get_by_role("checkbox", name="Select all medium options")
    expect(select_all).to_be_checked()
    with page.expect_response("**/api/filter-options?field=medium"):
        select_all.uncheck()
    expect(root.locator("summary")).to_have_text("Medium")
    assert root.evaluate("(el) => el.open") is False
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one medium."
    )
    assert not any(urlparse(url).path == "/search" for _, url in requests)

    root.locator("summary").click()
    oil = root.get_by_role("checkbox", name="Oil")
    watercolor = root.get_by_role("checkbox", name="Watercolor")
    expect(oil).not_to_be_checked()
    expect(watercolor).not_to_be_checked()
    oil.check()
    assert select_all.evaluate("(el) => el.indeterminate")
    select_all.check()
    expect(oil).to_be_checked()
    expect(watercolor).to_be_checked()
    expect(root.locator("summary")).to_have_text("Medium")
    assert root.evaluate("(el) => el.open") is True
    with page.expect_response("**/search?*") as response:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert "medium" not in parse_qs(urlparse(response.value.url).query)

    select_all.focus()
    page.keyboard.press("Space")
    expect(oil).not_to_be_checked()
    expect(watercolor).not_to_be_checked()
    assert root.evaluate("(el) => el.open") is True


def test_select_all_handles_empty_options_and_loading_failure(page: Page):
    _open_page(page, [], medium_options=[], medium_failures=[True, False])
    root = page.locator("#medium-filter")
    select_all = root.get_by_role("checkbox", name="Select all medium options")
    select_all.uncheck()
    expect(root.locator(".filter-status")).to_have_text(
        "Could not load medium options. Searches will not filter by medium."
    )
    expect(select_all).to_be_checked()
    expect(root).to_have_attribute("open", "")
    page.get_by_role("button", name="Retry").click()
    expect(root.locator(".filter-status")).to_have_text("No medium options are available.")
    expect(select_all).to_be_disabled()
    expect(select_all).not_to_be_checked()
    assert page.locator("#year-filter").get_by_role("checkbox").count() == 0


@pytest.mark.parametrize("image_search", [False, True])
def test_search_waits_for_select_all_options(page: Page, image_search):
    requests = _open_page(page, [_result()])
    page.evaluate("""() => {
        const originalFetch = window.fetch;
        window.fetch = (url, ...args) => {
          if (url.startsWith("/api/filter-options")) {
            return new Promise((resolve) => {
              window.resolveFilterOptions = () => resolve(
                new Response(JSON.stringify(["Oil", "Watercolor"]))
              );
            });
          }
          return originalFetch(url, ...args);
        };
    }""")
    page.get_by_role("checkbox", name="Select all medium options").uncheck()
    if image_search:
        page.locator("#image-input").set_input_files(
            {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
        )
        page.get_by_role("button", name="Search", exact=True).click()
    else:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert not any(urlparse(url).path in {"/search", "/search/image"} for _, url in requests)
    page.evaluate("window.resolveFilterOptions()")
    expect(page.locator("#status")).to_have_text(
        "No matching images: select at least one medium."
    )
    assert not any(urlparse(url).path in {"/search", "/search/image"} for _, url in requests)


@pytest.mark.parametrize(("from_year", "to_year", "date_params"), [
    ("", "", {}),
    ("1900", "", {"date_from": ["1900"]}),
    ("", "1925", {"date_to": ["1925"]}),
    ("1900", "1925", {"date_from": ["1900"], "date_to": ["1925"]}),
])
def test_year_and_medium_apply_to_both_searches(page: Page, from_year, to_year, date_params):
    _open_page(page, [_result()], medium_options=["Oil", "Watercolor"])
    page.locator("#medium-filter-label").click()
    page.get_by_role("checkbox", name="Watercolor").uncheck()
    page.locator("#year-filter summary").click()
    page.get_by_label("From year").fill(from_year)
    page.get_by_label("To year").fill(to_year)

    with page.expect_response("**/search?*") as response:
        page.get_by_role("button", name="a stormy sea at night").click()
    assert parse_qs(urlparse(response.value.url).query) == {
        "q": ["a stormy sea at night"], "k": ["100"], "medium": ["Oil"], **date_params,
    }

    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    with page.expect_response("**/search/image?*") as response:
        page.get_by_role("button", name="Search", exact=True).click()
    assert parse_qs(urlparse(response.value.url).query) == {
        "k": ["100"], "medium": ["Oil"], **date_params,
    }
    if from_year or to_year:
        page.get_by_label("From year").fill("")
        page.get_by_label("To year").fill("")
        with page.expect_response("**/search?*") as response:
            page.get_by_role("button", name="a stormy sea at night").click()
        assert parse_qs(urlparse(response.value.url).query) == {
            "q": ["a stormy sea at night"], "k": ["100"], "medium": ["Oil"],
        }


@pytest.mark.parametrize(("from_year", "to_year", "message"), [
    ("0", "", "Years must be whole numbers from 1 to 9999."),
    ("", "10000", "Years must be whole numbers from 1 to 9999."),
    ("19.5", "", "Years must be whole numbers from 1 to 9999."),
    ("1925", "1900", "From year must not be later than to year."),
])
def test_invalid_years_stop_text_and_image_searches(page: Page, from_year, to_year, message):
    requests = _open_page(page, [_result()])
    _search(page)
    search_request_count = sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    )
    page.locator("#year-filter summary").click()
    page.get_by_label("From year").fill(from_year)
    page.get_by_label("To year").fill(to_year)
    page.locator("#year-filter summary").click()
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#year-filter")).to_have_attribute("open", "")
    expect(page.locator("#year-filter-status")).to_have_text(message)
    expect(page.locator("#status")).to_have_text(
        "Please correct the year filter before searching."
    )
    expect(page.locator("#results-grid .card")).to_have_count(0)

    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#year-filter-status")).to_have_text(message)
    assert sum(
        urlparse(url).path in {"/search", "/search/image"} for _, url in requests
    ) == search_request_count


def test_choice_filter_ui_instances_keep_selections_independent(page: Page):
    _open_page(page, [], medium_options=["Oil", "Watercolor"])
    page.evaluate("""async () => {
        const { createMultiChoiceFilter } = await import("/static/filters.js");
        const { setupMultiChoiceFilter } = await import("/static/choice-filter-ui.js");
        const root = document.createElement("details");
        root.id = "second-filter";
        root.innerHTML = `
          <summary>Second filter</summary>
          <p class="filter-status"></p>
          <div class="filter-options"></div>
          <button type="button" data-filter-retry hidden>Retry</button>`;
        document.querySelector("#search-form").append(root);
        setupMultiChoiceFilter({
          filter: createMultiChoiceFilter("second"),
          root,
          optionsUrl: "/api/filter-options?field=medium",
          text: {
            selectAll: "Select all second options",
            loading: "Loading",
            empty: "No options",
            failed: "Failed",
          },
        });
    }""")
    page.locator("#medium-filter-label").click()
    page.locator("#medium-filter").get_by_role("checkbox", name="Oil").uncheck()
    page.locator("#second-filter summary").click()
    second = page.locator("#second-filter")
    expect(second.get_by_role("checkbox", name="Oil")).to_be_checked()
    second.get_by_role("checkbox", name="Watercolor").uncheck()
    expect(page.locator("#medium-filter").get_by_role("checkbox", name="Watercolor")).to_be_checked()
    expect(page.locator("#medium-filter-label")).to_have_text("Medium")
    expect(second.locator("summary")).to_have_text("Second filter")
    second_select_all = second.get_by_role("checkbox", name="Select all second options")
    second_select_all.click()
    expect(second.get_by_role("checkbox", name="Watercolor")).to_be_checked()
    second_select_all.uncheck()
    expect(second.get_by_role("checkbox", name="Oil")).not_to_be_checked()
    expect(page.locator("#medium-filter").get_by_role("checkbox", name="Watercolor")).to_be_checked()


def test_choice_filter_defaults_and_empty_selection(page: Page):
    _open_page(page, [])
    result = page.evaluate("""async () => {
        const { createMultiChoiceFilter } = await import("/static/filters.js");
        const filter = createMultiChoiceFilter("example");
        filter.setOptions(["first", "second"]);
        const all = new URLSearchParams();
        filter.appendTo(all);
        const initial = filter.value;
        filter.setValue([]);
        const matchesNothing = filter.matchesNothing;
        let emptyRejected = false;
        try {
          filter.appendTo(new URLSearchParams());
        } catch (error) {
          if (!(error instanceof Error)) throw error;
          emptyRejected = true;
        }
        let unknownRejected = false;
        try {
          filter.setValue(["unknown"]);
        } catch (error) {
          if (!(error instanceof RangeError)) throw error;
          unknownRejected = true;
        }
        return {initial, all: all.toString(), matchesNothing, emptyRejected, unknownRejected};
    }""")
    assert result == {
        "initial": ["first", "second"],
        "all": "",
        "matchesNothing": True,
        "emptyRejected": True,
        "unknownRejected": True,
    }


def test_abstract_filter_fields_serialize_and_validate(page: Page):
    _open_page(page, [])
    result = page.evaluate("""async () => {
        const { createMultiChoiceFilter, createYearRangeFilter } =
          await import("/static/filters.js");
        const choices = createMultiChoiceFilter("example");
        const years = createYearRangeFilter("years", "from", "to");
        const empty = new URLSearchParams();
        choices.appendTo(empty);
        years.appendTo(empty);
        choices.setValue(["first", "second", "first"]);
        years.setValue({from: null, to: 1925});
        const openRange = new URLSearchParams();
        years.appendTo(openRange);
        years.setValue({from: 1900, to: 1925});
        const params = new URLSearchParams();
        choices.appendTo(params);
        years.appendTo(params);
        let invalidRange = false;
        try {
          years.setValue({from: 1925, to: 1900});
        } catch (error) {
          if (!(error instanceof RangeError)) throw error;
          invalidRange = true;
        }
        let invalidChoice = false;
        try {
          choices.setValue([" "]);
        } catch (error) {
          if (!(error instanceof TypeError)) throw error;
          invalidChoice = true;
        }
        let invalidYear = false;
        try {
          years.setValue({from: 0, to: null});
        } catch (error) {
          if (!(error instanceof RangeError)) throw error;
          invalidYear = true;
        }
        return {
          empty: empty.toString(),
          openRange: openRange.toString(),
          choices: params.getAll("example"),
          from: params.get("from"),
          to: params.get("to"),
          invalidRange,
          invalidChoice,
          invalidYear,
          remainingYears: years.value,
          remainingChoices: choices.value,
        };
    }""")
    assert result == {
        "empty": "",
        "openRange": "to=1925",
        "choices": ["first", "second"],
        "from": "1900",
        "to": "1925",
        "invalidRange": True,
        "invalidChoice": True,
        "invalidYear": True,
        "remainingYears": {"from": 1900, "to": 1925},
        "remainingChoices": ["first", "second"],
    }


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 375, "height": 667},
])
def test_backdrop_closes_viewer_without_closing_on_content(page: Page, viewport):
    page.set_viewport_size(viewport)
    _open_page(page, [_result()])
    _search(page)
    card = page.get_by_role("button", name="View artwork: A painting")
    card.click()
    dialog = page.get_by_role("dialog", name="A painting")

    page.locator("#artwork-image").click()
    expect(dialog).to_be_visible()
    page.locator("#artwork-title").click()
    expect(dialog).to_be_visible()

    page.mouse.click(1, 1)
    expect(dialog).not_to_be_visible()
    expect(card).to_be_focused()


def test_image_search_opens_additional_results_without_repeating_search(page: Page):
    results = [_result(id=i, title=f"Painting {i}") for i in range(1, 52)]
    requests = _open_page(page, results)
    page.locator("#image-input").set_input_files(
        {"name": "reference.png", "mimeType": "image/png", "buffer": b"test"}
    )
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#status")).to_have_text("50 visual references")
    page.get_by_role("button", name="View more").click()
    expect(page.locator("#status")).to_have_text("51 visual references")
    expect(page.locator("#results-grid .card").last).to_have_text("Painting 51")
    page.get_by_role("button", name="View artwork: Painting 51").click()
    expect(page.get_by_role("dialog", name="Painting 51")).to_be_visible()
    expect(page.locator("#artwork-metadata dd").first).to_have_text("An artist")
    assert sum(method == "POST" and url.endswith("/search/image?k=100")
               for method, url in requests) == 1


def test_keyboard_view_more_focuses_first_new_artwork(page: Page):
    results = [_result(id=i, title=f"Painting {i}") for i in range(1, 53)]
    requests = _open_page(page, results)
    page.get_by_role("button", name="a stormy sea at night").click()
    view_more = page.get_by_role("button", name="View more")
    view_more.focus()
    page.keyboard.press("Enter")

    expect(page.get_by_role("button", name="View artwork: Painting 51")).to_be_focused()
    expect(page.locator("#status")).to_have_text("52 visual references")
    expect(view_more).to_be_hidden()
    assert sum(method == "GET" and "/search?q=" in url for method, url in requests) == 1


def test_missing_or_failed_thumbnails_show_placeholder_and_keep_viewer_access(page: Page):
    broken = "https://images.example.test/broken-thumb.svg"
    results = [
        _result(id=1, title="Missing thumbnail", thumbnail_url=None),
        _result(id=2, title="Failed thumbnail", thumbnail_url=broken),
        _result(id=3, title="Working thumbnail"),
    ]
    requests = _open_page(page, results, {broken})
    page.get_by_role("button", name="a stormy sea at night").click()

    for title in ("Missing thumbnail", "Failed thumbnail"):
        card = page.get_by_role("button", name=f"View artwork: {title}. Thumbnail unavailable")
        expect(card.locator(".thumbnail-unavailable")).to_be_visible()
        expect(card.locator("img")).to_be_hidden()
        card.click()
        expect(page.get_by_role("dialog", name=title)).to_be_visible()
        page.get_by_role("button", name="Close", exact=True).click()

    working = page.get_by_role("button", name="View artwork: Working thumbnail")
    expect(working.locator("img")).to_be_visible()
    expect(working.locator(".thumbnail-unavailable")).to_be_hidden()
    assert not any(url.endswith("/null") for _, url in requests)


def test_missing_thumbnail_in_additional_results_shows_placeholder(page: Page):
    results = [_result(id=i, title=f"Painting {i}") for i in range(1, 51)]
    results.append(_result(id=51, title="Missing thumbnail", thumbnail_url=None))
    _open_page(page, results)
    page.get_by_role("button", name="a stormy sea at night").click()
    page.get_by_role("button", name="View more").click()

    card = page.get_by_role("button", name="View artwork: Missing thumbnail. Thumbnail unavailable")
    expect(card.locator(".thumbnail-unavailable")).to_be_visible()
    card.click()
    expect(page.get_by_role("dialog", name="Missing thumbnail")).to_be_visible()


@pytest.mark.parametrize(("viewport", "columns"), [
    ({"width": 1280, "height": 720}, 4),
    ({"width": 800, "height": 720}, 3),
    ({"width": 500, "height": 720}, 2),
    ({"width": 375, "height": 667}, 1),
])
def test_gallery_preserves_image_ratios_and_appends_results(page: Page, viewport, columns):
    page.set_viewport_size(viewport)
    items = [
        _result(
            id=i, title=f"Painting {i}",
            thumbnail_url=(
                "https://images.example.test/portrait.svg"
                if i % 2 == 0 else "https://images.example.test/thumb.svg"
            ),
        )
        for i in range(1, 53)
    ]
    requests = _open_page(page, items)
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#results-grid .card")).to_have_count(50)
    page.get_by_role("button", name="View more").click()
    expect(page.locator("#results-grid .card")).to_have_count(52)
    expect(page.locator("#results-grid .card").last).to_have_text("Painting 52")
    assert page.locator("#results-grid").evaluate(
        "(grid) => getComputedStyle(grid).getPropertyValue('--gallery-columns').trim()"
    ) == str(columns)
    for index, ratio in [(0, 3 / 2), (1, 1 / 2), (51, 1 / 2)]:
        image = page.locator("#results-grid .card img").nth(index)
        image.evaluate("(image) => { image.loading = 'eager'; }")
        expect(image).to_have_js_property("complete", True)
        assert image.evaluate("(image) => image.naturalWidth") > 0
        box = image.bounding_box()
        assert box["width"] / box["height"] == pytest.approx(ratio, abs=0.01)
    assert sum(method == "GET" and "/search?q=" in url for method, url in requests) == 1


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 500, "height": 720},
    {"width": 375, "height": 667},
])
def test_gallery_keeps_existing_cards_stable_when_images_load_and_more_are_added(
    page: Page, viewport
):
    page.set_viewport_size(viewport)
    items = [
        _result(
            id=i, title=f"Painting {i}",
            thumbnail_url=(
                "https://images.example.test/portrait.svg"
                if i % 2 == 0 else "https://images.example.test/thumb.svg"
            ),
            thumbnail_width=200 if i % 2 == 0 else 300,
            thumbnail_height=400 if i % 2 == 0 else 200,
        )
        for i in range(1, 81)
    ]
    _open_page(page, items)
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#results-grid .card")).to_have_count(50)
    positions = page.evaluate("""async () => {
        const cards = [...document.querySelectorAll("#results-grid .card")];
        const positions = () => cards.map(card => {
            const rect = card.getBoundingClientRect();
            return [rect.left + scrollX, rect.top + scrollY, rect.width, rect.height];
        });
        const before = positions();
        await Promise.all(cards.map((card, index) => new Promise((resolve, reject) => {
            const image = card.querySelector("img");
            image.loading = "eager";
            image.onload = resolve;
            image.onerror = reject;
            const width = index % 2 ? 200 : 300;
            const height = index % 2 ? 400 : 200;
            image.src = "data:image/svg+xml," + encodeURIComponent(
                `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"/>`
            );
        })));
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        return {before, after: positions()};
    }""")
    for before, after in zip(positions["before"], positions["after"]):
        assert after == pytest.approx(before, abs=0.1)

    page.get_by_role("button", name="View more").click()
    expect(page.locator("#results-grid .card")).to_have_count(80)
    after_more = page.evaluate("""() => [...document.querySelectorAll("#results-grid .card")]
        .slice(0, 50).map(card => {
            const rect = card.getBoundingClientRect();
            return [rect.left + scrollX, rect.top + scrollY, rect.width, rect.height];
        })""")
    for before, after in zip(positions["before"], after_more):
        assert after == pytest.approx(before, abs=0.1)


def test_gallery_waits_for_unknown_thumbnail_size_before_displaying(page: Page):
    delayed = []
    _open_page(
        page,
        [_result(thumbnail_url="https://images.example.test/delayed.svg")],
        delayed_thumbnails=delayed,
    )
    with page.expect_request("**/delayed.svg"):
        page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#status")).to_have_text("Loading thumbnails...")
    expect(page.locator("#results-grid .card")).to_have_count(0)
    assert len(delayed) == 1
    delayed[0].fulfill(
        content_type="image/svg+xml",
        body='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="400"/>',
    )
    expect(page.locator("#results-grid .card")).to_have_count(1)
    image = page.locator("#results-grid img").bounding_box()
    assert image["width"] / image["height"] == pytest.approx(1 / 2, abs=0.01)


def test_failed_known_thumbnail_does_not_move_other_cards(page: Page):
    delayed = []
    items = [
        _result(
            id=i, title=f"Painting {i}",
            thumbnail_url=(
                "https://images.example.test/delayed.svg"
                if i == 1 else "https://images.example.test/thumb.svg"
            ),
            thumbnail_width=300, thumbnail_height=200,
        )
        for i in range(1, 13)
    ]
    _open_page(page, items, delayed_thumbnails=delayed)
    with page.expect_request("**/delayed.svg"):
        page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#results-grid .card")).to_have_count(12)
    before = page.locator("#results-grid .card").evaluate_all(
        "(cards) => cards.map(c => { const r = c.getBoundingClientRect(); "
        "return [r.left + scrollX, r.top + scrollY, r.width, r.height]; })"
    )
    delayed[0].abort()
    expect(page.get_by_role(
        "button", name="View artwork: Painting 1. Thumbnail unavailable"
    )).to_be_visible()
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    after = page.locator("#results-grid .card").evaluate_all(
        "(cards) => cards.map(c => { const r = c.getBoundingClientRect(); "
        "return [r.left + scrollX, r.top + scrollY, r.width, r.height]; })"
    )
    for previous, current in zip(before, after):
        assert current == pytest.approx(previous, abs=0.1)


@pytest.mark.parametrize("event", ["loaded", "failed"])
def test_slow_unknown_thumbnail_recovers_without_moving(page: Page, event):
    page.clock.install()
    delayed = []
    _open_page(
        page,
        [_result(thumbnail_url="https://images.example.test/delayed.svg")],
        delayed_thumbnails=delayed,
    )
    with page.expect_request("**/delayed.svg"):
        page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator("#status")).to_have_text("Loading thumbnails...")
    page.clock.fast_forward(15000)
    card = page.get_by_role("button", name="View artwork: A painting. Loading thumbnail...")
    expect(card.locator(".thumbnail-unavailable")).to_be_visible()
    before = card.bounding_box()
    if event == "loaded":
        delayed[0].fulfill(
            content_type="image/svg+xml",
            body='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="400"/>',
        )
        card = page.get_by_role("button", name="View artwork: A painting", exact=True)
        expect(card.locator("img")).to_be_visible()
    else:
        delayed[0].abort()
        card = page.get_by_role("button", name="View artwork: A painting. Thumbnail unavailable")
        expect(card.locator(".thumbnail-unavailable")).to_be_visible()
    assert card.bounding_box() == pytest.approx(before, abs=0.1)
    card.click()
    expect(page.get_by_role("dialog", name="A painting")).to_be_visible()


def test_search_cancels_pending_unknown_random_thumbnails(page: Page):
    delayed = []
    with page.expect_request("**/delayed.svg"):
        _open_page(
            page,
            [_result()],
            random_results=[
                _result(id=99, title="Stale random",
                        thumbnail_url="https://images.example.test/delayed.svg")
            ],
            delayed_thumbnails=delayed,
        )
    expect(page.locator("#status")).to_have_text("Loading thumbnails...")
    _search(page)
    expect(page.locator("#results-grid .card")).to_have_count(1)
    expect(page.locator("#results-grid .card")).to_have_text("A painting")
    delayed[0].abort()


def test_gallery_relayouts_without_overlap_after_resizing(page: Page):
    page.set_viewport_size({"width": 1280, "height": 720})
    _open_page(page, [_result(id=i, title=f"Painting {i}") for i in range(1, 9)])
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator(".card")).to_have_count(8)
    page.set_viewport_size({"width": 500, "height": 720})
    page.wait_for_function("""() => {
        const grid = document.querySelector('#results-grid');
        const card = grid.querySelector('.card');
        const gap = parseFloat(getComputedStyle(grid).columnGap);
        return Math.abs(card.getBoundingClientRect().width - (grid.clientWidth - gap) / 2) < 1;
    }""")
    assert not page.evaluate("""() => {
        const rects = [...document.querySelectorAll(".card")].map(c => c.getBoundingClientRect());
        return rects.some((a, i) => rects.slice(i + 1).some(b =>
            a.left < b.right - 0.1 && a.right > b.left + 0.1 &&
            a.top < b.bottom - 0.1 && a.bottom > b.top + 0.1
        ));
    }""")


def test_untitled_card_shows_its_name_and_details_in_viewer(page: Page):
    _open_page(page, [_result(title=None)])
    page.get_by_role("button", name="a stormy sea at night").click()
    expect(page.locator(".card")).to_have_text("Untitled")
    page.get_by_role("button", name="View artwork: Untitled").click()
    expect(page.get_by_role("dialog", name="Untitled")).to_be_visible()
    expect(page.locator("#artwork-metadata dd").first).to_have_text("An artist")


@pytest.mark.parametrize("viewport", [
    {"width": 1280, "height": 720},
    {"width": 320, "height": 667},
])
def test_zoom_scales_and_scrolls_image_and_resets_for_another_artwork(page: Page, viewport):
    page.set_viewport_size(viewport)
    _open_page(page, [_result(), _result(id=8, title="Another painting")])
    _search(page)
    page.get_by_role("button", name="View artwork: A painting").click()
    image = page.locator("#artwork-image")
    expect(image).to_be_visible()
    expect(page.locator("#artwork-image-status")).to_be_hidden()
    assert page.locator(".artwork-image").bounding_box()["y"] + page.locator(
        ".artwork-image"
    ).bounding_box()["height"] == pytest.approx(
        image.bounding_box()["y"] + image.bounding_box()["height"], abs=1
    )
    fit_width = image.bounding_box()["width"]
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 100%")
    expect(page.get_by_role("button", name="Reset zoom")).to_be_disabled()

    for _ in range(8):
        page.get_by_role("button", name="Zoom in").click()
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 300%")
    expect(page.get_by_role("button", name="Zoom in")).to_be_disabled()
    assert image.bounding_box()["width"] == pytest.approx(fit_width * 3, abs=1)
    image_viewport = page.locator("#artwork-image-viewport")
    assert image_viewport.evaluate("(element) => element.scrollHeight > element.clientHeight")
    if viewport["width"] == 320:
        assert image_viewport.evaluate("(element) => element.scrollWidth > element.clientWidth")
        image_viewport.evaluate("(element) => element.scrollLeft = element.scrollWidth")
        assert image_viewport.evaluate("(element) => element.scrollLeft") > 0

    page.get_by_role("button", name="Zoom out").click()
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 275%")
    page.get_by_role("button", name="Reset zoom").click()
    assert image.bounding_box()["width"] == pytest.approx(fit_width, abs=1)
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 100%")
    page.get_by_role("button", name="Zoom out").click()
    page.get_by_role("button", name="Zoom out").click()
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 50%")
    expect(page.get_by_role("button", name="Zoom out")).to_be_disabled()
    assert page.locator(".artwork-image").bounding_box()["y"] + page.locator(
        ".artwork-image"
    ).bounding_box()["height"] == pytest.approx(
        image.bounding_box()["y"] + image.bounding_box()["height"], abs=1
    )
    page.get_by_role("button", name="Reset zoom").click()
    page.get_by_role("button", name="Zoom in").click()
    page.set_viewport_size({"width": 320, "height": 667})
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 125%")
    resized_width = image_viewport.evaluate("(element) => element.clientWidth")
    assert image.bounding_box()["width"] == pytest.approx(min(300, resized_width) * 1.25, abs=1)
    page.get_by_role("button", name="Close", exact=True).click()
    page.get_by_role("button", name="View artwork: Another painting").click()
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 100%")
    expect(page.get_by_role("button", name="Reset zoom")).to_be_disabled()


@pytest.mark.parametrize("image_url", [
    "https://images.example.test/broken.svg",
    "javascript:alert(1)",
])
def test_unavailable_image_uses_labeled_thumbnail_on_mobile(page: Page, image_url: str):
    page.set_viewport_size({"width": 375, "height": 667})
    _open_page(page, [_result(image_url=image_url)], {image_url})
    _search(page)
    page.get_by_role("button", name="View artwork: A painting").click()
    expect(page.locator("#artwork-image")).to_be_visible()
    expect(page.locator("#artwork-image")).to_have_attribute(
        "src", "https://images.example.test/thumb.svg"
    )
    expect(page.locator("#artwork-image-status")).to_have_text(
        "The image could not be loaded. Showing the thumbnail instead."
    )
    page.get_by_role("button", name="Zoom in").click()
    expect(page.locator("#artwork-zoom-level")).to_have_text("Zoom: 125%")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    image = page.locator("#artwork-image").bounding_box()
    status = page.locator("#artwork-image-status").bounding_box()
    assert image is not None and status is not None
    assert status["y"] >= image["y"] + image["height"]


@pytest.mark.parametrize("same_url", [False, True])
def test_failed_images_show_error_and_keep_source_link(page: Page, same_url: bool):
    image_url = "https://images.example.test/broken-full.svg"
    thumbnail_url = image_url if same_url else "https://images.example.test/broken-thumb.svg"
    requests = _open_page(
        page,
        [_result(image_url=image_url, thumbnail_url=thumbnail_url)],
        {image_url, thumbnail_url},
    )
    _search(page)
    page.wait_for_load_state("networkidle")
    before = requests.count(("GET", image_url))
    page.get_by_role("button", name="View artwork: A painting").click()
    expect(page.locator("#artwork-image-status")).to_have_text("The image could not be loaded.")
    expect(page.locator("#artwork-image")).to_be_hidden()
    expect(page.get_by_role("button", name="Zoom in")).to_be_disabled()
    expect(page.get_by_role("link", name="View original page")).to_be_visible()
    assert requests.count(("GET", image_url)) - before == 1


def test_rapid_reopening_keeps_the_new_image(page: Page):
    _open_page(page, [
        _result(),
        _result(id=8, title="Another painting", image_url="https://images.example.test/new.svg"),
    ])
    _search(page)
    page.evaluate("""() => new Promise(resolve => {
        const cards = document.querySelectorAll(".card-open");
        const dialog = document.querySelector("#artwork-dialog");
        dialog.addEventListener("close", resolve, {once: true});
        cards[0].click();
        dialog.close();
        cards[1].click();
    })""")
    expect(page.get_by_role("dialog", name="Another painting")).to_be_visible()
    expect(page.locator("#artwork-image")).to_be_visible()
    expect(page.locator("#artwork-image")).to_have_attribute(
        "src", _proxy_url("https://images.example.test/new.svg")
    )


def test_unsafe_source_and_missing_metadata_are_not_displayed(page: Page):
    _open_page(page, [_result(
        title="<img src=x onerror=alert(1)>",
        image_url="javascript:alert(1)",
        thumbnail_url=None,
        met_page_url="javascript:alert(1)",
        artist=None,
        date=None,
        museum=None,
        object_name=None,
        medium=None,
        dimensions=None,
        height=None,
        width=None,
        credit_line=None,
        department=None,
        classification=None,
        culture=None,
        period=None,
        dynasty=None,
        reign=None,
        country=None,
        accession_number=None,
        is_public_domain=None,
    )])
    page.get_by_role("button", name="a stormy sea at night").click()
    page.get_by_role("button", name="View artwork: <img src=x onerror=alert(1)>").click()
    expect(page.locator("#artwork-title")).to_have_text("<img src=x onerror=alert(1)>")
    expect(page.locator("#artwork-source")).to_be_hidden()
    expect(page.locator("#artwork-metadata dt")).to_have_count(0)
    expect(page.locator("#artwork-image-status")).to_have_text("The image could not be loaded.")
