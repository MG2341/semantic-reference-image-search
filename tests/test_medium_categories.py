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
        ("Bronze", "Sculpture", None, {"Sculpture"}),
        ("Etching and ink", "Print", None, {"Printmaking", "Ink"}),
        ("Photogravure", None, None, {"Printmaking"}),
        ("Gelatin silver print", "Print", None, {"Photography"}),
        ("Mixed-media with charcoal and pastel", None, None, {"Mixed Media", "Charcoal", "Pastel"}),
        ("Porcelain", None, None, {"Ceramics"}),
        ("Silk", "Textile", None, {"Other"}),
        ("unknown", "Painting", None, {"Unknown"}),
        (None, None, "Photographs", {"Photography"}),
        (None, None, None, {"Unknown"}),
        ("oilcloth and printer's inkjet", None, None, {"Other"}),
    ],
)
def test_classify_medium(medium, object_name, classification, expected):
    assert classify_medium(medium, object_name, classification) == expected
