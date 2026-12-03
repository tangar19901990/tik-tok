"""Build a compact, scene-specific visual plan from each Ukrainian script beat."""

import re

SCENE_MAP = [
    (("агент", "автоматиз", "делег", "завдан", "workflow"), "AI agent automation computer workflow", "ШІ-АГЕНТ"),
    (("deepfake", "підроб", "облич", "голос", "відеозвер"), "deepfake face video detection smartphone", "DEEPFAKE"),
    (("кібер", "безпек", "захист", "фішинг", "qr-код", "парол", "passkey", "ключ"), "cybersecurity smartphone data protection", "КІБЕРБЕЗПЕКА"),
    (("чип", "мікросхем", "процесор", "напівпровід"), "semiconductor microchip processor manufacturing", "НОВІ ЧИПИ"),
    (("робот", "робототех", "автоном"), "humanoid robot industrial robotics", "РОБОТОТЕХНІКА"),
    (("відео", "монтаж", "озвуч", "субтитр", "камера", "анімац"), "video editing camera production motion graphics", "ВІДЕОВИРОБНИЦТВО"),
    (("локальн", "комп'ютер", "ноутбук", "пристр", "пам'ят"), "local AI model laptop computer", "ЛОКАЛЬНИЙ ШІ"),
    (("модел", "нейромереж", "мовн", "генерац", "навчан"), "artificial intelligence neural network computer", "МОДЕЛЬ ШІ"),
    (("дан", "сервер", "хмар", "обчисл"), "data center server cloud computing", "ЦЕНТР ДАНИХ"),
    (("телефон", "смартфон", "мобіль"), "smartphone mobile technology close up", "СМАРТФОН"),
    (("товар", "цін", "порівня", "покуп"), "online shopping product comparison laptop", "ПОРІВНЯННЯ"),
    (("документ", "таблиц", "лист", "презентац"), "office productivity documents computer", "ПРОДУКТИВНІСТЬ"),
]

def build_scene_plan(title, script_parts, research=None):
    """Return up to eight distinct beats, each with its own search query."""
    parts = []
    for part in script_parts or []:
        for sentence in re.split(r"(?<=[.!?])\s+", str(part).strip()):
            sentence = re.sub(r"\s+", " ", sentence).strip()
            if sentence:
                parts.append(sentence)
    if not parts:
        parts = [str(title or "Технології")]
    parts = parts[:8]

    plan = []
    for index, sentence in enumerate(parts):
        haystack = sentence.lower()
        match = next((item for item in SCENE_MAP if any(term in haystack for term in item[0])), None)
        if not match:
            title_terms = (title or "").lower()
            match = next((item for item in SCENE_MAP if any(term in title_terms for term in item[0])), None)
        if match:
            query, label = match[1], match[2]
        else:
            category = (research or {}).get("category", "general")
            fallbacks = {
                "agent": ("AI automation digital assistant workflow", "АВТОМАТИЗАЦІЯ"),
                "security": ("cybersecurity computer network protection", "ЦИФРОВА БЕЗПЕКА"),
                "robotics": ("robotics technology laboratory", "РОБОТОТЕХНІКА"),
                "chips": ("computer processor semiconductor technology", "ОБЧИСЛЕННЯ"),
                "video": ("digital video production technology", "ЦИФРОВЕ ВИРОБНИЦТВО"),
                "models": ("artificial intelligence computer research", "ШТУЧНИЙ ІНТЕЛЕКТ"),
                "research": ("technology research laboratory computer", "ДОСЛІДЖЕННЯ"),
            }
            query, label = fallbacks.get(category, ("technology computer digital innovation", "ТЕХНОЛОГІЇ"))
        plan.append({
            "index": index + 1,
            "script_text": sentence,
            "search_query": query,
            "scene_label": label,
        })
    return plan
