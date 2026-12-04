import re

_TIRE_SIZE = re.compile(
    r"(?:(?P<prefix>VF)\s*)?"
    r"(?P<width>\d{3})\s*[/\-\s]\s*(?P<aspect>\d{2})\s*[/\-\s]?\s*R?\s*"
    r"(?P<rim>\d{2}(?:[.,]\d{1,2})?)"
    r"(?:\s*(?P<suffix>LT|TL))?"
    r"(?:\s+(?P<load>\d{2,3})\s*(?P<speed>[A-Z]))?",
    re.IGNORECASE,
)
_RIM_PARTS = re.compile(r"(\d{2})(?:[.,](\d{1,2}))?")
_RIM_FRACTIONS = {None: 0.0, "0": 0.0, "00": 0.0, "5": 0.5, "50": 0.5}


def parse_tire_size_parts(raw):
    if not isinstance(raw, str):
        raise ValueError("розмір шини має бути текстом")
    match = _TIRE_SIZE.fullmatch(raw.strip())
    if match is None:
        raise ValueError(f"не вдалося розпізнати розмір шини: {raw!r}")

    rim_match = _RIM_PARTS.fullmatch(match["rim"])
    fraction = rim_match.group(2)
    if fraction not in _RIM_FRACTIONS:
        raise ValueError(f"посадка має бути цілим числом або .5: {raw!r}")
    rim = int(rim_match.group(1)) + _RIM_FRACTIONS[fraction]

    width = int(match["width"])
    aspect = int(match["aspect"])
    if not 20 <= aspect <= 100 or not 10 <= rim <= 30:
        raise ValueError(f"розмір шини поза допустимим діапазоном: {raw!r}")

    suffix = match["suffix"].upper() if match["suffix"] else None
    prefix = "VF " if match["prefix"] else ""
    canonical = f"{prefix}{width}/{aspect} R{rim:g}" + (f" {suffix}" if suffix else "")
    return {
        "canonical": canonical,
        "width_mm": width,
        "aspect": aspect,
        "rim": rim,
        "suffix": suffix,
        "load_index": match["load"],
        "speed_index": match["speed"].upper() if match["speed"] else None,
    }


def parse_tire_size(raw):
    return parse_tire_size_parts(raw)["canonical"]
