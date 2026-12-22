"""Read and validate the deliveries XML."""

from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from concilia_sql.models import Delivery, DeliveryItem
from concilia_sql.parsers import FileProblem, InvalidFileError
from concilia_sql.parsers.fields import parse_date, parse_quantity, show


def parse_deliveries_xml(content: bytes) -> list[Delivery]:
    """Return the deliveries, or raise InvalidFileError with all problems at once."""
    root = _parse_root(content)
    if root.tag != "deliveries":
        raise InvalidFileError(
            [FileProblem(f"O elemento principal é {show(root.tag)}, não 'deliveries'.")]
        )

    deliveries: dict[str, Delivery] = {}
    problems: list[FileProblem] = []
    for position, node in enumerate(root, 1):
        delivery, messages = _read_delivery(node)
        if delivery and delivery.delivery_code in deliveries:
            messages.append("Código de entrega repetido no arquivo.")
        elif delivery:
            deliveries[delivery.delivery_code] = delivery

        # ElementTree does not keep line numbers, so the code is the reference.
        code = (node.get("code") or "").strip()
        place = f"Entrega {show(code)}" if code else f"Entrega na posição {position}"
        problems.extend(FileProblem(f"{place}: {message}") for message in messages)

    if not deliveries and not problems:
        problems.append(FileProblem("O arquivo não tem nenhuma entrega."))
    if problems:
        raise InvalidFileError(problems)
    return list(deliveries.values())


def _parse_root(content: bytes) -> Element:
    try:
        # Without a DTD there are no entities, so the file cannot expand itself
        # to fill the memory or read other files from the computer.
        return fromstring(content, forbid_dtd=True)
    except DefusedXmlException as error:
        problem = FileProblem("O XML declara DTD ou entidades, o que não é permitido.")
        raise InvalidFileError([problem]) from error
    except ParseError as error:
        problem = FileProblem(f"XML malformado ({error}).", error.position[0])
        raise InvalidFileError([problem]) from error
    except (LookupError, ValueError) as error:
        problem = FileProblem("A codificação do XML não é aceita. Use UTF-8.")
        raise InvalidFileError([problem]) from error


def _read_delivery(node: Element) -> tuple[Delivery | None, list[str]]:
    """Return the delivery, or None and what is wrong with it."""
    if node.tag != "delivery":
        return None, [f"Elemento inesperado: {show(node.tag)}."]

    messages: list[str] = []
    code = (node.get("code") or "").strip()
    if not code:
        messages.append("Atributo code ausente ou vazio.")
    order_number = _read_text(node, "order_number", messages)
    date_text = _read_text(node, "delivered_on", messages)
    delivered_on = parse_date(date_text)
    if date_text and delivered_on is None:
        messages.append(
            f"Data inválida em delivered_on: {show(date_text)}."
            " Use o formato 2026-01-31."
        )
    items = _read_items(node, messages)

    if messages:
        return None, messages
    return Delivery(code, order_number, delivered_on, items), []


def _read_text(node: Element, name: str, messages: list[str]) -> str:
    found = node.findall(name)
    text = (found[0].text or "").strip() if found else ""
    if len(found) > 1:
        messages.append(f"Elemento {name} repetido.")
    elif not text:
        messages.append(f"Elemento {name} ausente ou vazio.")
    return text


def _read_items(node: Element, messages: list[str]) -> tuple[DeliveryItem, ...]:
    items: dict[str, DeliveryItem] = {}
    nodes = node.findall("items/item")
    if not nodes:
        messages.append("A entrega não tem nenhum item.")
    for item in nodes:
        sku = (item.get("sku") or "").strip()
        quantity_text = (item.get("quantity") or "").strip()
        quantity = parse_quantity(quantity_text)
        if not sku:
            messages.append("Item sem o atributo sku.")
        elif sku in items:
            messages.append(f"Item {show(sku)} repetido.")
        elif quantity is None:
            messages.append(
                f"Quantidade inválida no item {show(sku)}: {show(quantity_text)}."
                " Use um número inteiro maior que zero."
            )
        else:
            items[sku] = DeliveryItem(sku, quantity)
    return tuple(items.values())
