"""GT TIRES short video from a ready script (config/gt_tires/videos.json).

Real Pixabay photos/clips per scene, Edge TTS voice, word-synced captions,
brand overlay (white / black / red). Does not publish anything.
"""
import asyncio
import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import captions
from ffmpeg_paths import ff_path
from music import make_music

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
TEMP = ROOT / "temp" / "gt"
W, H, FPS = 1080, 1920, 30
GAP = 0.15          # pause after each scene, seconds
END_HOLD = 1.0      # extra hold on the last scene
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
RED = (225, 31, 38)
WHITE = (255, 255, 255)
BLACK = (14, 14, 14)
UA = {"User-Agent": "GT-TIRES-Video/1.0"}

CAR_TAGS = {"tire", "tires", "tyre", "tyres", "wheel", "wheels", "rim", "rims",
            "car", "cars", "auto", "automobile", "vehicle", "suv", "road",
            "highway", "driving", "drive", "mechanic", "garage", "rubber",
            "tread", "traffic", "service", "repair", "jeep", "truck"}
BLOCK_TAGS = {"toy", "bicycle", "bike", "motorcycle", "tractor", "woman", "girl",
              "man", "people", "child", "baby", "fashion", "model", "swing",
              "playground", "fire", "burning", "accident", "crash", "junk",
              "trash", "waste", "dump", "abandoned", "old", "rusty", "art",
              "illustration", "cartoon", "drawing", "vector", "vintage", "retro",
              "classic", "oldtimer", "convertible", "collector", "restoration"}
TIRE_TAGS = {"tire", "tires", "tyre", "tyres", "tread", "rim", "rims", "wheel",
             "wheels", "rubber"}


SPOKEN_TO_SHOWN = {"Джі Ті Тайрс": "GTTIRES", "Ді О Ті": "DOT", "Ер": "R", "Ве": "V"}  # spoken -> shown
SHOWN_FINAL = {"GTTIRES": "GT TIRES"}


def _norm(v):
    return re.sub(r"[\W_]+", "", v.lower())


def merge_spoken(events):
    """Join word events of a spoken brand name into one shown token."""
    words = [e for e in events if e.get("type") == "WordBoundary"]
    for spoken, shown in SPOKEN_TO_SHOWN.items():
        n = len(spoken.split())
        target = _norm(spoken)
        i = 0
        while i + n <= len(words):
            if _norm("".join(w["text"] for w in words[i:i + n])) == target:
                first, last = words[i], words[i + n - 1]
                merged = dict(first, text=shown,
                              duration=last["offset"] + last["duration"] - first["offset"])
                words[i:i + n] = [merged]
            i += 1
    return words


_orig_group = captions.group_words


def group_at_pauses(words, pause=0.2):
    runs, cur = [], []
    for w in words:
        if cur and w[1] - cur[-1][2] > pause:
            runs.append(cur)
            cur = []
        cur.append(w)
    if cur:
        runs.append(cur)
    return [chunk for r in runs for chunk in _orig_group(r)]


captions.group_words = group_at_pauses


def run(cmd):
    subprocess.run(cmd, check=True)


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


# ---------- voice ----------

def tts(text, voice, target, rate="+12%"):
    import edge_tts
    events = []

    async def go():
        com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        with open(target, "wb") as f:
            async for chunk in com.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    events.append(chunk)
    asyncio.run(go())
    return events


def open_tts_choice(video):
    """Engine/voice for the open-source path: explicit "engine:voice" in the
    config, or the winner of scripts/tts_compare.py (output/tts-compare.json)."""
    want = os.environ.get("GT_TTS", "").strip() or video.get("tts", "edge")
    if want == "auto":
        f = OUTPUT / "tts-compare.json"
        if not f.exists():
            raise SystemExit("tts=auto but output/tts-compare.json is missing")
        c = json.loads(f.read_text(encoding="utf-8"))["choice"]
        return c["engine"], c["voice"]
    if want == "edge":
        return None
    engine, voice = want.split(":", 1)
    return engine, voice


def open_tts_batch(engine, voice, texts, tempo=1.0):
    """Synthesize all scene texts in one go (model loads once). Returns wav paths,
    each trimmed of leading/trailing silence."""
    venv = {"ukrainian-tts": os.environ.get("VENV_UKRTTS", "/tmp/venv-ukrtts"),
            "tts_uk": os.environ.get("VENV_TTSUK", "/tmp/venv-ttsuk")}[engine]
    raw = [TEMP / f"ostts-{i}.wav" for i in range(len(texts))]
    jobs = TEMP / "ostts-jobs.json"
    jobs.write_text(json.dumps([{"text": t, "out": str(r)} for t, r in zip(texts, raw)],
                               ensure_ascii=False), encoding="utf-8")
    run([str(Path(venv) / "bin" / "python"), str(ROOT / "scripts" / "tts_render.py"),
         engine, voice, str(jobs)])
    clean = []
    for i, r in enumerate(raw):
        c = TEMP / f"voice-{i}.mp3"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(r), "-af",
             "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03,"
             "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
             + (f"atempo={tempo:.3f}," if abs(tempo - 1) > 0.001 else "") +
             "afade=t=in:d=0.01", "-ar", "44100", "-b:a", "192k", str(c)])
        clean.append(c)
    return clean


def estimate_events(text, seconds):
    """Word timings for captions when the engine gives none: spread the phrase
    over its audio by vowel count (≈ syllables), short pause after punctuation."""
    words = [w for w in text.split() if re.sub(r"[^\w'’]", "", w)]
    weights = []
    for w in words:
        v = len(re.findall(r"[аеєиіїоуюяАЕЄИІЇОУЮЯ]", w)) or 1
        weights.append(v + (0.6 if re.search(r"[,.!?:;—]$", w) else 0))
    total = sum(weights) or 1
    t, ev = 0.03, []
    span_all = max(0.2, seconds - 0.06)
    for w, k in zip(words, weights):
        span = span_all * k / total
        clean = w.strip(".,?!:;—–-«»\"")
        if clean:
            ev.append({"type": "WordBoundary", "offset": int(t * captions.TICKS),
                       "duration": int(span * 0.85 * captions.TICKS), "text": clean})
        t += span
    return ev


_WHISPER = None


def _vowels(w):
    return len(re.findall(r"[аеєиіїоуюяАЕЄИІЇОУЮЯ]", w)) or 1


def align_events(audio, text):
    """Word timings from the real voice: faster-whisper word timestamps,
    matched to the script words. Words whisper misheard or skipped get
    time spread between their matched neighbours. Falls back to estimate."""
    global _WHISPER
    seconds = duration_of(audio)
    try:
        from faster_whisper import WhisperModel
        if _WHISPER is None:
            _WHISPER = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = _WHISPER.transcribe(str(audio), language="uk", word_timestamps=True,
                                      beam_size=5, vad_filter=False)
        rec = [(_norm(w.word), w.start, w.end) for sg in segs for w in (sg.words or [])]
        rec = [r for r in rec if r[0]]
    except Exception as exc:                      # no whisper: keep the estimate
        print(f"align: whisper unavailable ({exc}); estimating", file=sys.stderr)
        return estimate_events(text, seconds)
    if not rec:
        return estimate_events(text, seconds)
    import difflib
    words = [w.strip(".,?!:;—–-«»\"") for w in text.split()]
    words = [w for w in words if _norm(w)]
    times = [None] * len(words)
    sm = difflib.SequenceMatcher(None, [_norm(w) for w in words], [r[0] for r in rec], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                times[i1 + k] = (rec[j1 + k][1], rec[j1 + k][2])
        elif tag == "replace":                    # spread script words over the heard span
            a, b = rec[j1][1], rec[j2 - 1][2]
            ws = [_vowels(w) for w in words[i1:i2]]
            t = a
            for k, wv in enumerate(ws):
                span = (b - a) * wv / sum(ws)
                times[i1 + k] = (t, t + span * 0.9)
                t += span
    # fill gaps (deleted / unheard words) between known neighbours
    i = 0
    while i < len(words):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and times[j] is None:
            j += 1
        a = times[i - 1][1] if i > 0 else 0.03
        b = times[j][0] if j < len(words) else seconds - 0.05
        b = max(b, a + 0.12 * (j - i))
        ws = [_vowels(w) for w in words[i:j]]
        t = a
        for k, wv in enumerate(ws):
            span = (b - a) * wv / sum(ws)
            times[i + k] = (t, t + span * 0.9)
            t += span
        i = j
    matched = sum(1 for tag, i1, i2, *_ in sm.get_opcodes() if tag == "equal" for _ in range(i2 - i1))
    print(f"align: {matched}/{len(words)} words matched exactly")
    return [{"type": "WordBoundary", "offset": int(st * captions.TICKS),
             "duration": int(max(0.05, en - st) * captions.TICKS), "text": w}
            for w, (st, en) in zip(words, times)]


# ---------- media search ----------

BLOCK_TAGS |= {"person", "persons", "war", "conflict", "combat", "military", "army",
               "armored", "tactical", "balaclava", "hiding", "weapon", "soldier",
               "desert", "dune", "aerial", "drone", "arial", "overhead", "drift",
               "drifting", "racing", "race", "racecar", "rally", "motorsport",
               "stunt", "smoke", "couple", "construction", "excavator", "loader",
               "machinery", "earthmoving", "wilderness", "expedition", "convoy",
               "humvee", "bulldozer", "mud", "muddy", "insect", "bee", "honeybee",
               "macro", "train", "metro", "subway", "railway", "cabin", "wooden",
               "sign", "notice", "tree", "oak", "beach", "ocean", "pedestrian",
               "shoe", "leg", "walking", "footstep", "snow", "snowfall", "escalator",
               "stair", "stairs", "staircase", "stairway", "stair-tread", "moving-staircase"}
NOT_TIRE = ("track", "mark", "skid", "print", "barrier", "smoke", "stair", "escalator")


def tag_words(tags):
    """All words of the tags, and the words that really mean the object
    (a 'tire-track' or 'tire smoke' tag does not mean a tire on screen)."""
    phrases = [t.strip().lower() for t in tags.split(",") if t.strip()]
    every = set(re.findall(r"[a-z]+", " ".join(phrases)))
    real = set()
    for ph in phrases:
        if any(x in ph for x in NOT_TIRE):
            continue
        real |= set(re.findall(r"[a-z]+", ph))
    return every, real


def _tags_ok(tags):
    every, real = tag_words(tags)
    return bool(real & CAR_TAGS) and not (every & BLOCK_TAGS)


def pixabay(kind, query, key, need=None):
    if not key:
        return []
    base = "https://pixabay.com/api/" + ("videos/" if kind == "video" else "")
    params = {"key": key, "q": query[:100], "per_page": 30, "safesearch": "true",
              "order": "popular"}
    if kind == "photo":
        params.update(image_type="photo", min_width=1080)
    else:
        params.update(video_type="film")
    req = urllib.request.Request(base + "?" + urllib.parse.urlencode(params), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        hits = json.loads(r.read().decode("utf-8")).get("hits", [])
    out = []
    for h in hits:
        tags = h.get("tags", "")
        if not _tags_ok(tags):
            continue
        _, words = tag_words(tags)
        qwords = set(re.findall(r"[a-z]+", query.lower())) - {"car", "close", "up"}
        qscore = len(words & qwords)
        score = (len(words & need) if need else 1) + qscore
        if (need and not words & need) or (kind == "video" and qscore == 0):
            continue
        if kind == "photo":
            url, w, hh = h.get("largeImageURL"), h.get("imageWidth", 0), h.get("imageHeight", 0)
        else:
            if h.get("duration", 0) < 4:
                continue
            v = None
            for name in ("large", "medium"):
                c = (h.get("videos") or {}).get(name) or {}
                if c.get("url") and max(c.get("width", 0), c.get("height", 0)) >= 1280 \
                        and 0 < c.get("size", 0) <= 40_000_000:
                    v = c
                    break
            if not v:
                continue
            url, w, hh = v["url"], v.get("width", 0), v.get("height", 0)
        if not url:
            continue
        out.append({"kind": kind, "url": url, "page_url": h.get("pageURL", ""),
                    "tags": tags, "author": h.get("user", ""), "vertical": hh > w,
                    "license": "Pixabay Content License", "score": score})
    # most relevant first, then vertical, then Pixabay's popularity order
    return sorted(out, key=lambda c: (-min(c["score"], 4), not c["vertical"]))


def download(url, target):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if len(data) < 30_000:
        raise ValueError("file too small")
    target.write_bytes(data)


def pick_media(scene, idx, key, used, shot=0):
    for m in scene["media"]:
        try:
            need = TIRE_TAGS if m.get("tire") else None
            cands = pixabay(m["type"], m["q"], key, need)
        except Exception as exc:
            print(f"Pixabay {m['type']} '{m['q']}' failed: {type(exc).__name__}")
            continue
        for c in cands:
            if c["page_url"] in used:
                continue
            ext = ".jpg" if c["kind"] == "photo" else ".mp4"
            path = TEMP / f"src-{idx}-{shot}{ext}"
            try:
                download(c["url"], path)
                if c["kind"] == "video" and duration_of(path) < 3:
                    raise ValueError("clip too short")
            except Exception as exc:
                print(f"skip {c['page_url']}: {exc}")
                continue
            used.add(c["page_url"])
            c["path"] = str(path)
            c["query"] = m["q"]
            print(f"scene {idx+1}: {c['kind']} '{m['q']}' -> {c['page_url']} [{c['tags']}]")
            return c
    return None


# ---------- overlay ----------

def font(size, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if cur and d.textlength(test, font=f) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def center_text(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def overlay(scene, marking, idx, total, base_png, panel_png):
    """base: gradients, brand, marking strip, progress. panel: label (animated in)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = Image.new("L", (1, H))
    for y in range(H):
        a = 0
        if y < 760:
            a = int(205 * (1 - y / 760) ** 1.2)
        elif y > 1250:
            a = int(225 * ((y - 1250) / (H - 1250)) ** 1.1)
        grad.putpixel((0, y), a)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    shade.putalpha(grad.resize((W, H)))
    img = Image.alpha_composite(img, shade)
    d = ImageDraw.Draw(img)
    d.rectangle([60, 92, 74, 136], fill=RED)
    d.text((92, 88), "GT TIRES", font=font(40), fill=WHITE)
    d.text((310, 99), "АВТОМОБІЛІ ПРОСТИМИ СЛОВАМИ", font=font(24, False), fill=(220, 220, 220))

    panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    p = ImageDraw.Draw(panel)
    if scene.get("end") and scene.get("question"):
        lines = wrap(p, scene["question"], font(76), W - 160)
        top = 430
        h = 70 + 92 * len(lines) + 150 + (125 if scene.get("cta_sub") else 0)
        p.rectangle([0, top, W, top + h], fill=(14, 14, 14, 215))
        p.rectangle([0, top, 14, top + h], fill=RED)
        y = top + 45
        for ln in lines:
            center_text(p, y, ln, font(76), WHITE)
            y += 92
        cta = scene.get("cta", "").upper()
        cf = font(46)
        while p.textlength(cta, font=cf) + 70 > W - 120:
            cf = font(cf.size - 2)
        cw = p.textlength(cta, font=cf) + 70
        p.rounded_rectangle([(W - cw) / 2, y + 25, (W + cw) / 2, y + 105], radius=40, fill=RED)
        center_text(p, y + 38, cta, cf, WHITE)
        if scene.get("cta_sub"):
            sf = font(44, False)
            yy = y + 135
            for ln in wrap(p, scene["cta_sub"], sf, W - 200):
                center_text(p, yy, ln, sf, (240, 240, 240))
                yy += 56
    elif scene.get("end"):
        p.rectangle([0, 470, W, 900], fill=(14, 14, 14, 205))
        center_text(p, 560, "GT TIRES", font(150), WHITE)
        p.rectangle([340, 740, 740, 752], fill=RED)
        center_text(p, 790, scene["sub"].upper(), font(52), WHITE)
    else:
        top = 405
        if marking:
            f = font(96)
            while sum(d.textlength(t, font=f) for t in marking) > W - 200:
                f = font(f.size - 4)
            widths = [d.textlength(t, font=f) for t in marking]
            total_w = sum(widths)
            x = (W - total_w) / 2
            y = 230
            d.rounded_rectangle([x - 36, y - 22, x + total_w + 36, y + 128], radius=22,
                                fill=(14, 14, 14, 215), outline=(255, 255, 255, 90), width=3)
            for i, (part, pw) in enumerate(zip(marking, widths)):
                if i in scene["hl"] and part.strip():
                    d.rounded_rectangle([x - 6, y - 8, x + pw + 6, y + 114], radius=14, fill=RED)
                col = WHITE if (not scene["hl"] or i in scene["hl"]) else (150, 150, 150)
                d.text((x, y), part, font=f, fill=col)
                x += pw
        else:
            top = 250
        big = not marking
        lf = font(104 if big else 78)
        while p.textlength(scene["label"], font=lf) > W - 160:
            lf = font(lf.size - 4)
        sf = font(50 if big else 54, False)
        sub_lines = wrap(p, scene["sub"], sf, W - 200)
        lh = lf.size + 30
        ph = 40 + lh + 64 * len(sub_lines) + 30
        pw = max([p.textlength(scene["label"], font=lf)] + [p.textlength(t, font=sf) for t in sub_lines]) + 100
        fill = (RED[0], RED[1], RED[2], 235) if (big and idx == 0) else (14, 14, 14, 205)
        p.rounded_rectangle([(W - pw) / 2, top, (W + pw) / 2, top + ph], radius=24, fill=fill)
        if fill[0] != RED[0]:
            p.rectangle([(W - pw) / 2, top, (W - pw) / 2 + 12, top + ph], fill=RED)
        center_text(p, top + 28, scene["label"], lf, WHITE)
        y = top + 28 + lh
        for t in sub_lines:
            center_text(p, y, t, sf, (240, 240, 240))
            y += 64

    d.rectangle([60, 1846, W - 60, 1852], fill=(255, 255, 255, 70))
    d.rectangle([60, 1846, 60 + int((W - 120) * (idx + 1) / total), 1852], fill=RED)
    img.save(base_png)
    panel.save(panel_png)


# ---------- scene video ----------

def scene_clip(media, base_png, panel_png, seconds, idx, target, first_shot=True):
    frames = max(1, round(seconds * FPS))
    # punch-in at the cut, then a slow push
    slow = 0.06 / frames
    z = f"min(1.0+0.16*exp(-on/5)+{slow:.6f}*on,1.3)"
    zp = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d=1:s={W}x{H}:fps={FPS}")
    if media is None:
        src = ["-f", "lavfi", "-i", f"color=c=0x0E0E0E:s={W}x{H}:r={FPS}"]
        base = "[0:v]format=rgba"
    elif media["kind"] == "photo":
        src = ["-loop", "1", "-framerate", str(FPS), "-i", media["path"]]
        base = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W*2}:{H*2},{zp},format=rgba")
    else:
        # skip the first second: stock clips often open with a fade from black
        src = ["-stream_loop", "-1", "-ss", "1.2", "-i", media["path"]]
        base = (f"[0:v]fps={FPS},scale={int(W*1.5)}:{int(H*1.5)}:force_original_aspect_ratio=increase"
                f":flags=lanczos,crop={int(W*1.5)}:{int(H*1.5)},{zp},format=rgba")
    if not first_shot:
        cut = "null"                      # hard cut inside a scene
    elif idx == 0:
        cut = "null"                      # hook: full picture from frame one
    else:
        cut = "fade=t=in:st=0:d=0.14:color=white"
    if first_shot and idx > 0:
        panel_in = ("[2:v]format=rgba,fade=t=in:st=0.08:d=0.25:alpha=1[p];"
                    "[bo][p]overlay=x=0:y='if(lt(t,0.35),70*(1-t/0.35),0)'")
    else:
        panel_in = "[2:v]format=rgba[p];[bo][p]overlay=0:0"
    vf = (f"{base},eq=contrast=1.08:saturation=1.12[b];"
          "[1:v]format=rgba[o];[b][o]overlay=0:0[bo];"
          f"{panel_in},{cut},format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", *src,
         "-loop", "1", "-framerate", str(FPS), "-i", str(base_png),
         "-loop", "1", "-framerate", str(FPS), "-i", str(panel_png),
         "-filter_complex", vf, "-frames:v", str(frames), "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
         str(target)])


# ---------- sound ----------

def make_beat(seconds, target, bpm=100):
    """Quiet kick + hat groove over the ambient pad. No external files."""
    beat = 60.0 / bpm
    kick = TEMP / "kick.wav"
    hat = TEMP / "hat.wav"
    pad = TEMP / "pad.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"aevalsrc='0.9*sin(2*PI*(45+95*exp(-28*mod(t,{beat})))*mod(t,{beat}))"
         f"*exp(-9*mod(t,{beat}))':s=44100:d={seconds:.2f}", "-ac", "2", str(kick)])
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"aevalsrc='(random(0)*2-1)*exp(-80*mod(t+{beat/2},{beat}))':s=44100:d={seconds:.2f}",
         "-af", "highpass=f=6500,volume=0.5", "-ac", "2", str(hat)])
    make_music(seconds, pad)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(kick), "-i", str(hat), "-i", str(pad),
         "-filter_complex",
         "[0:a]volume=0.55[k];[1:a]volume=0.35[h];[2:a]volume=0.9[p];"
         f"[k][h][p]amix=inputs=3:normalize=0,afade=t=in:d=0.6,"
         f"afade=t=out:st={max(0, seconds-1.5):.2f}:d=1.5",
         "-ar", "44100", str(target)])


def make_drive_beat(seconds, target, bpm=112):
    """Livelier groove: kick on every beat, clap on 2 and 4, 8th hats,
    off-beat bass that moves every bar, quiet pad underneath."""
    b = 60.0 / bpm
    bar = 4 * b
    d = f"{seconds:.2f}"
    parts = {
        "kick": (f"aevalsrc='0.95*sin(2*PI*(48+110*exp(-30*mod(t,{b})))*mod(t,{b}))"
                 f"*exp(-8*mod(t,{b}))':s=44100:d={d}", "volume=0.38"),
        "clap": (f"aevalsrc='(random(0)*2-1)*exp(-28*mod(t+{b},{2*b}))':s=44100:d={d}",
                 "bandpass=f=1600:width_type=o:w=1.4,volume=0.3"),
        "hat": (f"aevalsrc='(random(1)*2-1)*(0.55+0.45*lt(mod(t+{b/2},{b}),{b/2}))"
                f"*exp(-95*mod(t,{b/2}))':s=44100:d={d}",
                "highpass=f=7000,volume=0.38"),
        "bass": (f"aevalsrc='(0.75*sin(2*PI*F*t)+0.25*sin(4*PI*F*t))*exp(-7*mod(t+{b/2},{b}))'"
                 .replace("F", f"(55*eq(mod(floor(t/{bar}),4),0)+43.65*eq(mod(floor(t/{bar}),4),1)"
                               f"+65.41*eq(mod(floor(t/{bar}),4),2)+49*eq(mod(floor(t/{bar}),4),3))")
                 + f":s=44100:d={d}", "lowpass=f=900,volume=0.5"),
    }
    files = []
    for name, (src, af) in parts.items():
        f = TEMP / f"{name}.wav"
        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", src,
             "-af", af, "-ac", "2", str(f)])
        files.append(f)
    pad = TEMP / "pad.wav"
    make_music(seconds, pad)
    files.append(pad)
    ins = []
    for f in files:
        ins += ["-i", str(f)]
    labels = "".join(f"[{i}:a]" for i in range(len(files)))
    run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex",
         f"[{len(files)-1}:a]volume=0.8[pd];"
         + "".join(f"[{i}:a]" for i in range(len(files) - 1)) + "[pd]"
         f"amix=inputs={len(files)}:normalize=0,acompressor=threshold=0.25:ratio=2:attack=30:release=400,"
         f"afade=t=out:st={max(0, seconds-1.5):.2f}:d=1.5",
         "-ar", "44100", str(target)])


def make_pop(target):
    """Short bright blip for a panel landing on screen."""
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "aevalsrc='sin(2*PI*(1400-700*t/0.09)*t)*exp(-40*t)':s=44100:d=0.12",
         "-af", "volume=0.18", "-ac", "2", str(target)])


def make_impact(target):
    """Low boom + noise burst for the very first frame (hook)."""
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "aevalsrc='0.9*sin(2*PI*(40+90*exp(-12*t))*t)*exp(-4*t)+0.35*(random(2)*2-1)*exp(-25*t)':s=44100:d=0.9",
         "-af", "lowpass=f=4000,volume=0.7", "-ac", "2", str(target)])


def make_whoosh(target):
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "anoisesrc=color=pink:d=0.45:a=0.6", "-af",
         "highpass=f=500,lowpass=f=5000,afade=t=in:d=0.25:curve=exp,"
         "afade=t=out:st=0.25:d=0.2,volume=0.5",
         "-ac", "2", "-ar", "44100", str(target)])


# ---------- main ----------

def build(video):
    TEMP.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    scenes = video["scenes"]
    n = len(scenes)

    # 1) voice per scene, shift word timings onto one timeline
    all_events, audio_parts, durs, cursor = [], [], [], 0.0
    choice = open_tts_choice(video)
    if choice:
        print(f"voice engine: {choice[0]} / {choice[1]}")
        pre = open_tts_batch(choice[0], choice[1], [s["say"] for s in scenes],
                             float(video.get("tempo", 1.0)))
        video = dict(video, voice=f"{choice[0]}:{choice[1]}")
    for i, s in enumerate(scenes):
        mp3 = TEMP / f"voice-{i}.mp3"
        if choice:
            mp3 = pre[i]
            events = align_events(mp3, s["say"])
        else:
            events = tts(s["say"], video["voice"], mp3, video.get("rate", "+12%"))
        speech = duration_of(mp3)
        seg = speech + GAP + (END_HOLD if i == n - 1 else 0)
        wav = TEMP / f"voice-{i}.wav"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af",
             f"apad=whole_dur={seg:.3f}", "-ar", "44100", "-ac", "2", str(wav)])
        for e in events:
            e = dict(e)
            e["offset"] = e["offset"] + int(cursor * captions.TICKS)
            all_events.append(e)
        audio_parts.append(wav)
        durs.append(seg)
        cursor += seg
    total = cursor
    print(f"voice: {n} scenes, {total:.1f} s")

    voice = TEMP / "voice.wav"
    lst = TEMP / "voice.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in audio_parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-af", ("highpass=f=80,acompressor=threshold=0.2:ratio=2:attack=20:release=400,"
                 "equalizer=f=3000:t=q:w=1.5:g=2,"
                 "loudnorm=I=-15:TP=-1.5:LRA=9") if video.get("lively")
         else "loudnorm=I=-15:TP=-1.5:LRA=9", "-ar", "44100", str(voice)])

    # 2) captions in brand red, above the bottom bar
    captions.HILITE = "&H00261FE1&"
    script = " ".join(s["say"] for s in scenes)
    shown = script
    for spoken, token in SPOKEN_TO_SHOWN.items():
        shown = re.sub(r"(?<!\w)" + re.escape(spoken) + r"(?!\w)", token, shown)
    ass = TEMP / "captions.ass"
    captions.write_ass(merge_spoken(all_events), shown, total, ass)
    text = ass.read_text(encoding="utf-8")
    for token, final in SHOWN_FINAL.items():
        text = text.replace(token, final)
    text = text.replace("DejaVu Sans,74", "DejaVu Sans,86").replace("\\fscx112\\fscy112", "\\fscx138\\fscy138\\t(0,110,\\fscx120\\fscy120)")
    ass.write_text(text.replace(
        ",2,40,40,330,1", ",2,50,50,250,1").replace(
        "&H80000000,-1", "&HA0000000,-1"), encoding="utf-8")

    # 3) media + overlay + scene clips
    used, sources, clips = set(), [], []
    shots_per_scene = int(video.get("shots", 1))
    for i, s in enumerate(scenes):
        base_png, panel_png = TEMP / f"base-{i}.png", TEMP / f"panel-{i}.png"
        overlay(s, s["marking"] if "marking" in s else video.get("marking"), i, n, base_png, panel_png)
        shots = shots_per_scene if durs[i] >= 2.8 else 1
        picks = []
        for k in range(shots):
            m = pick_media(s, i, key, used, k)
            if m is None and picks:
                break
            picks.append(m)
        frames_total = round(durs[i] * FPS)
        lengths = [frames_total // len(picks)] * len(picks)
        lengths[-1] += frames_total - sum(lengths)
        for k, (m, fr) in enumerate(zip(picks, lengths)):
            clip = TEMP / f"scene-{i}-{k}.mp4"
            scene_clip(m, base_png, panel_png, fr / FPS, i, clip, first_shot=(k == 0))
            clips.append(clip)
            sources.append({kk: m[kk] for kk in ("kind", "page_url", "author", "license", "query", "tags")}
                           if m else {"kind": "none"})
    vlist = TEMP / "video.txt"
    vlist.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
    silent = TEMP / "video.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(vlist),
         "-c", "copy", str(silent)])

    # 4) beat + whoosh at cuts + ducking under voice + burn captions
    music = TEMP / "music.wav"
    lively = bool(video.get("lively"))
    if lively:
        make_drive_beat(total, music)
    else:
        make_beat(total, music)
    whoosh = TEMP / "whoosh.wav"
    make_whoosh(whoosh)
    pop, impact = TEMP / "pop.wav", TEMP / "impact.wav"
    make_pop(pop)
    make_impact(impact)
    cuts, t = [], 0.0
    for dsec in durs[:-1]:
        t += dsec
        cuts.append(t)
    out = OUTPUT / f"tiktok-gt-tires-{video['id']}.mp4"
    inputs = ["-i", str(silent), "-i", str(voice), "-i", str(music)]
    for _ in cuts:
        inputs += ["-i", str(whoosh)]
    extra = []                                  # (file, start seconds)
    if lively:
        extra.append((impact, 0.0))
        extra += [(pop, c + 0.1) for c in cuts]
    for f, _ in extra:
        inputs += ["-i", str(f)]
    fc = [f"[0:v]ass='{ff_path(ass)}',fade=t=out:st={total-0.5:.2f}:d=0.5[v]",
          "[1:a]asplit=2[vo][sc]",
          f"[2:a]volume={0.26 if lively else 0.32}[mus]",
          ("[mus][sc]sidechaincompress=threshold=0.08:ratio=2:attack=150:release=1200[duck]"
           if lively else
           "[mus][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=300[duck]")]
    wl = []
    for k, c in enumerate(cuts):
        ms = max(0, int((c - 0.22) * 1000))
        fc.append(f"[{3+k}:a]adelay={ms}|{ms}[w{k}]")
        wl.append(f"[w{k}]")
    for j, (_, st) in enumerate(extra):
        ms = int(st * 1000)
        fc.append(f"[{3+len(cuts)+j}:a]adelay={ms}|{ms}[x{j}]")
        wl.append(f"[x{j}]")
    fc.append(f"[vo][duck]{''.join(wl)}amix=inputs={2+len(wl)}:duration=first:normalize=0,"
              "alimiter=limit=0.95[a]")
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc),
         "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
         str(out)])

    # contact sheet for review
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vf",
         f"fps={n}/{total:.2f},scale=270:480,tile={n}x1", "-frames:v", "1",
         str(OUTPUT / f"tiktok-gt-tires-{video['id']}-frames.jpg")])

    meta = {
        "title": video["title"],
        "script": script,
        "voice": video["voice"],
        "duration": round(total, 1),
        "visual_sources": sources,
        "fact_sources": video.get("sources", []),
        "video": out.name,
        "editor_note": ("GT TIRES, гілка gt-tires-videos. Не опубліковано. "
                        "Кадри — ілюстрації з Pixabay, не та сама шина."),
    }
    out.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created: {out} ({total:.1f} s)")


def main():
    videos = json.loads((ROOT / "config" / "gt_tires" / "videos.json").read_text(encoding="utf-8"))
    wanted = [w.strip() for w in os.environ.get("GT_VIDEO", "").split(",") if w.strip()]
    if not wanted:
        wanted = [videos[0]["id"]]
    by_id = {v["id"]: v for v in videos}
    for w in wanted:
        build(by_id[w])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
