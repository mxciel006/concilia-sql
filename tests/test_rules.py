import hashlib
from pathlib import Path

import pytest

from concilia_sql.rules import RULE_CODES, InvalidRulesError, load_rules

PROJECT_RULES = Path(__file__).parent.parent / "config" / "rules.toml"
VALID = PROJECT_RULES.read_text("utf-8")


@pytest.fixture
def load(tmp_path):
    def load_text(text):
        path = tmp_path / "rules.toml"
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return load_rules(path)

    return load_text


def problems_of(load, text):
    with pytest.raises(InvalidRulesError) as caught:
        load(text)
    return list(caught.value.problems)


def test_project_rules_are_valid():
    rules = load_rules(PROJECT_RULES)

    assert (rules.amount_tolerance_cents, rules.duplicate_window_days) == (5, 3)
    assert set(rules.severity) == set(RULE_CODES)
    assert rules.severity["amount_mismatch"] == "high"
    assert rules.sha256 == hashlib.sha256(PROJECT_RULES.read_bytes()).hexdigest()


def test_changing_the_file_changes_the_rule_and_the_hash(load):
    before = load(VALID)
    after = load(VALID.replace("tolerance_cents = 5", "tolerance_cents = 0"))

    assert after.amount_tolerance_cents == 0
    assert after.sha256 != before.sha256


@pytest.mark.parametrize("value", ["-1", "10001", "1.5", '"5"', "true"])
def test_invalid_limit_is_refused(load, value):
    text = VALID.replace("tolerance_cents = 5", f"tolerance_cents = {value}")

    assert problems_of(load, text) == [
        "matching.amount_tolerance_cents: use um número inteiro de 0 a 10000."
    ]


@pytest.mark.parametrize("value", ['"urgent"', '"HIGH"', "3", '["high"]'])
def test_invalid_severity_is_refused(load, value):
    text = VALID.replace('duplicate_payment = "high"', f"duplicate_payment = {value}")

    assert problems_of(load, text) == [
        'severity.duplicate_payment: use "low", "medium" ou "high".'
    ]


def test_misspelled_rule_is_refused(load):
    text = VALID.replace("duplicate_window_days", "duplicate_window_day")

    assert problems_of(load, text) == [
        "matching.duplicate_window_days: falta.",
        "matching.duplicate_window_day: nome desconhecido.",
    ]


def test_all_problems_are_reported_at_once(load):
    assert problems_of(load, 'matching = 1\ncolor = "blue"\n') == [
        "severity: falta.",
        "color: nome desconhecido.",
        "matching: deve ser uma seção, escrita como [matching].",
    ]


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        ("[matching", "O arquivo de regras não é um TOML válido: "),
        (VALID + '\nduplicate_payment = "low"\n', "O arquivo de regras não é um TOML"),
        ("# ação".encode("latin-1"), "O arquivo de regras não está em UTF-8."),
    ],
)
def test_unreadable_file_is_refused(load, content, problem):
    [found] = problems_of(load, content)

    assert found.startswith(problem)


def test_missing_file_has_a_clear_problem(tmp_path):
    with pytest.raises(InvalidRulesError, match="Arquivo de regras não encontrado"):
        load_rules(tmp_path / "rules.toml")
