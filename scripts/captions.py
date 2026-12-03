"""Word-synced ASS captions built from Edge TTS timing events."""
import re

TICKS = 10_000_000  # Edge TTS offsets are in 100-ns ticks
HILITE = "&H0018C5F5&"  # F5C518 in ASS BGR
MAX_WORDS = 4
MAX_CHARS = 20


def _clean(value):
    return re.sub(r"\s+", " ", value).strip()


def words_from_events(events, text, duration):
    """Return [(word, start_sec, end_sec)]. Uses WordBoundary events when
    present, then SentenceBoundary (split by letters), else even split."""
    words = [e for e in events if e.get("type") == "WordBoundary"]
    if words:
        out = []
        for e in words:
            start = e["offset"] / TICKS
            end = start + e["duration"] / TICKS
            word = _clean(e["text"])
            if word:
                out.append((word, start, end))
        return out

    sentences = [e for e in events if e.get("type") == "SentenceBoundary"]
    out = []
    for e in sentences:
        parts = _clean(e["text"]).split()
        if not parts:
            continue
        start = e["offset"] / TICKS
        end = start + e["duration"] / TICKS
        total = sum(len(p) for p in parts)
        cursor = start
        for p in parts:
            span = (end - start) * len(p) / total
            out.append((p, cursor, cursor + span))
            cursor += span
    if out:
        return out

    parts = _clean(text).split()
    total = sum(len(p) for p in parts) or 1
    cursor = 0.0
    for p in parts:
        span = duration * len(p) / total
        out.append((p, cursor, cursor + span))
        cursor += span
    return out


def _norm(value):
    return re.sub(r"[\W_]+", "", value.lower())


def restore_punctuation(words, text):
    """Replace event words by script tokens (with punctuation) when they align.
    Returns the original words unchanged if alignment fails anywhere."""
    tokens = text.split()
    out, i = [], 0
    for token in tokens:
        target = _norm(token)
        if not target:
            continue
        acc, start, end, taken = "", None, None, 0
        while i < len(words) and len(acc) < len(target):
            w, s, e = words[i]
            acc += _norm(w)
            start = s if start is None else start
            end = e
            i += 1
            taken += 1
        if acc != target or taken == 0:
            return words
        out.append((token, start, end))
    return out if i == len(words) else words


def group_words(words):
    """Group into short on-screen chunks; break after sentence punctuation."""
    chunks, current = [], []
    for item in words:
        candidate = current + [item]
        too_long = len(" ".join(w for w, _, _ in candidate)) > MAX_CHARS
        if current and (len(candidate) > MAX_WORDS or too_long):
            chunks.append(current)
            current = [item]
        else:
            current = candidate
        if len(current) >= 2 and re.search(r"[.!?…]$", item[0]):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    return chunks


def _stamp(sec):
    cs = int(round(sec * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def _hook_lines(value, width=14):
    words, lines, current = str(value or "").split(), [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if current and len(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines[:3]


def _hook_dialogue(hook):
    text = "\\N".join(_hook_lines(hook)).upper()
    text = text.replace("{", "(").replace("}", ")")
    tags = ("{\\an5\\pos(540,600)\\fs104\\bord10\\shad0"
            "\\fscx72\\fscy72\\t(0,150,\\fscx100\\fscy100)\\fad(0,120)}")
    return f"Dialogue: 1,{_stamp(0.0)},{_stamp(1.2)},Cap,,0,0,0,,{tags}{text}"


def write_ass(events, text, duration, target, hook=None):
    words = restore_punctuation(words_from_events(events, text, duration), text)
    chunks = group_words(words)
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Cap,DejaVu Sans,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
        "-1,0,0,0,100,100,0,0,1,9,0,2,90,150,620,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    spans = []
    for ci, chunk in enumerate(chunks):
        next_start = chunks[ci + 1][0][1] if ci + 1 < len(chunks) else duration
        spans.append(min(max(chunk[-1][2], chunk[-1][1] + 0.15), next_start))

    lines = []
    for ci, chunk in enumerate(chunks):
        chunk_end = spans[ci]
        for wi, (_, start, _) in enumerate(chunk):
            if wi == 0 and ci > 0:
                start = spans[ci - 1]
            end = chunk[wi + 1][1] if wi + 1 < len(chunk) else chunk_end
            end = max(end, start + 0.04)
            parts = []
            for wj, (w, _, _) in enumerate(chunk):
                w = w.replace("{", "(").replace("}", ")")
                if wj == wi:
                    parts.append(f"{{\\c{HILITE}\\fscx112\\fscy112}}{w}{{\\r}}")
                else:
                    parts.append(w)
            lines.append(
                f"Dialogue: 0,{_stamp(start)},{_stamp(end)},Cap,,0,0,0,,{' '.join(parts)}"
            )
    if hook:\n        lines.insert(0, _hook_dialogue(hook))\n    target.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return len(chunks)
