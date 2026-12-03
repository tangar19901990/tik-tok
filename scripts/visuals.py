import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.pexels.com/videos/search"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SEARCHES = {
    "agent": [
        ("humanoid robot technology", "ШІ-АГЕНТИ"),
        ("data center server room", "АВТОМАТИЗАЦІЯ"),
        ("robotics laboratory", "ЯК ЦЕ ПРАЦЮЄ"),
        ("artificial intelligence computer", "ЩО ЦЕ ЗМІНЮЄ"),
    ],
    "models": [
        ("artificial intelligence technology", "НОВА МОДЕЛЬ ШІ"),
        ("computer neural network", "НЕЙРОМЕРЕЖА"),
        ("data center server room", "ОБЧИСЛЕННЯ"),
        ("scientist computer laboratory", "ДОСЛІДЖЕННЯ"),
    ],
    "video": [
        ("cinematic video production camera", "ГЕНЕРАЦІЯ ВІДЕО"),
        ("virtual reality technology", "ЦИФРОВІ СВІТИ"),
        ("motion capture studio", "РУХ І АНІМАЦІЯ"),
        ("digital art technology", "ТВОРЧІ МОЖЛИВОСТІ"),
    ],
    "security": [
        ("cybersecurity computer server", "ЦИФРОВА БЕЗПЕКА"),
        ("data center server room", "ЗАХИСТ ДАНИХ"),
        ("computer network technology", "МЕРЕЖЕВА ІНФРАСТРУКТУРА"),
        ("biometric security technology", "ПЕРЕВІРКА ДОСТУПУ"),
    ],
    "robotics": [
        ("industrial robot arm factory", "РОБОТИ ВЖЕ ПРАЦЮЮТЬ"),
        ("humanoid robot technology", "ГУМАНОЇДНІ РОБОТИ"),
        ("robotics research laboratory", "РОЗРОБКА"),
        ("autonomous vehicle technology", "АВТОНОМНІ СИСТЕМИ"),
    ],
    "chips": [
        ("semiconductor chip manufacturing", "НОВІ ЧИПИ"),
        ("microchip processor macro", "МІКРОСХЕМИ"),
        ("computer processor technology", "ОБЧИСЛЮВАЛЬНА ПОТУЖНІСТЬ"),
        ("data center server room", "ІНФРАСТРУКТУРА ШІ"),
    ],
    "research": [
        ("artificial intelligence research laboratory", "ДОСЛІДЖЕННЯ ШІ"),
        ("scientist computer laboratory", "НАУКОВЦІ"),
        ("computer neural network technology", "НЕЙРОМЕРЕЖІ"),
        ("data visualization technology", "РЕЗУЛЬТАТИ"),
    ],
    "general": [
        ("artificial intelligence technology", "ШТУЧНИЙ ІНТЕЛЕКТ"),
        ("robot technology cinematic", "РОБОТИ"),
        ("data center server room", "ТЕХНОЛОГІЧНА ІНФРАСТРУКТУРА"),
        ("digital technology laboratory", "НОВІ РІШЕННЯ"),
    ],
}


def clean_text(value):
    return re.sub(r"\\s+", " ", str(value or "")).strip()


def pexels_search(query, api_key):
    params = urllib.parse.urlencode({"query": query, "per_page": 15})
    request = urllib.request.Request(
        API + "?" + params,
        headers={"Authorization": api_key, "User-Agent": "GT-AI-Content-Factory/2.0"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    videos = []
    for video in data.get("videos", []):
        files = [
            f for f in video.get("video_files", [])
            if f.get("link") and f.get("width", 0) >= 720 and f.get("height", 0) >= 720
        ]
        if not files:
            continue
        # Prefer the highest-resolution MP4 rendition without selecting huge originals.
        mp4s = [f for f in files if f.get("file_type") == "video/mp4"] or files
        chosen = sorted(mp4s, key=lambda f: (f.get("width", 0) * f.get("height", 0), f.get("width", 0)))[-1]
        videos.append({
            "id": video.get("id"),
            "url": chosen["link"],
            "page_url": video.get("url", ""),
            "photographer": video.get("user", {}).get("name", "Pexels contributor"),
            "duration": video.get("duration", 0),
            "width": chosen.get("width", 0),
            "height": chosen.get("height", 0),
        })
    return videos


def download_video(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": "GT-AI-Content-Factory/2.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    if len(data) < 100_000:
        raise ValueError("Stock video file is unexpectedly small")
    target.write_bytes(data)


def build_visual_video(duration, target, title, research, temp_dir):
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Missing PEXELS_API_KEY. Add a free Pexels API key as the GitHub Actions secret PEXELS_API_KEY."
        )

    category = (research or {}).get("category", "general")
    searches = SEARCHES.get(category, SEARCHES["general"])
    media_dir = Path(temp_dir) / "stock-video"
    media_dir.mkdir(parents=True, exist_ok=True)
    selected = []
    seen = set()

    for query, label in searches:
        try:
            candidates = pexels_search(query, api_key)
        except Exception as exc:
            print(f"Pexels search unavailable for '{query}': {exc}")
            continue
        # Prefer clips long enough for a scene and avoid duplicate source clips.
        candidates.sort(key=lambda v: (v["duration"] >= 5, v["width"] * v["height"]), reverse=True)
        for candidate in candidates:
            if candidate["id"] in seen:
                continue
            seen.add(candidate["id"])
            path = media_dir / f"source-{len(selected)+1}.mp4"
            try:
                download_video(candidate["url"], path)
            except Exception as exc:
                print(f"Stock video download skipped: {exc}")
                continue
            candidate["local_path"] = str(path)
            candidate["scene_label"] = label
            candidate["search_query"] = query
            selected.append(candidate)
            break
        if len(selected) >= 4:
            break

    if not selected:
        raise RuntimeError("Pexels returned no usable stock videos. No static placeholder will be generated.")

    segment = duration / len(selected)
    clip_paths = []
    for index, item in enumerate(selected):
        clip = media_dir / f"scene-{index+1}.mp4"
        caption_file = media_dir / f"caption-{index+1}.txt"
        caption_file.write_text(item["scene_label"], encoding="utf-8")
        caption_path = str(caption_file.resolve()).replace("\\\\", "/").replace(":", "\\:")
        frames = max(1, round(segment * 30))
        fade_out_start = max(0, segment - 0.28)
        filters = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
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
        command = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", item["local_path"],
            "-t", f"{segment:.3f}", "-vf", filters, "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", str(clip),
        ]
        subprocess.run(command, check=True)
        clip_paths.append(clip)

    concat_file = media_dir / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{path.as_posix()}'\\n" for path in clip_paths),
        encoding="utf-8",
    )
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", str(target),
    ], check=True)

    return [{
        "provider": "Pexels",
        "video_id": item["id"],
        "page_url": item["page_url"],
        "photographer": item["photographer"],
        "search_query": item["search_query"],
        "scene_label": item["scene_label"],
        "source_resolution": f'{item["width"]}x{item["height"]}',
    } for item in selected]
