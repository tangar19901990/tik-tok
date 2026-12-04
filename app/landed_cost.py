from decimal import ROUND_HALF_UP, Decimal

FORMULA_VERSION = "landed_cost-v1"
TAX_MODES = ("without_vat",)
ALLOWED_CURRENCIES = ("UAH", "USD", "EUR")
MARKET_STATUSES = ("insufficient_data", "low_confidence", "normal")
COST_FIELDS = ("delivery", "buyer_fees", "payment_fees", "inspection", "preparation", "other")
MAX_QUANTITY = 10_000
BASIS = "оцінка: ціна ринку без витрат"


def _check_int(name, value, minimum, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} має бути цілим числом")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} поза допустимим діапазоном")
    return value


def _check_currency(name, value):
    if value not in ALLOWED_CURRENCIES:
        raise ValueError(f"{name}: валюта має бути одна з {', '.join(ALLOWED_CURRENCIES)}")
    return value


def _optional_positive_int(name, value):
    if value is None:
        return None
    return _check_int(name, value, 1)


def _round_half_up_div(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def calculate_landed_cost(*, unit_price_minor, quantity, costs, currency, price_is_per="unit", tax_mode="without_vat"):
    if tax_mode == "with_vat":
        raise ValueError("режим з ПДВ не реалізовано")
    if tax_mode not in TAX_MODES:
        raise ValueError(f"tax_mode має бути один з {', '.join(TAX_MODES)}")
    if price_is_per != "unit":
        raise ValueError("price_is_per має бути 'unit'")
    _check_currency("currency", currency)
    _check_int("unit_price_minor", unit_price_minor, 1)
    _check_int("quantity", quantity, 1, MAX_QUANTITY)
    if not isinstance(costs, dict) or set(costs) != set(COST_FIELDS):
        raise ValueError(f"costs має містити рівно поля: {', '.join(COST_FIELDS)}")
    for field in COST_FIELDS:
        if costs[field] is not None:
            _check_int(f"costs.{field}", costs[field], 0)

    purchase_total = unit_price_minor * quantity
    breakdown = {"purchase": purchase_total, **{field: costs[field] for field in COST_FIELDS}}
    unknown = [field for field in COST_FIELDS if costs[field] is None]
    if unknown:
        return {
            "purchase_total_minor": purchase_total,
            "costs_total_minor": None,
            "total_landed_minor": None,
            "per_unit_minor": None,
            "breakdown": breakdown,
            "is_complete": False,
            "unknown_costs": unknown,
            "tax_mode": tax_mode,
            "currency": currency,
            "formula_version": FORMULA_VERSION,
        }

    costs_total = sum(costs[field] for field in COST_FIELDS)
    total = purchase_total + costs_total
    return {
        "purchase_total_minor": purchase_total,
        "costs_total_minor": costs_total,
        "total_landed_minor": total,
        "per_unit_minor": _round_half_up_div(total, quantity),
        "breakdown": breakdown,
        "is_complete": True,
        "unknown_costs": [],
        "tax_mode": tax_mode,
        "currency": currency,
        "formula_version": FORMULA_VERSION,
    }


def _not_enough(market_status, reason):
    return {
        "status": "not_enough_data",
        "saving_per_unit_minor": None,
        "saving_percent": None,
        "basis": None,
        "market_status": market_status,
        "confidence": None,
        "reason": reason,
    }


def calculate_savings(*, per_unit_minor, market_median_minor, market_status, offer_currency, market_currency):
    _check_currency("offer_currency", offer_currency)
    _check_currency("market_currency", market_currency)
    if offer_currency != market_currency:
        raise ValueError("валюти пропозиції і ринку не збігаються; конвертація не виконується")
    if market_status not in MARKET_STATUSES:
        raise ValueError(f"market_status має бути один з {', '.join(MARKET_STATUSES)}")
    median = _optional_positive_int("market_median_minor", market_median_minor)
    per_unit = _optional_positive_int("per_unit_minor", per_unit_minor)

    if per_unit is None:
        return _not_enough(market_status, "incomplete_landed_cost")
    if median is None:
        return _not_enough(market_status, "no_market_median")
    if market_status == "insufficient_data":
        return _not_enough(market_status, "insufficient_market_data")

    saving = median - per_unit
    percent = (Decimal(saving) * 100 / Decimal(median)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "status": "calculated",
        "saving_per_unit_minor": saving,
        "saving_percent": float(percent),
        "basis": BASIS,
        "market_status": market_status,
        "confidence": "low" if market_status == "low_confidence" else "normal",
        "reason": None,
    }
