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
from music import make_music\nfrom sfx import make_sfx
from script_writer import apply_to_topic
from visuals import build_visual_video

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
    points = topic.get("points") or []
    if len(points) < 3:
        raise RuntimeError("Script rejected: fewer than 3 factual story beats.")
    script = " ".join(clean_text(part) for part in [topic["hook"], *points, topic["ending"]])
    words = re.findall(r"\b[\w’'-]+\b", script, flags=re.UNICODE)
    if len(words) < 40 or len(words) > 100:
        raise RuntimeError(f"Script rejected: {len(words)} words; expected 40–100.")
    return script


def create_voice(text, target):
    """Save voice to target; return Edge TTS timing events (word/sentence)."""
    events = []

    async def save():
        communicate = edge_tts.Communicate(
            text, VOICE, rate="+6%", volume="+0%", boundary="WordBoundary"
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


def make_motion_background(duration, target, headline):
    # Animated AI/HUD scene: grid, scan beam, moving data nodes and a bold focal point.
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    headline_file = target.parent / "headline.txt"
    headline_file.write_text(clean_text(headline).upper(), encoding="utf-8")
    headline_path = ff_path(headline_file)
    filters = [
        "drawgrid=width=90:height=90:thickness=1:color=0x29476B@0.28",
        "drawbox=x=0:y='mod(t*170,2100)-180':w=1080:h=5:color=0x00D9FF@0.52:t=fill",
        "drawbox=x=70:y=260:w=940:h=2:color=0xF5C518@0.8:t=fill",
        "drawbox=x=70:y=1530:w=940:h=2:color=0xE01F26@0.8:t=fill",
        "drawbox=x=70:y=260:w=3:h=1270:color=0x00D9FF@0.65:t=fill",
        "drawbox=x=1007:y=260:w=3:h=1270:color=0x00D9FF@0.65:t=fill",
        f"drawtext=fontfile={font}:text='AI':fontsize=310:fontcolor=0xF5C518:x=(w-text_w)/2:y=650:shadowcolor=0x00D9FF:shadowx=5:shadowy=5",
        "drawtext=fontfile=" + font + ":text='ARTIFICIAL INTELLIGENCE':fontsize=27:fontcolor=0x00D9FF:x=(w-text_w)/2:y=610",
        "drawtext=fontfile=" + font + ":text='LIVE NEURAL SYSTEM':fontsize=22:fontcolor=white:x=(w-text_w)/2:y=1030",
        "drawtext=fontfile=" + font + ":text='●':fontsize=38:fontcolor=0x00D9FF:x='mod(t*145+80,900)':y=470",
        "drawtext=fontfile=" + font + ":text='●':fontsize=28:fontcolor=0xF5C518:x='mod(t*110+730,850)+80':y=1220",
        "drawtext=fontfile=" + font + ":text='●':fontsize=24:fontcolor=0xE01F26:x='mod(t*190+400,900)':y=1390",
        "drawtext=fontfile=" + font + ":text='●':fontsize=20:fontcolor=0x00D9FF:x='mod(t*90+250,900)+80':y=350",
        "drawtext=fontfile=" + font + ":text='01 / DATA FLOW':fontsize=20:fontcolor=white:x=105:y=300",
        "drawtext=fontfile=" + font + ":text='PROCESSING  •  LEARNING  •  CREATING':fontsize=18:fontcolor=white:x=(w-text_w)/2:y=1450",
        f"drawtext=fontfile={font}:textfile='{headline_path}':reload=0:fontsize=30:fontcolor=white:x=(w-text_w)/2:y=370:box=1:boxcolor=0x101827@0.85:boxborderw=18",
        "noise=alls=5:allf=t+u",
        "vignette=PI/5",
        "format=yuv420p",
    ]
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        "color=c=0x070D1C:s=1080x1920:r=30",
        "-t", f"{duration:.2f}", "-vf", ",".join(filters),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        str(target),
    ])

def validate_final_video(path):
    """Reject malformed renders before the artifact is uploaded."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    duration = float((data.get("format") or {}).get("duration", 0))
    if not video or not audio:
        raise RuntimeError("Final video rejected: missing video or audio stream.")
    if (video.get("width"), video.get("height")) != (1080, 1920):
        raise RuntimeError(f"Final video rejected: expected 1080x1920, got {video.get('width')}x{video.get('height')}.")
    if not 25 <= duration <= 50:
        raise RuntimeError(f"Final video rejected: duration {duration:.1f}s is outside 25–50s.")
    if path.stat().st_size < 500_000:
        raise RuntimeError("Final video rejected: output file is unexpectedly small.")
    print(f"Final quality check passed: {duration:.1f}s, 1080x1920, video+audio streams")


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
    if duration < 25 or duration > 50:
        raise RuntimeError(f"Quality gate failed: narration duration {duration:.1f}s is outside the 25–50s safety range for a 30–45s target.")
    write_ass(events, script, duration, subtitles, hook=topic["hook"])
    research = topic.get('research', {})
    try:
        visual_sources = build_visual_video(duration, background, topic["title"], research, TEMP, [topic["hook"], *topic["points"], topic["ending"]])
    except Exception as exc:
        print(f"Stock footage unavailable ({exc}); using generated motion graphics")
        make_motion_background(duration, background, topic['title'])
        visual_sources = [{"provider": "generated motion graphics"}]

    music = TEMP / "music.wav"
    # Keep narration in front; music is automatically ducked while speech is active.
    music_volume = float(os.environ.get("MUSIC_VOLUME", "0.14"))
    use_music = music_volume > 0
    if use_music:
        try:
            make_music(duration, music)
        except Exception as exc:
            print(f"Music skipped: {exc}")
            use_music = False

    sfx = TEMP / "sfx.wav"
    sfx_volume = float(os.environ.get("SFX_VOLUME", "0.5"))
    use_sfx = sfx_volume > 0
    if use_sfx:
        try:
            make_sfx(duration, sfx)
        except Exception as exc:
            print(f"SFX skipped: {exc}")
            use_sfx = False

    output_file = OUTPUT / f"tiktok-{date.today().isoformat()}.mp4"
    subtitle_path = ff_path(subtitles)
    inputs = [str(background), str(audio)]
    graph = [f"[0:v]ass='{subtitle_path}'[v]"]
    mix = ["[1:a]"]
    next_index = 2
    if use_music:
        inputs.append(str(music))
        graph.append(f"[{next_index}:a]volume={music_volume}[m]")
        graph.append("[m][1:a]sidechaincompress=threshold=0.025:ratio=8:"
                     "attack=20:release=350[ducked]")
        mix.append("[ducked]")
        next_index += 1
    if use_sfx:
        inputs.append(str(sfx))
        graph.append(f"[{next_index}:a]volume={sfx_volume}[s]")
        mix.append("[s]")
        next_index += 1
    if len(mix) > 1:
        graph.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:"
                     "dropout_transition=0:normalize=0,alimiter=limit=0.95[a]")
    else:
        graph.append("[1:a]alimiter=limit=0.95[a]")
    command = ["ffmpeg", "-y"]
    for item_path in inputs:
        command += ["-i", item_path]
    command += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]"]
    command += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-shortest", "-movflags", "+faststart", str(output_file),
    ]
    run(command)
    validate_final_video(output_file)

    research = topic.get("research", {})
    metadata = {
        "date": date.today().isoformat(),
        "title": topic["title"],
        "script": script,
        "voice": VOICE,
        "voice_rate": "+6%",
        "target_duration_seconds": "30–45",
        "visual_style": (
            "generated animated motion graphics fallback with word-synced captions"
            if visual_sources and visual_sources[0].get("provider") == "generated motion graphics"
            else "openly licensed stock footage (Pixabay / Wikimedia Commons), distinct relevant clips, and word-synced captions"
        ),
        "script_writer": topic.get("script_writer", "template"),
        "music": "generated 120 BPM beat bed" if use_music else None,\n        "sfx": "generated whoosh/impact/riser" if use_sfx else None,\n        "cut_seconds": 1.5,
        "visual_sources": visual_sources,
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
