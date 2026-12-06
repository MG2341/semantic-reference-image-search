import pytest

from backend.domain.metadata_normalization import normalize_filter_value


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("  Drawing\t on   PAPER ", "drawing on paper"),
        ("Straße", "strasse"),
        ("oil-on-canvas", "oil-on-canvas"),
        (" \t ", None),
        (None, None),
    ],
)
def test_normalize_filter_value(value, expected):
    assert normalize_filter_value(value) == expected
