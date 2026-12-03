import json
import re
import sys
import urllib.error
import urllib.request
import urllib.parse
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

def translate_to_ukrainian(value):
    """Translate source text without a paid API; fail closed if translation is unavailable."""
    value = clean(value)
    if not value:
        return ""
    translated = []
    # Keep requests short and avoid overloading the public translation endpoint.
    chunks = [value[i:i + 850] for i in range(0, len(value), 850)]
    for chunk in chunks:
        params = urllib.parse.urlencode({
            "client": "gtx", "sl": "auto", "tl": "uk", "dt": "t", "q": chunk
        })
        request = urllib.request.Request(
            "https://translate.googleapis.com/translate_a/single?" + params,
            headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
        translated.append("".join(part[0] for part in data[0] if part and part[0]))
    return clean(" ".join(translated))


def make_ukrainian_brief(item, category):
    original_title = clean(item.get("title", ""))
    summary = clean(item.get("summary", ""))
    if len(summary) < 180:
        return None

    ukrainian_title = translate_to_ukrainian(original_title)
    ukrainian_summary = translate_to_ukrainian(summary)
    cyrillic = len(re.findall(r"[А-Яа-яІіЇїЄєҐґ]", ukrainian_summary))
    if len(ukrainian_summary) < 180 or cyrillic < 80:
        return None

    # Split translated source material into factual, source-derived beats.
    sentences = [clean(part) for part in re.split(r"(?<=[.!?])\\s+", ukrainian_summary) if len(clean(part)) >= 35]
    if len(sentences) < 3:
        sentences = [clean(ukrainian_summary[i:i + 220]) for i in range(0, len(ukrainian_summary), 220)]
        sentences = [part for part in sentences if len(part) >= 50]
    if len(sentences) < 3:
        return None

    title = ukrainian_title[:110] if ukrainian_title else original_title[:110]
    points = sentences[:5]
    return {
        "title": title,
        "hook": f"У світі технологій з'явилася новина: {title}. Розбираємо, що саме повідомляє джерело.",
        "points": points,
        "ending": "Це дані з першоджерела. Деталі та контекст перевіряйте за посиланням у описі."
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
        selected = None
        brief = None
        for candidate in sorted(candidates, key=score, reverse=True):
            candidate_category = classify(candidate["title"] + " " + candidate["summary"])
            try:
                candidate_brief = make_ukrainian_brief(candidate, candidate_category)
            except Exception as exc:
                print(f"Source translation unavailable for '{candidate['title']}': {exc}")
                continue
            if candidate_brief:
                selected, brief = candidate, candidate_brief
                category = candidate_category
                break
            print(f"News item rejected: insufficient source detail: {candidate['title']}")

        if selected:
            result = {
            **brief,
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
                "editor_note": "За останні 7 днів не знайдено достатньо змістовних новин. Використовується резервна добірка тем."
            }
            print("No sufficiently detailed RSS items found; using curated topic fallback.")
    target = OUTPUT / "trend_of_day.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Research saved: {target}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Research error: {exc}", file=sys.stderr)
        raise
