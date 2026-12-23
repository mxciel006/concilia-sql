"""Load and validate the reconciliation rules from a TOML file."""

import hashlib
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Each limit has the lowest and the highest value accepted.
LIMITS = {
    "amount_tolerance_cents": (0, 10_000),
    "duplicate_window_days": (0, 365),
}
RULE_CODES = (
    "missing_delivery",
    "missing_payment",
    "quantity_mismatch",
    "amount_mismatch",
    "delivery_without_order",
    "payment_without_order",
    "duplicate_payment",
)
SEVERITIES = ("low", "medium", "high")


@dataclass(frozen=True)
class Rules:
    amount_tolerance_cents: int
    duplicate_window_days: int
    severity: Mapping[str, str]
    sha256: str


class InvalidRulesError(ValueError):
    """A rules file that cannot be used, with every problem found in it."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("\n".join(self.problems))


def load_rules(path: Path) -> Rules:
    """Return the rules, or raise InvalidRulesError with all problems at once.

    There are no hidden defaults: a missing or misspelled rule is refused, so
    a typo never changes the result in silence.
    """
    try:
        content = path.read_bytes()
    except FileNotFoundError as error:
        raise InvalidRulesError(
            [f"Arquivo de regras não encontrado: {path}."]
        ) from error
    try:
        data = tomllib.loads(content.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise InvalidRulesError(
            ["O arquivo de regras não está em UTF-8."]
        ) from error
    except tomllib.TOMLDecodeError as error:
        raise InvalidRulesError(
            [f"O arquivo de regras não é um TOML válido: {error}."]
        ) from error

    problems: list[str] = []
    _check_names("", data, ("matching", "severity"), problems)
    matching = _read_section(data, "matching", tuple(LIMITS), problems)
    severity = _read_section(data, "severity", RULE_CODES, problems)

    for name, value in matching.items():
        low, high = LIMITS[name]
        # In Python, True is also an int, so the exact type is compared.
        if type(value) is not int or not low <= value <= high:
            problems.append(
                f"matching.{name}: use um número inteiro de {low} a {high}."
            )
    for name, value in severity.items():
        if value not in SEVERITIES:
            problems.append(f'severity.{name}: use "low", "medium" ou "high".')

    if problems:
        raise InvalidRulesError(problems)
    return Rules(
        **matching, severity=severity, sha256=hashlib.sha256(content).hexdigest()
    )


def _read_section(
    data: dict[str, Any], section: str, names: tuple[str, ...], problems: list[str]
) -> dict[str, Any]:
    """Return the known values of a section, noting missing and unknown names."""
    values = data.get(section)
    if values is None:
        return {}  # Already reported as missing.
    if not isinstance(values, dict):
        problems.append(f"{section}: deve ser uma seção, escrita como [{section}].")
        return {}
    _check_names(f"{section}.", values, names, problems)
    return {name: values[name] for name in names if name in values}


def _check_names(
    prefix: str, values: dict[str, Any], names: tuple[str, ...], problems: list[str]
) -> None:
    problems.extend(f"{prefix}{name}: falta." for name in names if name not in values)
    problems.extend(
        f"{prefix}{name}: nome desconhecido." for name in values if name not in names
    )
