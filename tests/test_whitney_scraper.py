from backend.ingestion import whitney


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def _record(image_url="https://whitneymedia.org/assets/artwork/1.jpg"):
    return {
        "id": "37900",
        "type": "artwork",
        "attributes": {
            "id": 37900,
            "title": "Moon Landscape",
            "display_artist_text": "Artist One",
            "display_date": "1975",
            "accession_number": "2020.1",
            "dimensions": "Overall: 20 × 30 in.",
            "medium": "Oil on canvas",
            "department": "collection",
            "classification": "Paintings",
            "credit_line": "Gift of Example",
            "images": [{"id": 1, "url": image_url}],
        },
    }


def test_extract_whitney_metadata_maps_artwork_record():
    image = whitney.extract_whitney_metadata(_record())

    assert image["image_url"] == "https://whitneymedia.org/assets/artwork/1.jpg"
    assert image["source_page_url"] == "https://whitney.org/collection/works/37900"
    assert image["title"] == "Moon Landscape"
    assert image["artist"] == "Artist One"
    assert image["date"] == "1975"
    assert image["medium"] == "Oil on canvas"
    assert image["classification"] == "Paintings"
    assert image["source_institution"] == "Whitney Museum of American Art"
    assert image["source_category"] == "museum"


def test_discover_whitney_images_follows_next_links(monkeypatch):
    responses = iter(
        [
            _Response(
                {
                    "data": [_record()],
                    "links": {"next": "https://whitney.org/api/artworks?page=2"},
                }
            ),
            _Response(
                {
                    "data": [_record("https://whitneymedia.org/assets/artwork/2.jpg")],
                    "links": {"next": None},
                }
            ),
        ]
    )
    requested_urls = []

    def request(url, **kwargs):
        requested_urls.append(url)
        return next(responses)

    monkeypatch.setattr(whitney.requests, "get", request)

    discovery = whitney.discover_whitney_images(
        max_images=None,
        all_records=True,
    )

    assert requested_urls == [
        "https://whitney.org/api/artworks?page=1",
        "https://whitney.org/api/artworks?page=2",
    ]
    assert [image.image_url for image in discovery.images] == [
        "https://whitneymedia.org/assets/artwork/1.jpg",
        "https://whitneymedia.org/assets/artwork/2.jpg",
    ]
    assert discovery.pages_fetched == 2
    assert discovery.next_page_url is None


def test_discover_whitney_images_deduplicates_and_stops_at_limit(monkeypatch):
    monkeypatch.setattr(
        whitney.requests,
        "get",
        lambda *args, **kwargs: _Response(
            {
                "data": [
                    _record(),
                    _record(),
                    _record("https://whitneymedia.org/assets/artwork/2.jpg"),
                ],
                "links": {"next": "https://whitney.org/api/artworks?page=2"},
            }
        ),
    )

    discovery = whitney.discover_whitney_images(max_images=1)

    assert [image.image_url for image in discovery.images] == [
        "https://whitneymedia.org/assets/artwork/1.jpg"
    ]
    assert discovery.pages_fetched == 1
    assert discovery.next_page_url == "https://whitney.org/api/artworks?page=2"


def test_parse_whitney_page_extracts_page_number():
    assert whitney.parse_whitney_page("https://whitney.org/api/artworks?page=13") == 13
    assert whitney.parse_whitney_page("https://whitney.org/api/artworks") is None
