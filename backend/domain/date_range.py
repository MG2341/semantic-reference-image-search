from __future__ import annotations

import re

_DASHES = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
    }
)
_RANGE_SEPARATOR = re.compile(r"\s*(?:-|\s+to\s+)\s*", re.IGNORECASE)


def parse_artwork_date_range(value: str | None) -> tuple[int | None, int | None]:
    if not value or not value.strip():
        return None, None

    text = re.sub(r"\s+", " ", value.strip().lower().translate(_DASHES))
    text = re.sub(r"^(?:circa|ca|c)\.?\s*", "", text)
    text = re.sub(r"\b(early|mid|middle|late)-(?=\d)", r"\1 ", text)

    qualifier_range = re.fullmatch(
        r"(early|mid|middle|late)\s+to\s+(early|mid|middle|late)\s+(\d{3,4}s)",
        text,
    )
    if qualifier_range:
        start = _parse_segment(
            f"{qualifier_range.group(1)} {qualifier_range.group(3)}"
        )
        end = _parse_segment(
            f"{qualifier_range.group(2)} {qualifier_range.group(3)}"
        )
        if start is not None and end is not None:
            return start[0], end[1]

    abbreviated_range = re.fullmatch(r"(\d{3,4})-(\d{2})", text)
    if abbreviated_range:
        start_year = int(abbreviated_range.group(1))
        end_year = (start_year // 100) * 100 + int(abbreviated_range.group(2))
        if end_year < start_year:
            end_year += 100
        return start_year, end_year

    parts = _RANGE_SEPARATOR.split(text, maxsplit=1)
    if len(parts) == 2:
        start = _parse_segment(parts[0])
        end = _parse_segment(parts[1])
        if start is not None and end is not None:
            return min(start[0], end[0]), max(start[1], end[1])
        return None, None

    interval = _parse_segment(text)
    return interval if interval is not None else (None, None)


def _parse_segment(value: str) -> tuple[int, int] | None:
    century = re.fullmatch(
        r"(?:(early|mid|middle|late)\s+)?(\d{1,2})(?:st|nd|rd|th)\s+"
        r"(?:century|c\.?)",
        value,
    )
    if century:
        number = int(century.group(2))
        if number < 1:
            return None
        return _qualify_interval(
            (number - 1) * 100,
            number * 100 - 1,
            century.group(1),
        )

    suffixed_year = re.fullmatch(
        r"(?:(early|mid|middle|late)\s+)?(\d{3,4})s",
        value,
    )
    if suffixed_year:
        start_year = int(suffixed_year.group(2))
        end_year = start_year + (99 if start_year % 100 == 0 else 9)
        return _qualify_interval(start_year, end_year, suffixed_year.group(1))

    year = re.fullmatch(r"\d{3,4}", value)
    if year:
        year_value = int(value)
        return year_value, year_value
    return None


def _qualify_interval(
    start_year: int,
    end_year: int,
    qualifier: str | None,
) -> tuple[int, int]:
    if qualifier is None:
        return start_year, end_year

    # Split broad periods into early, middle, and late thirds.
    span = end_year - start_year + 1
    first_third_end = start_year + (span - 1) // 3
    second_third_end = start_year + (2 * (span - 1)) // 3
    if qualifier == "early":
        return start_year, first_third_end
    if qualifier in {"mid", "middle"}:
        return first_third_end + 1, second_third_end
    return second_third_end + 1, end_year
