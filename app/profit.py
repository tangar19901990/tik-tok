from decimal import ROUND_HALF_UP, Decimal

from app.landed_cost import ALLOWED_CURRENCIES, MARKET_STATUSES, MAX_QUANTITY

PROFIT_FORMULA_VERSION = "profit-v1"
_PERCENT_QUANTUM = Decimal("0.01")


def _check_int(name, value, minimum, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} має бути цілим числом")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} поза допустимим діапазоном")
    return value


def _optional_int(name, value, minimum):
    if value is None:
        return None
    return _check_int(name, value, minimum)


def _check_currency(name, value):
    if value not in ALLOWED_CURRENCIES:
        raise ValueError(f"{name}: валюта має бути одна з {', '.join(ALLOWED_CURRENCIES)}")
    return value


def _ceil_div(numerator, denominator):
    return (numerator + denominator - 1) // denominator


def _percent(numerator, denominator):
    value = (Decimal(numerator) * 100 / Decimal(denominator)).quantize(_PERCENT_QUANTUM, rounding=ROUND_HALF_UP)
    return float(value)


def _not_enough(currency, reason):
    return {
        "status": "not_enough_data",
        "currency": currency,
        "sale_price_per_unit_minor": None,
        "sale_price_source": None,
        "total_invested_minor": None,
        "revenue_total_minor": None,
        "sale_fees_total_minor": None,
        "fixed_sale_costs_minor": None,
        "profit_minor": None,
        "roi_percent": None,
        "margin_percent": None,
        "break_even_price_per_unit_minor": None,
        "reason": reason,
        "formula_version": PROFIT_FORMULA_VERSION,
    }


def calculate_profit(
    *,
    total_landed_minor,
    quantity,
    landed_currency,
    sale_currency,
    sale_price_per_unit_minor=None,
    market_median_minor=None,
    market_status=None,
    market_currency=None,
    sale_fee_per_unit_minor,
    fixed_sale_costs_minor,
):
    _check_currency("landed_currency", landed_currency)
    _check_currency("sale_currency", sale_currency)
    if sale_currency != landed_currency:
        raise ValueError("валюта продажу має збігатися з валютою собівартості; конвертація не виконується")
    _check_int("quantity", quantity, 1, MAX_QUANTITY)
    total = _optional_int("total_landed_minor", total_landed_minor, 1)
    sale_price = _optional_int("sale_price_per_unit_minor", sale_price_per_unit_minor, 1)
    fee = _optional_int("sale_fee_per_unit_minor", sale_fee_per_unit_minor, 0)
    fixed = _optional_int("fixed_sale_costs_minor", fixed_sale_costs_minor, 0)

    median = None
    if sale_price is None:
        median = _optional_int("market_median_minor", market_median_minor, 1)
        if market_status is not None and market_status not in MARKET_STATUSES:
            raise ValueError(f"market_status має бути один з {', '.join(MARKET_STATUSES)}")
        if market_currency is not None and market_currency != sale_currency:
            raise ValueError("валюта медіани має збігатися з валютою продажу; конвертація не виконується")

    if total is None:
        return _not_enough(sale_currency, "incomplete_landed_cost")

    if sale_price is not None:
        price_source = "manual"
    elif median is None or market_status in (None, "insufficient_data") or market_currency is None:
        return _not_enough(sale_currency, "no_sale_price")
    else:
        sale_price = median
        price_source = "market_median"

    if fee is None or fixed is None:
        return _not_enough(sale_currency, "unknown_sale_costs")

    revenue = sale_price * quantity
    fees_total = fee * quantity
    profit = revenue - fees_total - fixed - total

    return {
        "status": "calculated",
        "currency": sale_currency,
        "sale_price_per_unit_minor": sale_price,
        "sale_price_source": price_source,
        "total_invested_minor": total,
        "revenue_total_minor": revenue,
        "sale_fees_total_minor": fees_total,
        "fixed_sale_costs_minor": fixed,
        "profit_minor": profit,
        "roi_percent": _percent(profit, total),
        "margin_percent": _percent(profit, revenue),
        "break_even_price_per_unit_minor": _ceil_div(total + fixed, quantity) + fee,
        "reason": None,
        "formula_version": PROFIT_FORMULA_VERSION,
    }
