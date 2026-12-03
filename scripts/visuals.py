import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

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
        ("data center server", "ТЕХНОЛОГІЧНА ІНФРАСТРУКТУРА"),
        ("digital technology laboratory", "НОВІ РІШЕННЯ"),
    ],
}

VIDEO_EXTENSIONS = (".webm", ".ogv", ".ogg", ".mp4", ".mov")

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


def commons_search(query):
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrlimit": 20,
        "gsrsearch": f"filetype:video {query}",
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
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
            continue
        results.append({
            "title": page.get("title", ""),
            "url": url,
            "page_url": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(page.get("title", "").replace(" ", "_")),
            "artist": clean_text(meta.get("Artist", {}).get("value", "Author not listed")),
            "license": license_name,
            "license_url": license_url,
        })
    return results


def _pick_variant(videos):
    """Pick the best Pixabay rendition: HD enough, not huge."""
    for name in ("large", "medium", "small"):
        v = (videos or {}).get(name) or {}
        if not v.get("url"):
            continue
        w, h = v.get("width", 0), v.get("height", 0)
        if max(w, h) >= 1280 and 0 < v.get("size", 0) <= 45_000_000:
            return v
    v = (videos or {}).get("medium") or {}
    return v if v.get("url") else None


def pixabay_search(query):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    params = {
        "key": key,
        "q": query[:100],
        "video_type": "film",
        "per_page": 20,
        "safesearch": "true",
        "order": "popular",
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
        if not variant or hit.get("duration", 0) < 3:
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
        })
    results.sort(key=lambda c: not c["vertical"])  # vertical clips first
    return results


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


def candidate_relevance(candidate, terms):
    filename = urllib.parse.unquote(candidate.get("title", "")).lower()
    filename_words = set(re.findall(r"[a-z]{3,}", filename))
    return len(filename_words & terms)


def build_visual_video(duration, target, title, research, temp_dir):
    category = (research or {}).get("category", "general")
    searches = SEARCHES.get(category, SEARCHES["general"])
    media_dir = Path(temp_dir) / "commons-video"
    media_dir.mkdir(parents=True, exist_ok=True)
    relevance_terms = topic_terms(title, research, category)
    selected = []
    seen = set()

    for query, label in searches:
        candidates = []
        for search in (pixabay_search, commons_search):
            try:
                candidates += search(query)
            except Exception as exc:
                print(f"{search.__name__} unavailable for '{query}': {exc}")
        for candidate in candidates:
            if candidate["page_url"] in seen:
                continue
            seen.add(candidate["page_url"])
            relevance = candidate_relevance(candidate, relevance_terms)
            if relevance < 1:
                print(f"Commons video rejected as unrelated: {candidate['title']}")
                continue
            path = media_dir / f"source-{len(selected)+1}{Path(urllib.parse.urlparse(candidate['url']).path).suffix or '.video'}"
            try:
                download_video(candidate["url"], path)
                clip_length = video_duration(path)
                if clip_length < 3:
                    raise ValueError("Video is shorter than 3 seconds")
            except Exception as exc:
                print(f"Commons video skipped: {exc}")
                path.unlink(missing_ok=True)
                continue
            candidate["local_path"] = str(path)
            candidate["scene_label"] = label
            candidate["search_query"] = query
            candidate["duration"] = clip_length
            candidate["relevance_score"] = relevance
            selected.append(candidate)
            break
        if len(selected) >= 4:
            break

    if not selected:
        raise RuntimeError(
            "Wikimedia Commons returned no relevant usable openly licensed videos. "
            "No static placeholder will be generated."
        )

    segment = duration / len(selected)
    clip_paths = []
    for index, item in enumerate(selected):
        clip = media_dir / f"scene-{index+1}.mp4"
        caption_file = media_dir / f"caption-{index+1}.txt"
        caption_file.write_text(item["scene_label"], encoding="utf-8")
        caption_path = str(caption_file.resolve()).replace("\\", "/").replace(":", "\\:")
        frames = max(1, round(segment * 30))
        fade_out_start = max(0, segment - 0.28)
        filters = (
            "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:1920,fps=30,"
            "drawbox=x=0:y=0:w=1080:h=210:color=0x070D1C@0.55:t=fill,"
            f"drawtext=fontfile={FONT}:textfile='{caption_path}':"
            "fontsize=48:fontcolor=white:x=(w-text_w)/2:y=78:"
            "shadowcolor=black:shadowx=2:shadowy=2,"
            "drawbox=x=65:y=1800:w=950:h=5:color=0xF5C518@0.9:t=fill,"
            "fade=t=in:st=0:d=0.22,"
            f"fade=t=out:st={fade_out_start:.3f}:d=0.28,"
            "format=yuv420p"
        )
        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", item["local_path"],
            "-t", f"{segment:.3f}", "-vf", filters, "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", str(clip),
        ], check=True)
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
