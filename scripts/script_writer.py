"""Short Ukrainian video script from a news item, written by Claude.

Uses only the Anthropic HTTP API (no extra dependencies). Any failure returns
None so the caller keeps the existing template script.
"""
import json
import os
import re
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"
MODELS = list(dict.fromkeys(
    m for m in (os.environ.get("ANTHROPIC_MODEL", "").strip(),
                "claude-sonnet-5-5", "claude-haiku-5-5") if m
))

SYSTEM = """Ти сценарист коротких вертикальних відео про ШІ та технології для української аудиторії.
Пиши за новиною, яку дає користувач. Правила:
- Використовуй ТІЛЬКИ факти із заголовка та опису. Нічого не вигадуй: жодних чисел, імен, назв, цитат, дат, яких там немає. Якщо опис бідний, говори загальніше, але чесно.
- Мова: жива розмовна українська, короткі речення (до 14 слів).
- Пиши українською. Власні назви компаній і продуктів можна залишати в оригінальному написанні; AI передавай як «ШІ».
- Структура: hook (перша фраза має зачепити за 1–2 секунди: конкретна несподіванка, ризик або вигода; до 7 слів, без загальних фраз на кшталт «технології змінюють світ»), 3 пункти (по 1–2 коротких речення: що сталося, конкретна деталь, чому це важливо), ending (короткий висновок із закликом підписатися або зберегти).
- Кожне речення має давати нову інформацію. Не повторюй одну думку різними словами.
- Пиши так, щоб під кожен пункт можна було знайти окремий реальний відеокадр: називай конкретний пристрій, дію, об'єкт або наслідок, якщо це підтверджено джерелом.
- Загалом 55–85 слів, щоб озвучка тривала приблизно 30–45 секунд. Не скорочуй важливі факти заради формального ліміту.
- Без емодзі, без хештегів, без слів «у цьому відео».
Відповідай ЛИШЕ JSON без пояснень і без markdown: {"hook": "...", "points": ["...", "...", "..."], "ending": "..."}"""


def _call(model, user_text, api_key):
    body = json.dumps({
        "model": model,
        "max_tokens": 700,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": user_text}],
    }).encode("utf-8")
    request = urllib.request.Request(API_URL, data=body, headers={
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    })
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    text_blocks = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
    result = "\n".join(text_blocks).strip()
    if not result:
        block_types = [b.get("type", "unknown") for b in data.get("content", [])]
        raise ValueError(
            f"empty text response (stop_reason={data.get('stop_reason')}, "
            f"content_types={block_types})"
        )
    return result


def _parse(text):
    text = str(text or "").strip().lstrip("\\ufeff")
    text = re.sub(r"^\\s*\x60\x60\x60(?:json)?\\s*", "", text, flags=re.I)
    text = re.sub(r"\\s*\x60\x60\x60\\s*$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        preview = re.sub(r"\\s+", " ", text)[:180]
        raise ValueError(f"no JSON object in response: {preview!r}")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    hook = str(data.get("hook", "")).strip()
    ending = str(data.get("ending", "")).strip()
    raw_points = data.get("points", [])
    if not isinstance(raw_points, list):
        raise ValueError("points must be a JSON array")
    points = [str(p).strip() for p in raw_points if str(p).strip()]
    if not hook or not ending or len(points) != 3:
        raise ValueError("expected hook, exactly 3 points, and ending")
    words = len(" ".join([hook, *points, ending]).split())
    if not 45 <= words <= 100:
        raise ValueError(f"bad length: {words} words")
    return {"hook": hook, "points": points, "ending": ending}

def write_script(research):
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key or not research:
        return None
    user_text = (
        f"Заголовок: {research.get('source_title_original') or research.get('title')}\n"
        f"Опис: {research.get('source_summary_original') or '(немає)'}\n"
        f"Джерело: {research.get('source', '')}"
    )
    problem = ""
    for attempt in range(2):
        prompt = user_text + (f"\n\nПопередня спроба відхилена: {problem}. Виправ формат і вимоги." if problem else "")
        for model in MODELS:
            try:
                result = _parse(_call(model, prompt, api_key))
                print(f"Claude script: success with {model}")
                return result
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                problem = str(exc)
                print(f"Claude script: {model} response rejected: {exc}")
            except Exception as exc:  # network/auth/model error: try the next model
                problem = str(exc)
                print(f"Claude script: {model} failed: {exc}")
    print(f"Claude script unavailable after retries: {problem}")
    return None


def apply_to_topic(topic):
    """Replace template hook/points/ending with a Claude-written script."""
    result = write_script(topic.get("research"))
    if result:
        topic.update(result)
        topic["script_writer"] = "claude"
        print("Script written by Claude")
    else:
        topic["script_writer"] = "template"
        print("Script: using template (no Claude result)")
    return topic
