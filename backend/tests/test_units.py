from ebb.units import format_megabytes, format_size


def test_format_megabytes_has_one_decimal() -> None:
    assert format_megabytes(27_682_406) == "26.4 MB"


def test_format_size_shows_megabytes_from_a_tenth_of_one() -> None:
    assert format_size(27_682_406) == "26.4 MB"
    assert format_size(104_858) == "0.1 MB"


def test_format_size_shows_kilobytes_below_a_tenth_of_a_megabyte() -> None:
    assert format_size(8_159) == "8 KB"
    assert format_size(104_857) == "102 KB"
    assert format_size(1) == "1 KB"
    assert format_size(0) == "0 KB"
