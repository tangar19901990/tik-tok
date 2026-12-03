import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "GT-AI-Content-Factory/1.1 (automated short-video visual research)"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SEARCHES = {
    "agent": [
        ("robot artificial intelligence", "ШІ-АГЕНТИ"),
        ("computer data center server", "АВТОМАТИЗАЦІЯ"),
        ("robotics laboratory", "ЯК ЦЕ ПРАЦЮЄ"),
        ("artificial intelligence computer", "ЩО ЦЕ ЗМІНЮЄ"),
    ],
    "models": [
        ("artificial intelligence computer", "НОВА МОДЕЛЬ ШІ"),
        ("neural network visualization", "НЕЙРОМЕРЕЖА"),
        ("computer server data center", "ОБЧИСЛЕННЯ"),
        ("scientist computer laboratory", "ДОСЛІДЖЕННЯ"),
    ],
    "video": [
        ("digital video camera production", "ГЕНЕРАЦІЯ ВІДЕО"),
        ("computer generated imagery", "ЦИФРОВІ СВІТИ"),
        ("motion capture studio", "РУХ І АНІМАЦІЯ"),
        ("artificial intelligence image generation", "ТВОРЧІ МОЖЛИВОСТІ"),
    ],
    "security": [
        ("cybersecurity computer security", "ЦИФРОВА БЕЗПЕКА"),
        ("computer server data center", "ЗАХИСТ ДАНИХ"),
        ("computer network cables", "МЕРЕЖЕВА ІНФРАСТРУКТУРА"),
        ("biometric security authentication", "ПЕРЕВІРКА ДОСТУПУ"),
    ],
    "robotics": [
        ("industrial robot arm", "РОБОТИ ВЖЕ ПРАЦЮЮТЬ"),
        ("humanoid robot", "ГУМАНОЇДНІ РОБОТИ"),
        ("robotics laboratory", "РОЗРОБКА"),
        ("autonomous vehicle technology", "АВТОНОМНІ СИСТЕМИ"),
    ],
    "chips": [
        ("semiconductor microchip", "НОВІ ЧИПИ"),
        ("semiconductor wafer", "ВИРОБНИЦТВО"),
        ("computer processor", "ОБЧИСЛЮВАЛЬНА ПОТУЖНІСТЬ"),
        ("data center server", "ІНФРАСТРУКТУРА ШІ"),
    ],
    "research": [
        ("artificial intelligence research laboratory", "ДОСЛІДЖЕННЯ ШІ"),
        ("scientist computer laboratory", "НАУКОВЦІ"),
        ("neural network computer", "НЕЙРОМЕРЕЖІ"),
        ("computer data visualization", "РЕЗУЛЬТАТИ"),
    ],
    "general": [
        ("artificial intelligence computer technology", "ШТУЧНИЙ ІНТЕЛЕКТ"),
        ("robot artificial intelligence", "РОБОТИ"),
        ("computer data center", "ТЕХНОЛОГІЧНА ІНФРАСТРУКТУРА"),
        ("digital technology laboratory", "НОВІ РІШЕННЯ"),
    ],
}

def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def commons_search(query):
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": 8,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1200,
        "format": "json",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=25) as response:
        data = json.loads(response.read().decode("utf-8"))
    pages = list(data.get("query", {}).get("pages", {}).values())
    pages.sort(key=lambda p: p.get("index", 9999))
    results = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        image_url = info.get("thumburl") or info.get("url")
        mime = info.get("mime", "")
        # Some Commons search responses omit MIME; accept known image extensions.
        image_path = urllib.parse.urlparse(image_url or "").path.lower()
        known_image = image_path.endswith((".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"))
        if not image_url or (mime and not mime.startswith("image/")) or (not mime and not known_image):
            continue
        meta = info.get("extmetadata", {})
        license_name = meta.get("LicenseShortName", {}).get("value", "License details")
        artist = meta.get("Artist", {}).get("value", "Unknown author")
        artist = re.sub(r"<[^>]+>", "", artist)
        results.append({
            "title": page.get("title", ""),
            "url": image_url,
            "page_url": info.get("descriptionurl", ""),
            "license": re.sub(r"<[^>]+>", "", license_name),
            "artist": clean_text(artist)[:220],
        })
    return results

def download_image(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()
    if len(data) < 12000:
        raise ValueError("Image file is unexpectedly small")
    target.write_bytes(data)

def build_visual_video(duration, target, title, research, temp_dir):
    category = (research or {}).get("category", "general")
    searches = SEARCHES.get(category, SEARCHES["general"])
    image_dir = Path(temp_dir) / "visuals"
    image_dir.mkdir(parents=True, exist_ok=True)
    selected = []
    seen = set()

    for query, label in searches:
        try:
            candidates = commons_search(query)
        except Exception as exc:
            print(f"Wikimedia search unavailable for '{query}': {exc}")
            continue
        for candidate in candidates:
            if candidate["page_url"] in seen:
                continue
            seen.add(candidate["page_url"])
            path = image_dir / f"scene-{len(selected)+1}.jpg"
            try:
                download_image(candidate["url"], path)
            except Exception as exc:
                print(f"Image download skipped: {exc}")
                continue
            candidate["local_path"] = str(path)
            candidate["scene_label"] = label
            selected.append(candidate)
            break
        if len(selected) >= 4:
            break

    if not selected:
        raise RuntimeError("No usable Wikimedia Commons images were found; refusing to render another static AI title card.")

    segment = duration / len(selected)
    clip_paths = []
    for index, item in enumerate(selected):
        clip = image_dir / f"clip-{index+1}.mp4"
        caption_file = image_dir / f"caption-{index+1}.txt"
        caption_file.write_text(item["scene_label"], encoding="utf-8")
        caption_path = str(caption_file.resolve()).replace("\\", "/").replace(":", "\\:")
        frames = max(1, round(segment * 30))
        fade_out_start = max(0, segment - 0.28)
        filters = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "zoompan=z='min(zoom+0.0011,1.13)':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            "d=1:s=1080x1920:fps=30,"
            "drawbox=x=0:y=0:w=1080:h=210:color=0x070D1C@0.64:t=fill,"
            f"drawtext=fontfile={FONT}:textfile='{caption_path}':"
            "fontsize=48:fontcolor=white:x=(w-text_w)/2:y=78:"
            "shadowcolor=black:shadowx=2:shadowy=2,"
            "drawbox=x=65:y=1800:w=950:h=5:color=0xF5C518@0.9:t=fill,"
            "fade=t=in:st=0:d=0.22,"
            f"fade=t=out:st={fade_out_start:.3f}:d=0.28,"
            "format=yuv420p"
        )
        command = [
            "ffmpeg", "-y", "-loop", "1", "-framerate", "30",
            "-i", item["local_path"], "-t", f"{segment:.3f}",
            "-vf", filters, "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            str(clip),
        ]
        subprocess.run(command, check=True)
        clip_paths.append(clip)

    concat_file = image_dir / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{path.as_posix()}'\n" for path in clip_paths),
        encoding="utf-8"
    )
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", str(target)
    ], check=True)

    return [{
        "title": item["title"],
        "page_url": item["page_url"],
        "license": item["license"],
        "artist": item["artist"],
        "scene_label": item["scene_label"],
    } for item in selected]
