import pytest
from duration import parse_duration


@pytest.mark.parametrize(
    "text, seconds",
    [("45s", 45), ("2h", 7200), ("1h30m", 5400), ("1h2m3s", 3723), ("10m", 600), ("0s", 0)],
)
def test_valid(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "h", "1x", "30m1h", "1h1h", "5", "-1s"])
def test_invalid(text):
    with pytest.raises(ValueError):
        parse_duration(text)
