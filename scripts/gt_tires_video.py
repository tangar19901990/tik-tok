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
GAP = 0.25          # pause after each scene, seconds
END_HOLD = 1.2      # extra hold on the last scene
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


SPOKEN_TO_SHOWN = {"Джі Ті Тайрс": "GTTIRES", "Ер": "R", "Ве": "V"}  # spoken -> shown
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

def tts(text, voice, target):
    import edge_tts
    events = []

    async def go():
        com = edge_tts.Communicate(text, voice, rate="+10%", boundary="WordBoundary")
        with open(target, "wb") as f:
            async for chunk in com.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    events.append(chunk)
    asyncio.run(go())
    return events


# ---------- media search ----------

def _tags_ok(tags):
    words = set(re.findall(r"[a-z]+", tags.lower()))
    return bool(words & CAR_TAGS) and not (words & BLOCK_TAGS)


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
        words = set(re.findall(r"[a-z]+", tags.lower()))
        score = len(words & need) if need else 1
        if score == 0:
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
    return sorted(out, key=lambda c: (-min(c["score"], 3), not c["vertical"]))


def download(url, target):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if len(data) < 30_000:
        raise ValueError("file too small")
    target.write_bytes(data)


def pick_media(scene, idx, key, used):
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
            path = TEMP / f"src-{idx}{ext}"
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


def center_text(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def overlay(scene, marking, idx, total, target):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # dark gradients top and bottom for readability
    grad = Image.new("L", (1, H))
    for y in range(H):
        a = 0
        if y < 760:
            a = int(205 * (1 - y / 760) ** 1.2)
        elif y > 1250:
            a = int(215 * ((y - 1250) / (H - 1250)) ** 1.1)
        grad.putpixel((0, y), a)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    shade.putalpha(grad.resize((W, H)))
    img = Image.alpha_composite(img, shade)
    d = ImageDraw.Draw(img)

    # brand line
    d.rectangle([60, 92, 74, 136], fill=RED)
    d.text((92, 88), "GT TIRES", font=font(40), fill=WHITE)
    d.text((310, 99), "АВТОМОБІЛІ ПРОСТИМИ СЛОВАМИ", font=font(24, False), fill=(220, 220, 220))

    if scene.get("end"):
        d.rectangle([0, 470, W, 900], fill=(14, 14, 14, 200))
        center_text(d, 560, "GT TIRES", font(150), WHITE)
        d.rectangle([340, 740, 740, 752], fill=RED)
        center_text(d, 790, scene["sub"].upper(), font(52), WHITE)
    else:
        # marking strip
        f = font(96)
        widths = [d.textlength(p, font=f) for p in marking]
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
        # label + sub on a dark panel
        lf = font(78)
        while d.textlength(scene["label"], font=lf) > W - 160:
            lf = font(lf.size - 4)
        sf = font(54, False)
        pw = max(d.textlength(scene["label"], font=lf), d.textlength(scene["sub"], font=sf)) + 90
        d.rounded_rectangle([(W - pw) / 2, 405, (W + pw) / 2, 625], radius=22, fill=(14, 14, 14, 190))
        d.rectangle([(W - pw) / 2, 405, (W - pw) / 2 + 10, 625], fill=RED)
        center_text(d, 430, scene["label"], lf, WHITE)
        center_text(d, 535, scene["sub"], font(54, False), (235, 235, 235))

    # progress bar
    d.rectangle([60, 1846, W - 60, 1852], fill=(255, 255, 255, 70))
    d.rectangle([60, 1846, 60 + int((W - 120) * (idx + 1) / total), 1852], fill=RED)
    img.save(target)


# ---------- scene video ----------

def scene_clip(media, ovl, seconds, idx, target):
    frames = max(1, round(seconds * FPS))
    zin = idx % 2 == 0
    if media is None:
        src = ["-f", "lavfi", "-i", f"color=c=0x0E0E0E:s={W}x{H}:r={FPS}"]
        base = "[0:v]format=rgba"
    elif media["kind"] == "photo":
        step = 0.12 / frames
        z = f"min(1+{step:.6f}*on,1.12)" if zin else f"max(1.12-{step:.6f}*on,1.0)"
        src = ["-loop", "1", "-i", media["path"]]
        base = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W*2}:{H*2},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={W}x{H}:fps={FPS},format=rgba")
    else:
        src = ["-stream_loop", "-1", "-i", media["path"]]
        base = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{H},fps={FPS},format=rgba")
    fades = ""
    if idx == 0:
        fades = ",fade=t=in:st=0:d=0.3"
    vf = (f"{base},eq=contrast=1.06:saturation=1.08[b];[b][1:v]overlay=0:0{fades},format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", *src, "-i", str(ovl),
         "-filter_complex", vf, "-frames:v", str(frames), "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
         str(target)])


# ---------- main ----------

def build(video):
    TEMP.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    scenes = video["scenes"]
    n = len(scenes)

    # 1) voice per scene, shift word timings onto one timeline
    all_events, audio_parts, durs, cursor = [], [], [], 0.0
    for i, s in enumerate(scenes):
        mp3 = TEMP / f"voice-{i}.mp3"
        events = tts(s["say"], video["voice"], mp3)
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
         "-af", "loudnorm=I=-15:TP=-1.5:LRA=9", "-ar", "44100", str(voice)])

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
    ass.write_text(text.replace(
        ",2,40,40,330,1", ",2,50,50,250,1").replace(
        "&H80000000,-1", "&HA0000000,-1"), encoding="utf-8")

    # 3) media + overlay + scene clips
    used, sources, clips = set(), [], []
    for i, s in enumerate(scenes):
        media = pick_media(s, i, key, used)
        ovl = TEMP / f"ovl-{i}.png"
        overlay(s, video["marking"], i, n, ovl)
        clip = TEMP / f"scene-{i}.mp4"
        scene_clip(media, ovl, durs[i], i, clip)
        clips.append(clip)
        sources.append({k: media[k] for k in ("kind", "page_url", "author", "license", "query", "tags")}
                       if media else {"kind": "none"})
    vlist = TEMP / "video.txt"
    vlist.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
    silent = TEMP / "video.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(vlist),
         "-c", "copy", str(silent)])

    # 4) music + mix + burn captions
    music = TEMP / "music.wav"
    make_music(total, music)
    out = OUTPUT / f"tiktok-gt-tires-{video['id']}.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-i", str(music),
         "-filter_complex",
         f"[0:v]ass='{ff_path(ass)}',fade=t=out:st={total-0.5:.2f}:d=0.5[v];"
         "[2:a]volume=0.10[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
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
    wanted = os.environ.get("GT_VIDEO", "").strip()
    for v in videos:
        if not wanted or v["id"] == wanted:
            build(v)
            if not wanted:
                break


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
