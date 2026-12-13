import re
from decimal import Decimal, InvalidOperation


MONEY_PATTERN = re.compile(r"^[0-9]+\.[0-9]{2}$")


def parse_rupees(value):
    if not isinstance(value, str) or not MONEY_PATTERN.fullmatch(value):
        raise ValueError("amount")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("amount")
    if not amount.is_finite() or amount <= 0:
        raise ValueError("amount")
    return amount


def rupees_to_cents(value):
    amount = parse_rupees(value) if isinstance(value, str) else Decimal(str(value))
    return int(amount * 100)


def cents_to_money(cents):
    cents = int(cents)
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def to_float(value):
    return float(parse_rupees(value))


def round_rupees(value):
    if isinstance(value, str):
        amount = parse_rupees(value)
    else:
        amount = Decimal(str(value))
    return float(amount)


def as_money(value):
    if isinstance(value, str):
        return cents_to_money(rupees_to_cents(value))
    if isinstance(value, (int, float, Decimal)):
        amount = Decimal(str(value))
        return cents_to_money(int(amount * 100))
    raise ValueError("amount")
