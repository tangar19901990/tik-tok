"""Send the generated video to Telegram (optional, skipped without secrets)."""
import json
import os
import re
import sys
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"


def build_caption(meta):
    script = (meta.get("script") or "").strip()
    first = re.split(r"(?<=[.!?])\s", script, maxsplit=1)[0] if script else meta.get("title", "")
    lines = [first, ""]
    source = meta.get("source")
    if meta.get("source_url"):
        lines.append(f"Джерело: {source or ''} {meta['source_url']}".strip())
    lines.append(meta.get("editor_note") or "Перевір факти перед публікацією.")
    return "\n".join(lines)[:1000]


def multipart(fields, file_field, file_path):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    parts.append(
        (f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
         f'filename="{file_path.name}"\r\nContent-Type: video/mp4\r\n\r\n').encode("utf-8")
    )
    parts.append(file_path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Telegram: secrets not set, skipping")
        return 0
    videos = sorted(OUTPUT.glob("tiktok-*.mp4"))
    if not videos:
        print("Telegram: no video found, skipping")
        return 0
    video = videos[-1]
    meta_file = video.with_suffix(".json")
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    body, content_type = multipart(
        {"chat_id": chat_id, "caption": build_caption(meta), "supports_streaming": "true"},
        "video", video,
    )
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendVideo", data=body,
        headers={"Content-Type": content_type},
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # never print the URL: it contains the bot token
        print(f"Telegram: send failed ({type(exc).__name__}): {getattr(exc, 'code', '')}")
        return 1
    print("Telegram: sent" if result.get("ok") else f"Telegram: not ok: {result}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
