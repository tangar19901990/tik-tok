import re

_TIRE_SIZE = re.compile(
    r"(?:(?P<prefix>VF)\s*)?"
    r"(?P<width>\d{3})\s*[/\s]\s*(?P<aspect>\d{2})\s*[/\s]?\s*R?\s*"
    r"(?P<rim>\d{2}(?:\.5)?)",
    re.IGNORECASE,
)


def parse_tire_size(raw):
    if not isinstance(raw, str):
        raise ValueError("розмір шини має бути текстом")
    match = _TIRE_SIZE.fullmatch(raw.strip())
    if match is None:
        raise ValueError(f"не вдалося розпізнати розмір шини: {raw!r}")
    aspect = int(match["aspect"])
    rim = float(match["rim"])
    if not 20 <= aspect <= 100 or not 10 <= rim <= 30:
        raise ValueError(f"розмір шини поза допустимим діапазоном: {raw!r}")
    prefix = f"{match['prefix'].upper()} " if match["prefix"] else ""
    return f"{prefix}{match['width']}/{match['aspect']} R{match['rim']}"
