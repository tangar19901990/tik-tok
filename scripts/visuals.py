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
        if max(w, h) >= 1280 and 0 < v.get("size", 0) <= 25_000_000:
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


def candidate_relevance(candidate, terms, query):
    """Score footage against story terms and the exact search query."""
    filename = urllib.parse.unquote(candidate.get("title", "")).lower()
    filename_words = set(re.findall(r"[a-z]{3,}", filename))
    if filename_words & BLOCK_TAGS:
        return 0
    query_words = set(re.findall(r"[a-z]{3,}", (query or "").lower()))
    matches = (filename_words & terms) | (filename_words & query_words)
    return len(matches) + (2 if query and query.lower() in filename else 0)


SCENE_SECONDS = 1.5
EXTRA_SEARCHES = [
    ("artificial intelligence technology", "ШТУЧНИЙ ІНТЕЛЕКТ"),
    ("futuristic technology", "ТЕХНОЛОГІЇ МАЙБУТНЬОГО"),
    ("programmer coding computer", "КОД І ДАНІ"),
    ("digital network abstract", "ЦИФРОВА МЕРЕЖА"),
    ("robot technology", "РОБОТИ"),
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


def build_visual_video(duration, target, title, research, temp_dir, script_parts=None):
    """Create a story-led montage: each script beat gets its own search query."""
    from scene_planner import build_scene_plan

    category = (research or {}).get("category", "general")
    plan = build_scene_plan(title, script_parts or [title], research)
    media_dir = Path(temp_dir) / "commons-video"
    media_dir.mkdir(parents=True, exist_ok=True)
    # Generic words must not make unrelated footage look relevant.
    relevance_terms = topic_terms(title, research, category) | GENERIC_TERMS
    selected = []
    seen = set()
    query_cache = {}

    for scene in plan:
        query = scene["search_query"]
        if query not in query_cache:
            candidates = []
            for search in (pixabay_search, commons_search):
                try:
                    candidates.extend(search(query))
                except Exception as exc:
                    print(f"{search.__name__} unavailable for '{query}': {exc}")
            query_cache[query] = candidates

        ranked = sorted(
            query_cache[query],
            key=lambda item: candidate_relevance(item, relevance_terms, query),
            reverse=True,
        )
        chosen = None
        for candidate in ranked:
            identity = candidate.get("page_url") or candidate.get("url")
            if not identity or identity in seen:
                continue
            relevance = candidate_relevance(candidate, relevance_terms, query)
            if relevance < 1:
                continue
            suffix = Path(urllib.parse.urlparse(candidate["url"]).path).suffix or ".video"
            path = media_dir / f"source-{len(selected)+1}{suffix}"
            try:
                download_video(candidate["url"], path)
                clip_length = video_duration(path)
                if clip_length < 3:
                    raise ValueError("Video is shorter than 3 seconds")
            except Exception as exc:
                print(f"Scene {scene['index']} candidate skipped: {exc}")
                path.unlink(missing_ok=True)
                continue

            candidate["local_path"] = str(path)
            candidate["provider"] = candidate.get("provider", "Wikimedia Commons")
            candidate["scene_label"] = scene["scene_label"]
            candidate["search_query"] = query
            candidate["script_text"] = scene["script_text"]
            candidate["duration"] = clip_length
            candidate["relevance_score"] = relevance
            chosen = candidate
            seen.add(identity)
            break

        if chosen:
            selected.append(chosen)
            print(f"Scene {scene['index']}: {query} -> {chosen['title']} (score {chosen['relevance_score']})")
        else:
            print(f"Scene {scene['index']}: no suitable free footage for '{query}'")

    if len(selected) < 3:
        raise RuntimeError(
            f"Only {len(selected)} distinct relevant free clips were found for "
            f"{len(plan)} planned scenes; at least 3 are required. "
            "Switching to animated graphics instead of unrelated stock."
        )

    transition_duration = 0.14
    scene_count = max(4, int((duration - transition_duration) / SCENE_SECONDS) + 1)
    scene_duration = SCENE_SECONDS + transition_duration
    frames = max(1, round(scene_duration * 30))
    scene_duration = frames / 30
    step = 0.18 / frames
    clip_paths = []

    framings = ((0.5, 0.5), (0.22, 0.40), (0.78, 0.60), (0.5, 0.22))
    for index in range(scene_count):
        item = selected[index % len(selected)]
        fx, fy = framings[(index // len(selected)) % len(framings)]
        clip = media_dir / f"scene-{index+1}.mp4"
        caption_file = media_dir / f"caption-{index+1}.txt"
        caption_file.write_text(item["scene_label"], encoding="utf-8")
        caption_path = ff_path(caption_file)
        zoom = (
            f"min(1+{step:.6f}*on,1.18)" if index % 2 == 0
            else f"max(1.18-{step:.6f}*on,1.0)"
        )
        fades = ""
        if index == scene_count - 1:
            fades += f"fade=t=out:st={max(0, scene_duration - 0.35):.3f}:d=0.35,"
        filters = (
            "scale=1620:2880:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop=1620:2880:x='(iw-1620)*{fx}':y='(ih-2880)*{fy}',fps=30,"
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,"
            "eq=saturation=1.10:contrast=1.04,"
            "drawbox=x=0:y=250:w=1080:h=140:color=0x070D1C@0.55:t=fill,"
            f"drawtext=fontfile={FONT}:textfile='{caption_path}':"
            "fontsize=52:fontcolor=white:x=(w-text_w)/2:y=300:"
            "shadowcolor=black:shadowx=2:shadowy=2,"
            "drawbox=x=65:y=1380:w=950:h=10:color=0xFFFFFF@0.25:t=fill,"
            f"drawbox=x=65:y=1380:w={round(950 * (index + 1) / scene_count)}:h=10:"
            "color=0xF5C518@0.95:t=fill,"
            f"{fades}format=yuv420p"
        )
        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", item["local_path"],
            "-t", f"{scene_duration:.3f}", "-vf", filters, "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", str(clip),
        ], check=True)
        clip_paths.append(clip)

    # Smooth transitions replace abrupt cuts while preserving the exact target runtime.
    ffmpeg_inputs = []
    for clip in clip_paths:
        ffmpeg_inputs.extend(["-i", str(clip)])
    transitions = ("fade", "wipeleft", "slideleft")
    filters = []
    previous = "[0:v]"
    for index in range(1, scene_count):
        output = f"[v{index}]"
        transition = transitions[(index - 1) % len(transitions)]
        offset = index * (scene_duration - transition_duration)
        filters.append(
            f"{previous}[{index}:v]xfade=transition={transition}:"
            f"duration={transition_duration:.2f}:offset={offset:.3f}{output}"
        )
        previous = output
    subprocess.run([
        "ffmpeg", "-y", *ffmpeg_inputs,
        "-filter_complex", ";".join(filters),
        "-map", previous, "-an", "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(target),
    ], check=True)

    return [{
        "provider": item["provider"],
        "source_title": item["title"],
        "page_url": item["page_url"],
        "author": item["artist"],
        "license": item["license"],
        "license_url": item["license_url"],
        "search_query": item["search_query"],
        "scene_label": item["scene_label"],
        "script_text": item["script_text"],
        "relevance_score": item["relevance_score"],
    } for item in selected]
