import pytest

from backend.domain.medium_categories import classify_medium


@pytest.mark.parametrize(
    ("medium", "object_name", "classification", "expected"),
    [
        (
            "Watercolour, GOUACHE and graphite on paper",
            "Drawing",
            None,
            {"Drawing", "Watercolors", "Gouache", "Pencil/Graphite"},
        ),
        ("Oil and acrylic on canvas", "Painting", None, {"Oil colors", "Acrylic"}),
        ("Bronze", "Sculpture", None, {"Sculpture", "Metal"}),
        ("Bronze", "Medal", None, {"Metal"}),
        ("Etching and ink", "Print", None, {"Printmaking", "Ink"}),
        ("Photogravure", None, None, {"Printmaking"}),
        ("Gelatin silver print", "Print", None, {"Photography"}),
        ("Photograph with brass frame", "Photograph", None, {"Photography", "Metal"}),
        ("Wood engraving on paper", "Print", None, {"Printmaking"}),
        ("Silk screen print on paper", "Print", None, {"Printmaking"}),
        ("Mixed-media with charcoal and pastel", None, None, {"Mixed Media", "Charcoal", "Pastel"}),
        ("Porcelain", None, None, {"Ceramics"}),
        ("Silk", "Textile", None, {"Textiles/Fiber"}),
        ("Glass, gold and wood", None, None, {"Glass", "Metal", "Wood"}),
        ("Jade", None, None, {"Stone"}),
        ("Fiber paper", "Manuscript", None, {"Other"}),
        ("unknown", "Painting", None, {"Unknown"}),
        (None, None, "Photographs", {"Photography"}),
        (None, None, None, {"Unknown"}),
        ("oilcloth and printer's inkjet", None, None, {"Other"}),
    ],
)
def test_classify_medium(medium, object_name, classification, expected):
    assert classify_medium(medium, object_name, classification) == expected
