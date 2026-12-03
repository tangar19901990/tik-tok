# tik-tok — Ukrainian AI Content Factory

A first working cloud prototype that creates one vertical Ukrainian short video per run. It uses a Pexels stock clip, Ukrainian text-to-speech, burned-in captions, and FFmpeg rendering.

## What it does

1. Selects a topic from `config/topics.json`.
2. Builds a short Ukrainian narration from the topic template.
3. Downloads a portrait stock video from Pexels.
4. Creates Ukrainian voiceover with Edge TTS.
5. Burns subtitles into a 1080×1920 MP4.
6. Saves the MP4 and a JSON copy of the script as a GitHub Actions artifact.

The workflow can be started manually or runs daily at 08:15 UTC.

## One-time setup

1. Create a free API key at [Pexels API](https://www.pexels.com/api/).
2. In this repository open **Settings → Secrets and variables → Actions**.
3. Choose **New repository secret**.
4. Name it exactly `PEXELS_API_KEY` and paste the key as its value.
5. Open **Actions → Create Ukrainian TikTok video → Run workflow**.

## Get the video on iPhone

After the workflow finishes:
1. Open the workflow run in the **Actions** tab.
2. Scroll to **Artifacts**.
3. Download `tiktok-video-...` and save the MP4 to Photos.

Artifacts are kept for 7 days. The daily schedule also consumes GitHub Actions minutes.

## Current limits

- This is an automated video-production prototype, not yet an autonomous public TikTok publisher.
- It uses prepared topic templates; it does not yet research trends or generate original AI footage.
- Pexels API access and network TTS are subject to their providers' terms and quotas.
- Public TikTok posting requires a supported, approved publishing integration and user authorization. No TikTok credentials are requested or stored by this prototype.

## Project structure

- `.github/workflows/create-video.yml` — scheduled/manual cloud workflow
- `config/topics.json` — editable Ukrainian topic templates
- `scripts/generate_video.py` — video production pipeline
- `requirements.txt` — Python dependencies
