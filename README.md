# tik-tok — Ukrainian AI & Technology Content Factory

A cloud prototype that creates one vertical Ukrainian short video per run, using free Pexels stock footage and Edge TTS.

## Channel focus

Practical AI and technology: AI agents, automation, AI tools, productivity, deepfakes, digital safety, privacy, local AI and useful technology explainers.

## What it does

1. Checks public RSS feeds for recent AI and technology news.
2. Selects a topic and records its original source.
3. Creates Ukrainian voiceover with Edge TTS.
4. Searches Pexels for four relevant real-world video clips.
5. Builds a 1080×1920 video with scene labels, transitions and Ukrainian subtitles.
6. Saves the MP4 and source metadata as a GitHub Actions artifact.

## One-time setup: free Pexels API key

The Pexels API is free within its published limits. A free API key is required so the workflow can automatically search and download stock footage.

1. Create/sign in to a free account at https://www.pexels.com/api/
2. Request a free API key.
3. In this GitHub repository open **Settings → Secrets and variables → Actions**.
4. Choose **New repository secret**.
5. Name: `PEXELS_API_KEY`; value: paste the key from Pexels.
6. Save. Do not paste the key into chat or commit it into repository files.

## Run

1. Open **Actions** → **Create Ukrainian TikTok video**.
2. Press **Run workflow** and confirm.
3. When the run finishes, download the MP4 from **Artifacts**.

Artifacts are kept for 7 days. The workflow can also run daily at 08:15 UTC.

## Current limits

- Pexels stock footage is real video, not AI-generated footage. Clip relevance depends on the stock library search results.
- Pexels API usage is subject to its free plan limits and terms.
- RSS discovery is public technology-news discovery, not TikTok's internal trend data.
- The script creates a short Ukrainian introduction and does not yet fully translate or fact-check the source article. Check the original source before publishing.
- This prototype generates videos but does not publish them to TikTok. Public posting requires a supported publishing integration and user authorization.
