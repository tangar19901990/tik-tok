import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"
MAX_AGE_DAYS = 7
USER_AGENT = "GT-AI-Content-Factory/1.0"
KEYWORDS = {
    "agent": ["agent", "agents", "агент"],
    "models": ["model", "models", "llm", "gpt", "gemini", "claude", "mistral"],
    "video": ["video", "image generation", "sora", "veo", "generative media"],
    "security": ["security", "cybersecurity", "deepfake", "privacy", "phishing", "safety"],
    "robotics": ["robot", "robotics", "autonomous"],
    "chips": ["chip", "gpu", "nvidia", "semiconductor"],
    "research": ["research", "benchmark", "paper", "reasoning"]
}

def clean(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", unescape(value)).strip()

def parse_date(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)

def local_name(tag):
    return tag.rsplit("}", 1)[-1]

def get_text(entry, names):
    for node in entry.iter():
        if local_name(node.tag) in names and node.text:
            return node.text
    return ""

def parse_feed(xml_bytes, source):
    root = ET.fromstring(xml_bytes)
    entries = [node for node in root.iter() if local_name(node.tag) in ("item", "entry")]
    parsed = []
    for entry in entries:
        title = clean(get_text(entry, {"title"}))
        summary = clean(get_text(entry, {"description", "summary", "content"}))
        date_value = get_text(entry, {"pubDate", "published", "updated", "date"})
        link = ""
        for node in entry.iter():
            if local_name(node.tag) == "link":
                link = (node.text or node.attrib.get("href", "")).strip()
                if link:
                    break
        published = parse_date(date_value)
        if title and link and published:
            parsed.append({
                "title": title[:300], "summary": summary[:1200], "url": link,
                "published": published.isoformat(), "source": source["name"],
                "source_weight": source.get("weight", 1)
            })
    return parsed

def classify(text):
    lowered = text.lower()
    for category, terms in KEYWORDS.items():
        if any(term in lowered for term in terms):
            return category
    return "general"

def make_ukrainian_brief(item, category):
    original_title = clean(item.get("title", ""))
    summary = clean(item.get("summary", ""))
    # Only read a feed summary aloud when it is already predominantly Cyrillic.
    cyrillic = len(re.findall(r"[А-Яа-яІіЇїЄєҐґ]", summary))
    latin = len(re.findall(r"[A-Za-z]", summary))
    usable_summary = summary if summary and cyrillic >= max(12, latin * 0.35) else ""

    title = original_title[:110] if original_title else "Нове повідомлення зі світу технологій"
    hook = f"Сьогодні розбираємо конкретну новину від {item['source']}."
    points = [f"Заголовок першоджерела: {title}."]
    if usable_summary:
        points.append(f"У короткому описі джерело зазначає: {usable_summary[:420]}")
    else:
        points.append("У стрічці джерела доступний заголовок, але немає достатнього українськомовного опису для точного переказу.")
    points.append("Тому не домислюємо характеристики чи результати: повні деталі перевіряються в оригінальній публікації.")
    return {
        "title": title,
        "hook": hook,
        "points": points,
        "ending": "Посилання на першоджерело збережене в описі випуску. Стежимо за підтвердженими новинами."
    }

def main():
    OUTPUT.mkdir(exist_ok=True)
    feeds = json.loads((ROOT / "config" / "feeds.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_AGE_DAYS)
    all_items, feed_status = [], []
    for source in feeds:
        request = urllib.request.Request(source["url"], headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                items = parse_feed(response.read(), source)
            fresh = [item for item in items if parse_date(item["published"]) and parse_date(item["published"]) >= cutoff]
            all_items.extend(fresh)
            feed_status.append({"source": source["name"], "status": "ok", "fresh_items": len(fresh)})
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
            feed_status.append({"source": source["name"], "status": "unavailable", "error": str(exc)[:180]})
            print(f"Feed unavailable: {source['name']}: {exc}")
    unique = {item["url"]: item for item in all_items}
    candidates = list(unique.values())
    if candidates:
        def score(item):
            age = max((now - parse_date(item["published"])).total_seconds() / 3600, 0)
            text = (item["title"] + " " + item["summary"]).lower()
            hits = sum(1 for terms in KEYWORDS.values() if any(term in text for term in terms))
            return item["source_weight"] * 2 + hits * 3 - age / 36
        selected = max(candidates, key=score)
        category = classify(selected["title"] + " " + selected["summary"])
        result = {
            **make_ukrainian_brief(selected, category),
            "research_mode": "rss_news", "category": category,
            "source": selected["source"], "source_url": selected["url"],
            "source_title_original": selected["title"],
            "source_summary_original": selected["summary"],
            "published": selected["published"], "researched_at": now.isoformat(),
            "candidate_count": len(candidates), "feed_status": feed_status,
            "editor_note": "Це коротка українська підводка до новини, а не повний переказ статті. Перевір першоджерело перед публікацією."
        }
        print(f"Selected fresh item: {selected['title']} ({selected['source']})")
    else:
        result = {
            "research_mode": "curated_fallback", "feed_status": feed_status,
            "researched_at": now.isoformat(),
            "editor_note": "За останні 7 днів не знайдено придатних свіжих публікацій. Використовується резервна добірка тем."
        }
        print("No fresh RSS items found; using curated topic fallback.")
    target = OUTPUT / "trend_of_day.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Research saved: {target}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Research error: {exc}", file=sys.stderr)
        raise
