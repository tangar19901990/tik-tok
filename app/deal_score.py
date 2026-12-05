import copy
import json
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.landed_cost import MARKET_STATUSES

FORMULA_VERSION = "deal-score-v1"
CONDITIONS = ("new", "used_inspected", "used_uninspected", "retreaded", "carcass_only", "unknown")
PRICE_IS_PER = ("unit", "set")
DUPLICATE_STATUSES = ("none", "possible")
SAVING_STATUSES = ("calculated", "not_enough_data")
SAVING_MAX = 45
SAVING_FULL_PERCENT = 15
CONDITION_MAX = 25
CONDITION_POINTS = {"new": 25, "used_inspected": 18}
COMPATIBILITY_MAX = 15
MARKET_MAX = 15
MARKET_LOW_POINTS = 8
COVERAGE_THRESHOLD = 70
CAPPED_SCORE = 69
LABEL_BANDS = ((85, "EXCELLENT_DEAL"), (70, "GOOD_DEAL"), (50, "FAIR"), (0, "WEAK"))
HARD_STOP_PRIORITY = ("AVOID", "REQUIRES_INSPECTION", "WEAK")

MISSING_REASON_TEXT = {
    "savings_not_provided": "вигода не передана",
    "incomplete_landed_cost": "собівартість неповна",
    "no_market_median": "немає медіани ринку",
    "insufficient_market_data": "недостатньо ринкових даних",
    "condition_unknown": "стан невідомий",
    "requires_inspection": "потрібен огляд",
    "target_size_not_provided": "цільовий розмір не задано",
    "size_unknown": "розмір пропозиції невідомий",
}

HARD_STOP_TEXT = {
    "carcass_only": ("AVOID", "Каркас без протектора."),
    "size_mismatch": ("AVOID", "Розмір не відповідає цільовому."),
    "used_uninspected": ("REQUIRES_INSPECTION", "Б/в без огляду."),
    "retreaded": ("WEAK", "Відновлена шина: мітка WEAK, 0 балів за стан."),
}


def _component(name, max_points, points, status, reason):
    return {
        "name": name,
        "max_points": max_points,
        "points": points,
        "status": status,
        "reason": reason,
    }


def _check_savings(savings, market_status):
    if savings is None:
        return
    if not isinstance(savings, dict):
        raise ValueError("savings має бути dict або None")
    if savings.get("status") not in SAVING_STATUSES:
        raise ValueError(f"savings.status має бути один з {', '.join(SAVING_STATUSES)}")
    if savings["status"] == "calculated":
        percent = savings.get("saving_percent")
        if isinstance(percent, bool) or not isinstance(percent, (int, float)):
            raise ValueError("savings.saving_percent має бути числом")
    if savings.get("market_status") != market_status:
        raise ValueError("savings.market_status не збігається з market.status")


def _saving_component(savings):
    if savings is None:
        return _component("saving", SAVING_MAX, 0, "missing", "savings_not_provided")
    if savings["status"] != "calculated":
        return _component("saving", SAVING_MAX, 0, "missing", savings.get("reason") or "not_calculated")
    percent = Decimal(str(savings["saving_percent"]))
    clamped = min(max(percent, Decimal(0)), Decimal(SAVING_FULL_PERCENT))
    points = int((clamped * SAVING_MAX / SAVING_FULL_PERCENT).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return _component("saving", SAVING_MAX, points, "available", None)


def _condition_component(condition):
    if condition in CONDITION_POINTS:
        return _component("condition", CONDITION_MAX, CONDITION_POINTS[condition], "available", None)
    if condition == "retreaded":
        return _component("condition", CONDITION_MAX, 0, "available", "retreaded")
    if condition == "carcass_only":
        return _component("condition", CONDITION_MAX, 0, "available", "carcass_only")
    if condition == "used_uninspected":
        return _component("condition", CONDITION_MAX, 0, "missing", "requires_inspection")
    return _component("condition", CONDITION_MAX, 0, "missing", "condition_unknown")


def _compatibility_component(size_key, target_size_key):
    if target_size_key is None:
        return _component("compatibility", COMPATIBILITY_MAX, 0, "missing", "target_size_not_provided")
    if size_key is None:
        return _component("compatibility", COMPATIBILITY_MAX, 0, "missing", "size_unknown")
    if size_key == target_size_key:
        return _component("compatibility", COMPATIBILITY_MAX, COMPATIBILITY_MAX, "available", "size_match")
    return _component("compatibility", COMPATIBILITY_MAX, 0, "available", "size_mismatch")


def _market_component(market_status):
    if market_status == "normal":
        return _component("market", MARKET_MAX, MARKET_MAX, "available", "normal")
    if market_status == "low_confidence":
        return _component("market", MARKET_MAX, MARKET_LOW_POINTS, "available", "low_confidence")
    return _component("market", MARKET_MAX, 0, "missing", "insufficient_market_data")


def _parse_created_at(value, as_of):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError("offer.created_at має бути ISO-датою") from error
    if not isinstance(value, datetime):
        raise ValueError("offer.created_at має бути рядком або datetime")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    if value > as_of:
        raise ValueError("offer.created_at пізніше as_of")
    return value


def _label_for(score):
    for threshold, label in LABEL_BANDS:
        if score >= threshold:
            return label
    return "WEAK"


def _snapshot(savings, market, offer, created_at, target_size_key):
    return {
        "savings": copy.deepcopy(savings),
        "market": copy.deepcopy(market),
        "offer": {
            "condition": offer["condition"],
            "size_key": offer.get("size_key"),
            "price_is_per": offer["price_is_per"],
            "created_at": created_at.isoformat(timespec="seconds"),
            "duplicate_status": offer["duplicate_status"],
        },
        "target_size_key": target_size_key,
    }


def _hard_stops(condition, size_key, target_size_key):
    hits = []
    if condition in HARD_STOP_TEXT:
        hits.append(condition)
    if target_size_key is not None and size_key is not None and size_key != target_size_key:
        hits.append("size_mismatch")
    label = None
    texts = []
    for code in hits:
        hit_label, text = HARD_STOP_TEXT[code]
        texts.append(text)
        if label is None or HARD_STOP_PRIORITY.index(hit_label) < HARD_STOP_PRIORITY.index(label):
            label = hit_label
    return label, texts


def compute_deal_score(*, savings, market, offer, as_of, target_size_key=None):
    if not isinstance(as_of, datetime) or as_of.tzinfo is None:
        raise ValueError("as_of має бути datetime з часовою зоною")
    if not isinstance(market, dict) or market.get("status") not in MARKET_STATUSES:
        raise ValueError(f"market.status має бути один з {', '.join(MARKET_STATUSES)}")
    if not isinstance(offer, dict):
        raise ValueError("offer має бути dict")
    if offer.get("condition") not in CONDITIONS:
        raise ValueError(f"condition має бути один з {', '.join(CONDITIONS)}")
    if offer.get("price_is_per") not in PRICE_IS_PER:
        raise ValueError("price_is_per має бути 'unit' або 'set'")
    if offer.get("duplicate_status") not in DUPLICATE_STATUSES:
        raise ValueError("duplicate_status має бути 'none' або 'possible'")
    for name, value in (("size_key", offer.get("size_key")), ("target_size_key", target_size_key)):
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{name} має бути рядком або None")
    created_at = _parse_created_at(offer.get("created_at"), as_of)
    _check_savings(savings, market["status"])
    inputs = _snapshot(savings, market, offer, created_at, target_size_key)

    if offer["price_is_per"] == "set":
        hard_label, hard_texts = _hard_stops(offer["condition"], offer.get("size_key"), target_size_key)
        return {
            "status": "not_scored",
            "score": None,
            "label": hard_label or "INSUFFICIENT_DATA",
            "hard_stop": hard_label,
            "components": [],
            "coverage_percent": 0.0,
            "confidence": None,
            "reasons": [*hard_texts, "Ціна вказана за комплект: потрібне приведення до ціни за одиницю."],
            "as_of": as_of.isoformat(timespec="seconds"),
            "inputs": inputs,
            "formula_version": FORMULA_VERSION,
        }

    condition = offer["condition"]
    components = [
        _saving_component(savings),
        _condition_component(condition),
        _compatibility_component(offer.get("size_key"), target_size_key),
        _market_component(market["status"]),
    ]

    available = [c for c in components if c["status"] == "available"]
    available_max = sum(c["max_points"] for c in available)
    coverage = float(available_max)

    score = None
    if available_max > 0:
        total_points = sum(c["points"] for c in available)
        score = int((Decimal(total_points) * 100 / Decimal(available_max)).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    reasons = []
    cap_reasons = []
    if coverage < COVERAGE_THRESHOLD:
        cap_reasons.append(f"Покриття {coverage:.0f} % нижче 70 %: максимум {CAPPED_SCORE}.")
    if market["status"] == "low_confidence":
        cap_reasons.append(f"Низька довіра до ринкових даних: максимум {CAPPED_SCORE}.")
    if score is not None and cap_reasons:
        score = min(score, CAPPED_SCORE)
    reasons.extend(cap_reasons)

    for component in components:
        if component["status"] == "missing":
            reasons.append(
                f"Компонент «{component['name']}» не оцінено: "
                f"{MISSING_REASON_TEXT.get(component['reason'], component['reason'])}."
            )

    hard_label, hard_texts = _hard_stops(condition, offer.get("size_key"), target_size_key)
    reasons.extend(hard_texts)

    if offer["duplicate_status"] == "possible":
        reasons.append("Пропозиція позначена як можливий дублікат.")

    label = hard_label or (_label_for(score) if score is not None else "INSUFFICIENT_DATA")

    if score is None:
        confidence = None
    elif market["status"] == "normal" and coverage >= COVERAGE_THRESHOLD:
        confidence = "high"
    else:
        confidence = "low"

    return {
        "status": "scored" if score is not None else "not_scored",
        "score": score,
        "label": label,
        "hard_stop": hard_label,
        "components": components,
        "coverage_percent": coverage,
        "confidence": confidence,
        "reasons": reasons,
        "as_of": as_of.isoformat(timespec="seconds"),
        "inputs": inputs,
        "formula_version": FORMULA_VERSION,
    }


def save_deal_analysis(conn, *, offer_id, result, created_at):
    if isinstance(offer_id, bool) or not isinstance(offer_id, int):
        raise ValueError("offer_id має бути цілим числом")
    if not isinstance(created_at, datetime) or created_at.tzinfo is None:
        raise ValueError("created_at має бути datetime з часовою зоною")
    if result.get("formula_version") != FORMULA_VERSION:
        raise ValueError("результат має іншу версію формули")
    cursor = conn.execute(
        """
        INSERT INTO deal_analyses (
            offer_id, created_at, as_of, status, score, label, hard_stop,
            coverage_percent, confidence, components_json, reasons_json,
            formula_version, inputs_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            offer_id,
            created_at.isoformat(timespec="seconds"),
            result["as_of"],
            result["status"],
            result["score"],
            result["label"],
            result["hard_stop"],
            result["coverage_percent"],
            result["confidence"],
            json.dumps(result["components"], ensure_ascii=False, sort_keys=True),
            json.dumps(result["reasons"], ensure_ascii=False),
            result["formula_version"],
            json.dumps(result["inputs"], ensure_ascii=False, sort_keys=True),
        ),
    )
    return cursor.lastrowid
