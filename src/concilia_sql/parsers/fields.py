"""Field rules shared by the parsers. An invalid value becomes None."""

import re
from datetime import date

# At most 9 digits, so the values always fit in an SQLite integer.
QUANTITY = re.compile(r"[0-9]{1,9}")
PRICE = re.compile(r"([0-9]{1,9})\.([0-9]{2})")


def parse_date(value: str) -> date | None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    # fromisoformat also accepts other forms, such as 20260131.
    return parsed if parsed.isoformat() == value else None


def parse_quantity(value: str) -> int | None:
    return int(value) or None if QUANTITY.fullmatch(value) else None


def parse_price(value: str) -> int | None:
    match = PRICE.fullmatch(value)
    return int(match[1]) * 100 + int(match[2]) if match else None


def show(value: str) -> str:
    """Quote a value from the file, cutting very long ones."""
    return repr(value if len(value) <= 40 else f"{value[:40]}...")
