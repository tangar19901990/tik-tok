import json
import os
import random
import re
import subprocess
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from ffmpeg_paths import ff_path

API = "https://commons.wikimedia.org/w/api.php"
PIXABAY_API = "https://pixabay.com/api/videos/"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SEARCHES = {
    "agent": [
        ("robot artificial intelligence", "ШІ-АГЕНТИ"),
        ("data center server", "АВТОМАТИЗАЦІЯ"),
        ("robotics laboratory", "РОБОТОТЕХНІКА"),
        ("computer technology", "НОВІ МОЖЛИВОСТІ"),
    ],
    "models": [
        ("artificial intelligence computer", "НОВА МОДЕЛЬ ШІ"),
        ("neural network computer", "НЕЙРОМЕРЕЖА"),
        ("data center server", "ОБЧИСЛЕННЯ"),
        ("science laboratory computer", "ДОСЛІДЖЕННЯ"),
    ],
    "video": [
        ("video production camera", "ГЕНЕРАЦІЯ ВІДЕО"),
        ("virtual reality technology", "ЦИФРОВІ СВІТИ"),
        ("motion capture", "РУХ І АНІМАЦІЯ"),
        ("digital technology", "ТВОРЧІ МОЖЛИВОСТІ"),
    ],
    "security": [
        ("cyber security computer", "ЦИФРОВА БЕЗПЕКА"),
        ("data center server", "ЗАХИСТ ДАНИХ"),
        ("computer network", "МЕРЕЖЕВА ІНФРАСТРУКТУРА"),
        ("biometric security", "ПЕРЕВІРКА ДОСТУПУ"),
    ],
    "robotics": [
        ("industrial robot factory", "РОБОТИ ВЖЕ ПРАЦЮЮТЬ"),
        ("humanoid robot", "ГУМАНОЇДНІ РОБОТИ"),
        ("robotics research", "РОЗРОБКА"),
        ("autonomous vehicle", "АВТОНОМНІ СИСТЕМИ"),
    ],
    "chips": [
        ("semiconductor manufacturing", "НОВІ ЧИПИ"),
        ("microchip processor", "МІКРОСХЕМИ"),
        ("computer processor", "ОБЧИСЛЮВАЛЬНА ПОТУЖНІСТЬ"),
        ("data center", "ІНФРАСТРУКТУРА ШІ"),
    ],
    "research": [
        ("artificial intelligence research", "ДОСЛІДЖЕННЯ ШІ"),
        ("scientist computer laboratory", "НАУКОВЦІ"),
        ("neural network", "НЕЙРОМЕРЕЖІ"),
        ("data visualization", "РЕЗУЛЬТАТИ"),
    ],
    "general": [
        ("artificial intelligence technology", "ШТУЧНИЙ ІНТЕЛЕКТ"),
        ("robot technology", "РОБОТИ"),
    ("abstract 3d render dark", "АБСТРАКТНИЙ РЕНДЕР"),
    ("neon light abstract", "НЕОНОВІ СИСТЕМИ"),
    ("particles abstract dark", "ЦИФРОВІ ЧАСТИНКИ"),
    ("hologram interface", "ГОЛОГРАФІЧНИЙ ІНТЕРФЕЙС"),
        ("data center server", "ТЕХНОЛОГІЧНА ІНФРАСТРУКТУРА"),
        ("digital technology laboratory", "НОВІ РІШЕННЯ"),
    ],
}

VIDEO_EXTENSIONS = (".webm", ".ogv", ".ogg", ".mp4", ".mov")
VISUAL_REPORT = {"causes": {"resolution": 0, "relevance": 0, "license": 0, "download": 0, "duration": 0},
                 "unique_clips": 0, "queries": []}

RELEVANCE_TERMS = {
    "agent": {"agent", "agents", "robot", "automation", "automated"},
    "models": {"model", "models", "llm", "neural", "language", "gpt"},
    "video": {"video", "camera", "animation", "motion", "virtual", "film"},
    "security": {"security", "cyber", "hacker", "computer", "network", "biometric"},
    "robotics": {"robot", "robotics", "humanoid", "industrial", "autonomous"},
    "chips": {"chip", "microchip", "semiconductor", "processor", "silicon"},
    "research": {"research", "scientist", "laboratory", "science", "computer"},
    "general": {"artificial", "intelligence", "computer", "robot", "technology", "digital"},
}


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def hook_lines(value, width=12):
    lines = []
    for word in clean_text(value).split():
        if not lines or len(lines[-1]) + 1 + len(word) > width:
            lines.append(word)
        else:
            lines[-1] += " " + word
    return lines[:3]


def commons_search(query):
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrlimit": 20,
        "gsrsearch": f"filetype:video {query}",
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
    }
    request = urllib.request.Request(
        API + "?" + urllib.parse.urlencode(params),
        headers={"User-Agent": "GT-AI-Content-Factory/2.1 (video research)"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    results = []
    for page in data.get("query", {}).get("pages", {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("url", "")
        if not url.lower().split("?")[0].endswith(VIDEO_EXTENSIONS):
            continue
        if info.get("height", 0) < 720:
            VISUAL_REPORT["causes"]["resolution"] += 1
            continue
        meta = info.get("extmetadata", {})
        license_name = clean_text(meta.get("LicenseShortName", {}).get("value", ""))
        license_url = clean_text(meta.get("LicenseUrl", {}).get("value", ""))
        license_upper = license_name.upper()
        allowed = (
            license_upper.startswith("CC0")
            or "PUBLIC DOMAIN" in license_upper
            or (
                license_upper.startswith("CC BY")
                and "NC" not in license_upper
                and "ND" not in license_upper
            )
        )
        if not allowed:
            VISUAL_REPORT["causes"]["license"] += 1
            continue
        results.append({
            "title": page.get("title", ""),
            "url": url,
            "page_url": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(page.get("title", "").replace(" ", "_")),
            "artist": clean_text(meta.get("Artist", {}).get("value", "Author not listed")),
            "license": license_name,
            "license_url": license_url,
            "width": info.get("width", 0),
            "height": info.get("height", 0),
        })
    return results


def _pick_variant(videos):
    """Pick the best Pixabay rendition: HD enough, not huge."""
    choices = []
    for name in ("large", "medium", "small"):
        v = (videos or {}).get(name) or {}
        if not v.get("url") or not (0 < v.get("size", 0) <= 80_000_000):
            continue
        h = v.get("height", 0)
        if h >= 1080:
            tier = 0 if h >= 1920 else 1
        elif h >= 720:
            tier = 2
        else:
            continue
        choices.append((tier, -h, v))
    return min(choices, key=lambda x: (x[0], x[1]))[2] if choices else None


def pixabay_search(query):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    params = {
        "key": key,
        "q": query[:100],
        "video_type": "all",
        "per_page": 100,
        "safesearch": "true",
        "order": "latest",
    }
    request = urllib.request.Request(
        PIXABAY_API + "?" + urllib.parse.urlencode(params),
        headers={"User-Agent": "GT-AI-Content-Factory/2.2 (video research)"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    results = []
    for hit in data.get("hits", []):
        variant = _pick_variant(hit.get("videos"))
        if not variant:
            VISUAL_REPORT["causes"]["resolution"] += 1
            continue
        if hit.get("duration", 0) < 3:
            VISUAL_REPORT["causes"]["duration"] += 1
            continue
        results.append({
            "provider": "Pixabay",
            "title": clean_text(hit.get("tags", "")),
            "url": variant["url"],
            "page_url": hit.get("pageURL", ""),
            "artist": clean_text(hit.get("user", "")) or "Author not listed",
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license-summary/",
            "vertical": variant.get("height", 0) > variant.get("width", 0),
            "width": variant.get("width", 0),
            "height": variant.get("height", 0),
        })
    # vertical clips first; order inside each group changes daily so videos differ
    rng = random.Random(f"{date.today().toordinal()}-{query}")
    vertical = [c for c in results if c["vertical"]]
    other = [c for c in results if not c["vertical"]]
    rng.shuffle(vertical)
    rng.shuffle(other)
    return vertical + other


def download_video(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": "GT-AI-Content-Factory/2.1"})
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read()
    if len(data) < 100_000:
        raise ValueError("Video file is unexpectedly small")
    target.write_bytes(data)


def video_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def topic_terms(title, research, category):
    text = " ".join([
        title or "",
        (research or {}).get("source_title_original", ""),
        (research or {}).get("source_summary_original", ""),
    ]).lower()
    words = set(re.findall(r"[a-z]{4,}", text))
    stop = {"this", "that", "with", "from", "have", "will", "your", "about",
            "after", "into", "over", "what", "when", "where", "their", "they",
            "company", "announces", "launches", "introduces", "update"}
    words -= stop
    return words | RELEVANCE_TERMS.get(category, RELEVANCE_TERMS["general"])


ABSTRACT_TERMS = {"abstract", "neon", "particles", "render", "background", "hologram",
                  "animation", "motion", "graphics", "digital", "futuristic"}


def candidate_relevance(candidate, terms, query=""):
    filename = urllib.parse.unquote(candidate.get("title", "")).lower()
    filename_words = set(re.findall(r"[a-z]{3,}", filename))
    if filename_words & BLOCK_TAGS:
        return 0
    query_words = set(re.findall(r"[a-z]{3,}", (query or "").lower()))
    matched = filename_words & (terms | query_words | ABSTRACT_TERMS)
    return len(matched) + 2 * len(matched - GENERIC_TERMS)


SCENE_SECONDS = 4.5
EXTRA_SEARCHES = [
    ("artificial intelligence technology", "ШТУЧНИЙ ІНТЕЛЕКТ"),
    ("futuristic technology", "ТЕХНОЛОГІЇ МАЙБУТНЬОГО"),
    ("programmer coding computer", "КОД І ДАНІ"),
    ("digital network abstract", "ЦИФРОВА МЕРЕЖА"),
    ("robot technology", "РОБОТИ"),
    ("abstract 3d render dark", "АБСТРАКТНИЙ РЕНДЕР"),
    ("neon light abstract", "НЕОНОВІ СИСТЕМИ"),
    ("particles abstract dark", "ЦИФРОВІ ЧАСТИНКИ"),
    ("hologram interface", "ГОЛОГРАФІЧНИЙ ІНТЕРФЕЙС"),
]
GENERIC_TERMS = {
    "artificial", "intelligence", "computer", "robot", "technology", "digital",
    "data", "code", "coding", "programming", "network", "futuristic", "cyber",
    "server",
}
BLOCK_TAGS = {
    "medicine", "medical", "doctor", "doctors", "hospital", "patient", "nurse",
    "surgery", "dentist", "food", "cooking", "restaurant", "wedding", "baby",
    "fashion", "beach", "party", "dating", "yoga", "fitness", "military",
    "weapon", "gun", "war", "soldier", "politics", "election",
}


def make_brand_beat(target, duration, index, label, hook=""):
    text_file = target.with_suffix(".txt")
    hook_file = target.with_name("hook-brand.txt")
    text_file.write_text("\n".join(hook_lines(label, 18)), encoding="utf-8")
    hook_file.write_text("\n".join(hook_lines(" ".join(clean_text(hook).split()[:7]), 12)), encoding="utf-8")
    text_path, hook_path = ff_path(text_file), ff_path(hook_file)
    accent = ["0x00D9FF", "0xF5C518", "0xE01F26"][index % 3]
    after_hook = ":enable='gte(t,1.2)'" if index == 0 else ""
    filters = [
        "drawgrid=width=90:height=90:thickness=1:color=0x29476B@0.28",
        f"drawbox=x='mod(t*180+{index*91},1180)-100':y=0:w=8:h=1920:color={accent}@0.8:t=fill",
        f"drawbox=x=70:y=280:w=940:h=3:color={accent}@0.9:t=fill",
        f"drawtext=fontfile={FONT}:text='{index+1:02d}':fontsize=180:fontcolor={accent}:x=(w-text_w)/2:y=610:shadowcolor=black:shadowx=4:shadowy=4{after_hook}",
        f"drawtext=fontfile={FONT}:textfile='{text_path}':fontsize=54:fontcolor=white:line_spacing=18:x=(w-text_w)/2:y=940:box=1:boxcolor=0x070D1C@0.78:boxborderw=28{after_hook}",
        "drawbox=x=0:y='mod(t*210,2100)-180':w=1080:h=4:color=0xFFFFFF@0.35:t=fill",
    ]
    if index == 0 and hook.strip():
        filters.extend([
            f"drawbox=x=90:y=420:w=900:h=360:color=0x070D1C@0.9:t=fill:enable='between(t,0,1.2)'",
            f"drawtext=fontfile={FONT}:textfile='{hook_path}':fontsize=74:fontcolor=white:line_spacing=20:x=(w-text_w)/2:y=535:enable='between(t,0,1.2)'",
        ])
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x070D1C:s=1080x1920:r=30",
        "-t", f"{duration:.3f}", "-vf", ",".join(filters + ["noise=alls=4:allf=t+u", "format=yuv420p"]),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", str(target),
    ], check=True)


def build_visual_video(duration, target, title, research, temp_dir, hook='', points=None):
    VISUAL_REPORT["causes"] = {"resolution": 0, "relevance": 0, "license": 0, "download": 0, "duration": 0}
    VISUAL_REPORT["queries"] = []
    VISUAL_REPORT["unique_clips"] = 0
    category = (research or {}).get("category", "general")
    searches = list(SEARCHES.get(category, SEARCHES["general"]))
    known = {query for query, _ in searches}
    searches += [extra for extra in EXTRA_SEARCHES if extra[0] not in known]
    media_dir = Path(temp_dir) / "commons-video"
    media_dir.mkdir(parents=True, exist_ok=True)
    relevance_terms = topic_terms(title, research, category)
    scene_count = max(8, int((duration + 2.999) // 3))

    pools = []
    query_report = []
    rejection_counts = {"resolution": 0, "relevance": 0, "license": 0, "download": 0, "duration": 0}
    for query, label in searches:
        candidates = []
        for search in (pixabay_search, commons_search):
            if search is commons_search and len(candidates) >= 4:
                continue
            try:
                candidates += search(query)
            except Exception as exc:
                print(f"{search.__name__} unavailable for '{query}': {exc}")
        candidates.sort(key=lambda item: candidate_relevance(item, relevance_terms, query), reverse=True)
        query_report.append({"query": query, "candidates": len(candidates)})
        pools.append((query, label, iter(candidates)))

    selected = []
    seen = set()
    target_unique = scene_count
    for _round in range(3):  # round-robin: one clip per query, then again
        for query, label, candidates in pools:
            if len(selected) >= target_unique:
                break
            for candidate in candidates:
                if candidate["page_url"] in seen:
                    continue
                seen.add(candidate["page_url"])
                relevance = candidate_relevance(candidate, relevance_terms, query)
                if relevance < 1:
                    rejection_counts["relevance"] += 1
                    VISUAL_REPORT["causes"]["relevance"] += 1
                    print(f"Video rejected as unrelated: {candidate['title']}")
                    continue
                suffix = Path(urllib.parse.urlparse(candidate["url"]).path).suffix or ".video"
                path = media_dir / f"source-{len(selected)+1}{suffix}"
                try:
                    download_video(candidate["url"], path)
                    clip_length = video_duration(path)
                    if clip_length < 3:
                        rejection_counts["duration"] += 1
                        VISUAL_REPORT["causes"]["duration"] += 1
                        raise ValueError("Video is shorter than 3 seconds")
                except Exception as exc:
                    if "shorter than 3 seconds" not in str(exc):
                        rejection_counts["download"] += 1
                        VISUAL_REPORT["causes"]["download"] += 1
                    print(f"Video skipped: {exc}")
                    path.unlink(missing_ok=True)
                    continue
                candidate["local_path"] = str(path)
                candidate["scene_label"] = label
                candidate["search_query"] = query
                candidate["duration"] = clip_length
                candidate["relevance_score"] = relevance
                selected.append(candidate)
                break
        if len(selected) >= scene_count:
            break

    unique_count = len(selected)
    print(f"Visuals: {unique_count} relevant unique clips for {scene_count} scenes")
    print("Visual rejection report: " + json.dumps(rejection_counts, ensure_ascii=False))
    print("Visual query report: " + json.dumps(query_report, ensure_ascii=False))
    VISUAL_REPORT["queries"] = query_report
    VISUAL_REPORT["unique_clips"] = unique_count
    VISUAL_REPORT["degradation_tier"] = (
        "full_stock" if unique_count >= 8 else
        "stock_plus_graphics" if unique_count >= 4 else
        "graphics_with_stock_accents" if unique_count >= 1 else
        "graphics_only"
    )

    if unique_count == 0:
        raise RuntimeError("No relevant stock clips; multi-scene motion graphics fallback required")

    if unique_count < 8:
        print(f"Visual degradation tier: {unique_count} unique clips; using available clips as accents")
    segment = min(3.0, max(1.5, duration / max(scene_count, unique_count, 1)))
    scene_count = max(1, int((duration + segment - 1e-6) // segment))
    segment = duration / scene_count
    frames = max(1, round(segment * 30))
    step = 0.06 / frames
    clip_paths = []
    if unique_count >= 8 and unique_count >= scene_count:
        stock_slots = set(range(1, scene_count))
    elif unique_count:
        stock_slots = {round((i + 1) * scene_count / (unique_count + 1)) for i in range(unique_count)}
        stock_slots.discard(0)
    else:
        stock_slots = set()
    stock_index = 0
    VISUAL_REPORT["graphic_scenes"] = scene_count - len(stock_slots)
    if unique_count >= 8 and unique_count >= scene_count:
        VISUAL_REPORT["degradation_tier"] = "full_stock"
    elif unique_count >= 4:
        VISUAL_REPORT["degradation_tier"] = "stock_plus_graphics"
    elif unique_count >= 1:
        VISUAL_REPORT["degradation_tier"] = "graphics_with_stock_accents"
    else:
        VISUAL_REPORT["degradation_tier"] = "graphics_only"
    for index in range(scene_count):
        clip = media_dir / f"scene-{index+1}.mp4"
        if index not in stock_slots:
            labels = [title, *(points or (research or {}).get("points") or []), "ШІ змінює правила гри"]
            make_brand_beat(clip, segment, index, labels[index % len(labels)], hook if index == 0 else "")
            clip_paths.append(clip)
            continue

        item = selected[stock_index]
        stock_index += 1
        caption_file = media_dir / f"caption-{index+1}.txt"
        caption_file.write_text(item["scene_label"], encoding="utf-8")
        caption_path = ff_path(caption_file)
        is_landscape_or_720 = item.get("height", 1080) < 1080 or not item.get("vertical", False)
        zoom_limit = "1.06" if is_landscape_or_720 else "1.10"
        zoom = f"min(1+{step:.6f}*on,{zoom_limit})"
        fades = f"fade=t=out:st={max(0, segment - 0.4):.3f}:d=0.4," if index == scene_count - 1 else ""
        overlays = (
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,"
            "drawbox=x=0:y=0:w=1080:h=210:color=0x070D1C@0.55:t=fill,"
            f"drawtext=fontfile={FONT}:textfile='{caption_path}':fontsize=48:fontcolor=white:"
            "x=(w-text_w)/2:y=78:shadowcolor=black:shadowx=2:shadowy=2,"
            f"drawbox=x=65:y=1800:w=950:h=5:color=0xFFFFFF@0.25:t=fill,"
            f"drawbox=x=65:y=1800:w={round(950 * (index + 1) / scene_count)}:h=5:color=0xF5C518@0.95:t=fill,"
            f"{fades}format=yuv420p"
        )
        command = ["ffmpeg", "-y", "-stream_loop", "-1", "-ss", "0.00",
                   "-i", item["local_path"], "-t", f"{segment:.3f}"]
        if is_landscape_or_720:
            complex_filter = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                "gblur=sigma=25,eq=brightness=-0.08[bg];"
                "[1:v]scale=w='min(1080,iw)':h=-2[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2," + overlays + "[v]"
            )
            command += ["-i", item["local_path"], "-filter_complex", complex_filter,
                        "-map", "[v]"]
        else:
            command += ["-vf", "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920," + overlays]
        command += ["-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "22", "-pix_fmt", "yuv420p", str(clip)]
        subprocess.run(command, check=True)
        clip_paths.append(clip)

    concat_file = media_dir / "concat.txt"
    concat_file.write_text(
        "".join("file '" + path.as_posix() + "'\n" for path in clip_paths),
        encoding="utf-8",
    )
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", str(target),
    ], check=True)

    return [{
        "provider": item.get("provider", "Wikimedia Commons"),
        "source_title": item["title"],
        "page_url": item["page_url"],
        "author": item["artist"],
        "license": item["license"],
        "license_url": item["license_url"],
        "search_query": item["search_query"],
        "scene_label": item["scene_label"],
        "relevance_score": item["relevance_score"],
    } for item in selected]
