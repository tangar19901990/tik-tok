# tik-tok — Ukrainian AI & Technology Content Factory

A cloud pipeline (GitHub Actions) that creates one vertical Ukrainian short video (1080×1920, ~25–30 s) per run: fresh AI news → Ukrainian script → voiceover → word-synced captions → stock footage → music.

## Channel focus

Practical AI and technology: AI agents, automation, AI tools, productivity, deepfakes, digital safety, privacy, local AI and useful technology explainers.

## How it works

1. `research_trends.py` reads public RSS feeds (`config/feeds.json`), picks a recent item and records its original source.
2. `script_writer.py` asks Claude for a short Ukrainian script (hook, 3 points, call to action) based only on the news title and summary. If the key is missing or the answer is invalid, a template script is used.
3. `generate_video.py` creates the voiceover with Edge TTS (`uk-UA-PolinaNeural`) and word timings.
4. `captions.py` builds ASS captions synced to the voice (3–4 words per line, current word highlighted, punctuation restored from the script).
5. `visuals.py` finds vertical-first stock clips on Pixabay (Wikimedia Commons as a backup), filters off-topic tags, and builds ~4.5 s scenes with slow zoom, scene labels and a progress bar. If no footage is found, an animated motion-graphics background is used.
6. `music.py` generates a quiet ambient pad with FFmpeg (no external files); it is mixed under the voice.
7. The MP4 and a JSON file with script, source URL and per-clip author/license are saved as an Actions artifact (kept 7 days).

## Setup

Add these repository secrets (**Settings → Secrets and variables → Actions**):

| Secret | Needed for | If missing |
| --- | --- | --- |
| `PIXABAY_API_KEY` | Stock video from Pixabay | Falls back to Wikimedia Commons, then to generated graphics |
| `ANTHROPIC_API_KEY` | Claude-written script | Falls back to the template script |

Optional environment variables for the `Generate video` step:

- `MUSIC_VOLUME` — music gain (default `0.8`, `0` turns music off).
- `ANTHROPIC_MODEL` — preferred model for the script (defaults to `claude-sonnet-5-5`, then `claude-haiku-5-5`).

## Run

1. Open **Actions** → **Create Ukrainian TikTok video**.
2. Press **Run workflow**.
3. When it finishes, download the MP4 from **Artifacts** (on a phone, use the desktop version of the page).

The workflow also runs daily at 08:15 UTC.

## Current limits

- Footage is real stock video, not AI-generated, and does not necessarily show the exact news event.
- The script is a short introduction based on the RSS title and summary, not a full article summary. Check the original source before publishing.
- RSS discovery is public technology-news discovery, not TikTok's internal trend data.
- The pipeline generates videos but does not publish them to TikTok; public posting requires a supported publishing integration and user authorization.
- Pixabay, Commons and the generated music have their own terms; attribution and license data are stored in the output JSON.
