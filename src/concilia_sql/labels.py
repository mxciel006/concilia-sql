"""Portuguese texts that explain the results to the person who reads them."""

from datetime import UTC, datetime
from typing import Any

SEVERITY_LABELS = {"high": "Alta", "medium": "Média", "low": "Baixa"}

RULE_LABELS = {
    "missing_delivery": "Sem entrega",
    "missing_payment": "Sem pagamento",
    "quantity_mismatch": "Quantidade divergente",
    "amount_mismatch": "Valor divergente",
    "delivery_without_order": "Entrega sem pedido",
    "payment_without_order": "Pagamento sem pedido",
    "duplicate_payment": "Possível pagamento repetido",
}

BATCH_LABELS = {
    "running": "Em andamento",
    "completed": "Concluído",
    "failed": "Falhou",
}

AGE_LABELS = {"0-2": "0 a 2", "3-7": "3 a 7", "8+": "8 ou mais"}


def format_time(moment: str) -> str:
    """Show a date saved by the program, always in UTC."""
    return f"{datetime.fromisoformat(moment).astimezone(UTC):%d/%m/%Y %H:%M}"


def format_percent(value: float) -> str:
    return f"{value:.1f}%".replace(".", ",")


def format_brl(cents: int) -> str:
    reais = f"{cents // 100:,}".replace(",", ".")
    return f"R$ {reais},{cents % 100:02d}"


def describe(rule_code: str, details: dict[str, Any]) -> str:
    """Explain one exception with the values saved when it was found.

    The text can contain values from the input files, so it must be escaped
    like any other untrusted text.
    """
    match rule_code:
        case "missing_delivery":
            return f"Pedido de {format_brl(details['total_cents'])} sem entrega"
        case "missing_payment":
            return f"Pedido de {format_brl(details['total_cents'])} sem pagamento"
        case "quantity_mismatch":
            return "; ".join(
                f"{item['sku']}: pedido {item['ordered']}, entregue {item['delivered']}"
                for item in details["items"]
            )
        case "amount_mismatch":
            total = format_brl(details["total_cents"])
            return f"Pedido de {total}, pago {format_brl(details['paid_cents'])}"
        case "delivery_without_order":
            return f"O pedido {details['order_number']} não existe"
        case "payment_without_order":
            amount = format_brl(details["amount_cents"])
            return f"Pago {amount}, mas o pedido {details['order_number']} não existe"
        case "duplicate_payment":
            amount = format_brl(details["amount_cents"])
            return (
                f"Mesmo valor ({amount}) do comprovante {details['previous_receipt']},"
                f" com {details['days_apart']} dia(s) de diferença"
            )
    raise ValueError(f"Unknown rule code: {rule_code}")
