import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import edge_tts
from ffmpeg_paths import ff_path
from captions import write_ass
from music import make_music
from script_writer import apply_to_topic
from visuals import build_visual_video, VISUAL_REPORT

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
    """Save voice to target; return Edge TTS timing events (word/sentence)."""
    events = []

    async def save():
        communicate = edge_tts.Communicate(
            text, VOICE, rate="+4%", volume="+0%", boundary="WordBoundary"
        )
        with open(target, "wb") as audio_file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_file.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    events.append(chunk)

    import asyncio
    asyncio.run(save())
    kinds = sorted({e["type"] for e in events})
    print(f"TTS timing events: {len(events)} {kinds}")
    return events


def get_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def _wrap_lines(value, width=18, max_lines=3):
    words = clean_text(value).upper().split()
    lines = []
    for word in words:
        if len(word) > width:
            word = word[:width]
        if not lines or len(lines[-1]) + len(word) + 1 > width:
            lines.append(word)
        else:
            lines[-1] += " " + word
    return "\\n".join(lines[:max_lines])


def make_motion_background(duration, target, headline, hook="", points=None):
    """Render a multi-scene motion-graphics sequence; never one static shot."""
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    work = target.parent / "motion-scenes"
    work.mkdir(parents=True, exist_ok=True)
    content = [headline] + list(points or [])
    if not content:
        content = [headline]
    scene_count = max(6, int((duration + 2.999) // 3))
    segment = duration / scene_count
    accents = ["0x00D9FF", "0xF5C518", "0xE01F26"]
    clips = []
    hook_file = work / "hook.txt"
    hook_file.write_text(_wrap_lines(" ".join(clean_text(hook).split()[:7]), 18, 3), encoding="utf-8")
    for index in range(scene_count):
        scene_file = work / f"scene-text-{index}.txt"
        scene_text = content[index % len(content)]
        scene_file.write_text(_wrap_lines(scene_text, 18, 3), encoding="utf-8")
        scene_path = ff_path(scene_file)
        hook_path = ff_path(hook_file)
        accent = accents[index % len(accents)]
        clip = work / f"motion-{index:02d}.mp4"
        show_after_hook = ":enable='gte(t,1.2)'" if index == 0 else ""
        filters = [
            "drawgrid=width=90:height=90:thickness=1:color=0x29476B@0.28",
            f"drawbox=x='mod(t*190+{index*73},1180)-100':y=0:w=7:h=1920:color={accent}@0.75:t=fill",
            f"drawbox=x=70:y=260:w=940:h=3:color={accent}@0.9:t=fill",
            f"drawbox=x=70:y=1510:w=940:h=3:color={accent}@0.9:t=fill",
            f"drawtext=fontfile={font}:text='{index+1:02d}':fontsize=190:fontcolor={accent}@0.95:x=(w-text_w)/2:y=620:shadowcolor=black:shadowx=5:shadowy=5{show_after_hook}",
            f"drawtext=fontfile={font}:textfile='{scene_path}':fontsize=54:fontcolor=white:line_spacing=18:x=(w-text_w)/2:y=940:box=1:boxcolor=0x070D1C@0.72:boxborderw=28{show_after_hook}",
            f"drawtext=fontfile={font}:text='GT  •  ТЕХНОЛОГІЇ':fontsize=24:fontcolor={accent}:x=80:y=300{show_after_hook}",
            "drawbox=x=0:y='mod(t*220,2100)-180':w=1080:h=4:color=0xFFFFFF@0.35:t=fill",
            "noise=alls=4:allf=t+u",
            "vignette=PI/5",
            "format=yuv420p",
        ]
        if index == 0 and hook.strip():
            filters.extend([
                f"drawbox=x=90:y=420:w=900:h=360:color=0x070D1C@0.88:t=fill:enable='between(t,0,1.2)'",
                f"drawtext=fontfile={font}:textfile='{hook_path}':fontsize=74:fontcolor=white:line_spacing=20:x=(w-text_w)/2:y=535:shadowcolor=black:shadowx=3:shadowy=3:enable='between(t,0,1.2)'",
            ])
        run([
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            "color=c=0x070D1C:s=1080x1920:r=30",
            "-t", f"{segment:.3f}", "-vf", ",".join(filters),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            str(clip),
        ])
        clips.append(clip)
    concat_file = work / "concat.txt"
    concat_file.write_text("".join("file '" + p.as_posix() + "'\\n" for p in clips), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", str(target)])

def main():
    OUTPUT.mkdir(exist_ok=True)
    TEMP.mkdir(exist_ok=True)
    topic = apply_to_topic(choose_topic())
    script = make_script(topic)
    print(f"Selected topic: {topic['title']}")

    audio = TEMP / "voice.mp3"
    subtitles = TEMP / "captions.ass"
    background = TEMP / "motion-background.mp4"
    events = create_voice(script, audio)
    duration = get_duration(audio)
    write_ass(events, script, duration, subtitles, start_offset=1.2)
    research = topic.get('research', {})
    try:
        visual_sources = build_visual_video(duration, background, topic["title"], research, TEMP, hook=topic.get("hook", ""), points=topic.get("points", []))
    except Exception as exc:
        print(f"Stock footage unavailable ({exc}); using generated motion graphics")
        make_motion_background(duration, background, topic["title"], topic.get("hook", ""), topic.get("points", []))
        VISUAL_REPORT["degradation_tier"] = "graphics_only"
        VISUAL_REPORT["graphic_scenes"] = max(6, int((duration + 2.999) // 3))
        visual_sources = [{"provider": "multi-scene motion graphics"}]

    music = TEMP / "music.wav"
    music_volume = float(os.environ.get("MUSIC_VOLUME", "0.14"))
    use_music = music_volume > 0
    if use_music:
        try:
            make_music(duration, music)
        except Exception as exc:
            print(f"Music skipped: {exc}")
            use_music = False

    output_file = OUTPUT / f"tiktok-{date.today().isoformat()}.mp4"
    subtitle_path = ff_path(subtitles)
    command = ["ffmpeg", "-y", "-i", str(background), "-i", str(audio)]
    if use_music:
        command += ["-i", str(music), "-filter_complex",
                    f"[0:v]ass='{subtitle_path}'[v];[2:a]volume={music_volume}[m];"
                    "[1:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                    "-map", "[v]", "-map", "[a]"]
    else:
        command += ["-vf", f"ass='{subtitle_path}'", "-map", "0:v:0", "-map", "1:a:0"]
    command += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-shortest", "-movflags", "+faststart", str(output_file),
    ]
    run(command)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output_file)],
        check=True, capture_output=True, text=True,
    )
    probe_data = json.loads(probe.stdout)
    video_streams = [stream for stream in probe_data.get("streams", []) if stream.get("codec_type") == "video"]
    audio_streams = [stream for stream in probe_data.get("streams", []) if stream.get("codec_type") == "audio"]
    final_duration = float(probe_data.get("format", {}).get("duration", 0))
    if not video_streams or video_streams[0].get("width") != 1080 or video_streams[0].get("height") != 1920:
        raise RuntimeError("Final MP4 must contain 1080x1920 video")
    if not audio_streams:
        raise RuntimeError("Final MP4 has no audio stream")
    print(f"Final MP4 ffprobe: 1080x1920, video+audio, {final_duration:.2f}s")
    if not 20.0 <= final_duration <= 50.0:
        raise RuntimeError(f"Final MP4 duration outside accepted 20-50s window: {final_duration:.2f}s")

    research = topic.get("research", {})
    metadata = {
        "date": date.today().isoformat(),
        "title": topic["title"],
        "script": script,
        "voice": VOICE,
        "visual_style": "openly licensed stock footage (Pixabay / Wikimedia Commons) with word-synced captions",
        "script_writer": topic.get("script_writer", "template"),
        "music": "generated ambient pad" if use_music else None,
        "visual_sources": visual_sources,
        "visual_report": VISUAL_REPORT,
        "video": output_file.name,
        "final_duration_seconds": round(final_duration, 2),
        "unique_clip_count": VISUAL_REPORT.get("unique_clips", 0),
        "rejection_causes": VISUAL_REPORT.get("causes", {}),
        "query_candidate_counts": VISUAL_REPORT.get("queries", []),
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
