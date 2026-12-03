import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
TEMP = ROOT / "temp"
VOICE = "uk-UA-PolinaNeural"


def run(command):
    subprocess.run(command, check=True)


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip()


def choose_topic():
    research_file = OUTPUT / "trend_of_day.json"
    if research_file.exists():
        research = json.loads(research_file.read_text(encoding="utf-8"))
        if research.get("research_mode") == "rss_news":
            return {
                "title": research["title"],
                "hook": research["hook"],
                "points": research["points"],
                "ending": research["ending"],
                "research": research
            }
    topics = json.loads((ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
    index = date.today().toordinal() % len(topics)
    return topics[index]


def make_script(topic):
    return " ".join(clean_text(part) for part in [topic["hook"], *topic["points"], topic["ending"]])


def create_voice(text, target):
    async def save():
        communicate = edge_tts.Communicate(text, VOICE, rate="+4%", volume="+0%")
        await communicate.save(str(target))

    import asyncio
    asyncio.run(save())


def get_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def make_subtitles(text, duration, target):
    words = clean_text(text).split()
    chunks = [" ".join(words[i:i + 5]) for i in range(0, len(words), 5)]
    weights = [max(len(chunk.split()), 1) for chunk in chunks]
    total = sum(weights)
    cursor = 0.0
    lines = []

    def stamp(seconds):
        millis = int(seconds * 1000)
        hours, millis = divmod(millis, 3_600_000)
        minutes, millis = divmod(millis, 60_000)
        secs, millis = divmod(millis, 1000)
        return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"

    for index, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        start = cursor
        end = duration if index == len(chunks) else cursor + duration * weight / total
        lines.extend([str(index), f"{stamp(start)} --> {stamp(end)}", chunk, ""])
        cursor = end
    target.write_text("\n".join(lines), encoding="utf-8")


def make_motion_background(duration, target):
    # Original abstract motion design: no stock footage or API key required.
    filters = (
        "drawbox=x='mod(t*105,1500)-420':y=360:w=520:h=9:color=0xF5C518@0.9:t=fill,"
        "drawbox=x='mod(t*72+480,1600)-420':y=1190:w=720:h=8:color=0xE01F26@0.9:t=fill,"
        "drawbox=x=85:y=250:w=910:h=1420:color=0xFFFFFF@0.045:t=3,"
        "drawbox=x=130:y=310:w=820:h=1300:color=0xFFFFFF@0.025:t=2,"
        "noise=alls=7:allf=t+u,format=yuv420p"
    )
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        "color=c=0x101827:s=1080x1920:r=30",
        "-t", f"{duration:.2f}", "-vf", filters,
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
        str(target),
    ])


def main():
    OUTPUT.mkdir(exist_ok=True)
    TEMP.mkdir(exist_ok=True)
    topic = choose_topic()
    script = make_script(topic)
    print(f"Selected topic: {topic['title']}")

    audio = TEMP / "voice.mp3"
    subtitles = TEMP / "captions.srt"
    background = TEMP / "motion-background.mp4"
    create_voice(script, audio)
    duration = get_duration(audio)
    make_subtitles(script, duration, subtitles)
    make_motion_background(duration, background)

    output_file = OUTPUT / f"tiktok-{date.today().isoformat()}.mp4"
    subtitle_path = str(subtitles.resolve()).replace("\\", "/").replace(":", "\\:")
    vf = (
        f"subtitles='{subtitle_path}':force_style='FontName=DejaVu Sans,"
        "FontSize=19,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
        "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=230'"
    )
    run([
        "ffmpeg", "-y", "-i", str(background), "-i", str(audio),
        "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-shortest", "-movflags", "+faststart", str(output_file),
    ])

    research = topic.get("research", {})
    metadata = {
        "date": date.today().isoformat(),
        "title": topic["title"],
        "script": script,
        "voice": VOICE,
        "visual_style": "original animated abstract background",
        "video": output_file.name,
        "research_mode": research.get("research_mode", "curated_fallback"),
        "source": research.get("source"),
        "source_url": research.get("source_url"),
        "source_title_original": research.get("source_title_original"),
        "source_published": research.get("published"),
        "editor_note": research.get("editor_note", "Перевір факти перед публікацією.")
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
