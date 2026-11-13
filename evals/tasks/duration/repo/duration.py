def parse_duration(text: str) -> int:
    """Seconds in a duration like "1h30m", "45s", "2h" or "1h2m3s".

    Units are h, m and s, each at most once and in that order; anything else raises ValueError.
    """
    raise NotImplementedError
