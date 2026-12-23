"""Field rules shared by the parsers. An invalid value becomes None."""

import re
from datetime import date

# At most 9 digits, so the values always fit in an SQLite integer.
QUANTITY = re.compile(r"[0-9]{1,9}")
PRICE = re.compile(r"([0-9]{1,9})\.([0-9]{2})")
BRL = re.compile(r"R\$ ([0-9]{1,3}(?:\.[0-9]{3}){0,2}),([0-9]{2})")
DATE_BR = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{4})")


def parse_date(value: str) -> date | None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    # fromisoformat also accepts other forms, such as 20260131.
    return parsed if parsed.isoformat() == value else None


def parse_date_br(value: str) -> date | None:
    match = DATE_BR.fullmatch(value)
    return parse_date(f"{match[3]}-{match[2]}-{match[1]}") if match else None


def parse_quantity(value: str) -> int | None:
    return int(value) or None if QUANTITY.fullmatch(value) else None


def parse_price(value: str) -> int | None:
    match = PRICE.fullmatch(value)
    return int(match[1]) * 100 + int(match[2]) if match else None


def parse_brl(value: str) -> int | None:
    match = BRL.fullmatch(value)
    if match is None:
        return None
    return int(match[1].replace(".", "")) * 100 + int(match[2]) or None


def show(value: str) -> str:
    """Quote a value from the file, cutting very long ones."""
    return repr(value if len(value) <= 40 else f"{value[:40]}...")
