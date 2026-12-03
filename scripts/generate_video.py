import json
import os
import random
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import edge_tts
import requests

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
TEMP = ROOT / "temp"
VOICE = "uk-UA-PolinaNeural"
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()


def run(command):
    subprocess.run(command, check=True)


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip()


def choose_topic():
    topics = json.loads((ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
    # Rotate predictably by date so reruns on the same day use the same topic.
    index = date.today().toordinal() % len(topics)
    return topics[index]


def make_script(topic):
    parts = [topic["hook"], *topic["points"], topic["ending"]]
    return " ".join(clean_text(part) for part in parts)


def fetch_pexels_video(query):
    if not PEXELS_API_KEY:
        raise RuntimeError(
            "Missing PEXELS_API_KEY. Add it in GitHub: Settings > Secrets and variables > Actions."
        )
    response = requests.get(
        "https://api.pexels.com/videos/search",
        headers={"Authorization": PEXELS_API_KEY},
        params={"query": query, "orientation": "portrait", "per_page": 12},
        timeout=30,
    )
    response.raise_for_status()
    videos = response.json().get("videos", [])
    if not videos:
        raise RuntimeError(f"No Pexels videos found for query: {query}")

    candidates = []
    for video in videos:
        for item in video.get("video_files", []):
            link = item.get("link")
            width = item.get("width") or 0
            height = item.get("height") or 0
            if link and width >= 540 and height >= 800:
                candidates.append((height >= width, width * height, link))
    if not candidates:
        raise RuntimeError("Pexels returned videos, but no usable video file was found.")
    candidates.sort(reverse=True)
    url = candidates[0][2]
    target = TEMP / "background.mp4"
    with requests.get(url, stream=True, timeout=60) as download:
        download.raise_for_status()
        with target.open("wb") as handle:
            for chunk in download.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
    return target


def create_voice(text, target):
    async def save():
        communicate = edge_tts.Communicate(text, VOICE, rate="+4%", volume="+0%")
        await communicate.save(str(target))

    import asyncio
    asyncio.run(save())


def get_duration(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path)
        ],
        check=True, capture_output=True, text=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def make_subtitles(text, duration, target):
    words = clean_text(text).split()
    chunks = [" ".join(words[i:i + 5]) for i in range(0, len(words), 5)]
    # Allocate subtitle time by word count for a readable pace.
    weights = [max(len(chunk.split()), 1) for chunk in chunks]
    total = sum(weights)
    cursor = 0.0
    lines = []
    for index, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        start = cursor
        end = duration if index == len(chunks) else cursor + duration * weight / total
        def stamp(seconds):
            millis = int(seconds * 1000)
            hours, millis = divmod(millis, 3_600_000)
            minutes, millis = divmod(millis, 60_000)
            secs, millis = divmod(millis, 1000)
            return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"
        lines.extend([str(index), f"{stamp(start)} --> {stamp(end)}", chunk, ""])
        cursor = end
    target.write_text("\n".join(lines), encoding="utf-8")


def main():
    OUTPUT.mkdir(exist_ok=True)
    TEMP.mkdir(exist_ok=True)
    topic = choose_topic()
    script = make_script(topic)
    print(f"Selected topic: {topic['title']}")

    background = fetch_pexels_video(topic["query"])
    audio = TEMP / "voice.mp3"
    subtitles = TEMP / "captions.srt"
    create_voice(script, audio)
    duration = get_duration(audio)
    make_subtitles(script, duration, subtitles)

    output_file = OUTPUT / f"tiktok-{date.today().isoformat()}.mp4"
    subtitle_path = str(subtitles.resolve()).replace("\\", "/").replace(":", "\\:")
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        f"subtitles='{subtitle_path}':force_style='FontName=DejaVu Sans,"
        "FontSize=19,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
        "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=230'"
    )
    run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(background),
        "-i", str(audio), "-t", f"{duration:.2f}",
        "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-shortest", "-movflags", "+faststart", str(output_file),
    ])

    metadata = {
        "date": date.today().isoformat(),
        "title": topic["title"],
        "script": script,
        "voice": VOICE,
        "video": output_file.name,
    }
    (OUTPUT / f"tiktok-{date.today().isoformat()}.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Created: {output_file}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
