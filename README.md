# tik-tok — Ukrainian AI & Technology Content Factory

A cloud prototype that creates one vertical Ukrainian short video per run, without paid video APIs or API keys.

## Channel focus

The channel covers practical AI and technology:
- AI agents and automation
- AI tools and productivity
- deepfakes and digital safety
- privacy, local AI and useful technology explainers

## What it does

1. Checks seven public RSS feeds for items published in the last 7 days.
2. Ranks recent items by freshness, relevance and source weighting.
3. Builds a short Ukrainian news introduction and records the original source URL. If no fresh items are found, it uses `config/topics.json`.
4. Creates Ukrainian voiceover with Edge TTS.
5. Generates an original animated abstract background with FFmpeg.
6. Burns subtitles into a 1080×1920 MP4.
7. Saves the MP4 and research metadata as a GitHub Actions artifact.

The workflow can be started manually or runs daily at 08:15 UTC.

## Start it

1. Open the **Actions** tab in this repository.
2. Select **Create Ukrainian TikTok video**.
3. Press **Run workflow** and confirm.
4. Wait for the run to finish successfully.
5. Open the run, scroll to **Artifacts**, and download the MP4.

On iPhone, save the downloaded MP4 to Photos. Artifacts are kept for 7 days. The daily schedule consumes GitHub Actions minutes.

## Current limits

- No Pexels key or other video API key is needed.
- Visuals are original animated graphic backgrounds, not real-world stock footage or AI-generated filmed scenes.
- News discovery uses public RSS feeds, not TikTok's internal trend data. This no-key version selects a recent story and creates a short Ukrainian introduction; it does not yet translate or fully summarize the article. Check the original source before publishing.
- Ukrainian network voice synthesis requires internet access and depends on Edge TTS availability and terms.
- This prototype generates videos but does not publish them to TikTok. Public posting requires a supported publishing integration and user authorization.

## Project structure

- `.github/workflows/create-video.yml` — scheduled/manual cloud workflow
- `config/feeds.json` — public RSS sources
- `config/topics.json` — fallback topic templates
- `scripts/research_trends.py` — news discovery and ranking
- `scripts/generate_video.py` — voice, animation, subtitles and rendering
- `requirements.txt` — Python dependencies
