import pytest

from backend.domain.date_range import parse_artwork_date_range


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1920", (1920, 1920)),
        ("c. 1900", (1900, 1900)),
        ("c. 1000–1100", (1000, 1100)),
        ("1736–95", (1736, 1795)),
        ("1905–10", (1905, 1910)),
        ("1800s", (1800, 1899)),
        ("1960s", (1960, 1969)),
        ("early 1900s", (1900, 1933)),
        ("late 1800s–early 1900s", (1867, 1933)),
        ("early to mid-1800s", (1800, 1866)),
        ("19th century", (1800, 1899)),
        ("n.d.", (None, None)),
        ("1980–1801 BCE", (None, None)),
        (
            "Sunday, September 14, 1119 (year 239 of the Newar Samvat)",
            (None, None),
        ),
    ],
)
def test_parse_artwork_date_range(value, expected):
    assert parse_artwork_date_range(value) == expected
