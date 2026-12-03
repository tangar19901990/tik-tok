# tik-tok — Ukrainian AI & Technology Content Factory

A cloud prototype that creates one vertical Ukrainian short video per run, using openly licensed video files from Wikimedia Commons and Edge TTS.

## Channel focus

Practical AI and technology: AI agents, automation, AI tools, productivity, deepfakes, digital safety, privacy, local AI and useful technology explainers.

## What it does

1. Checks public RSS feeds for recent AI and technology news.
2. Selects a topic and records its original source.
3. Creates Ukrainian voiceover with Edge TTS.
4. Searches Wikimedia Commons for relevant video files with reusable licenses (CC0, public domain, CC BY or CC BY-SA).
5. Builds a 1080×1920 video with scene labels, transitions and Ukrainian subtitles.
6. Saves the MP4 and source/author/license metadata as a GitHub Actions artifact.

## No API key required

The workflow uses Wikimedia Commons' public MediaWiki API anonymously. No Pexels account, API key, or GitHub secret is required. Availability and relevance of video clips depend on what Commons contains. The generator accepts selected reusable licenses and records attribution and license information in the output metadata.

## Run

1. Open **Actions** → **Create Ukrainian TikTok video**.
2. Press **Run workflow** and confirm.
3. When the run finishes, download the MP4 from **Artifacts**.

Artifacts are kept for 7 days. The workflow can also run daily at 08:15 UTC.

## Current limits

- Commons has a smaller and less consistently cinematic video library than commercial stock sites; some topics may not have enough suitable footage.
- The workflow uses real existing footage, not AI-generated video. It does not guarantee that every clip depicts the exact news event.
- RSS discovery is public technology-news discovery, not TikTok's internal trend data.
- The script creates a short Ukrainian introduction and does not yet fully translate or fact-check the source article. Check the original source before publishing.
- This prototype generates videos but does not publish them to TikTok. Public posting requires a supported publishing integration and user authorization.
