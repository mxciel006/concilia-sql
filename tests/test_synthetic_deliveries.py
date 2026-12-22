import hashlib
import xml.etree.ElementTree as ET
from collections import Counter

import pytest

from concilia_sql.synthetic.deliveries import (
    ANOMALIES,
    generate_deliveries,
    write_deliveries_xml,
)
from concilia_sql.synthetic.orders import generate_orders


@pytest.fixture(scope="module")
def orders():
    return generate_orders(count=200, seed=42)


@pytest.fixture(scope="module")
def generated(orders):
    return generate_deliveries(orders, seed=42)


def differences(order, deliveries):
    """Delivered minus ordered, per SKU, leaving out what matches."""
    balance = Counter()
    for delivery in deliveries:
        if delivery.order_number == order.order_number:
            for item in delivery.items:
                balance[item.sku] += item.quantity
    for item in order.items:
        balance[item.sku] -= item.quantity
    return {sku: quantity for sku, quantity in balance.items() if quantity}


def test_each_order_has_exactly_the_planted_problem(orders, generated):
    deliveries, anomalies = generated
    delivered_numbers = {delivery.order_number for delivery in deliveries}

    for order in orders:
        ordered = {item.sku for item in order.items}
        found = differences(order, deliveries)
        match anomalies.get(order.order_number):
            case None:
                assert found == {}
            case "missing_delivery" | "unknown_order":
                assert order.order_number not in delivered_numbers
            case "missing_quantity":
                assert order.order_number in delivered_numbers
                assert len(found) == 1 and min(found.values()) < 0
            case "extra_quantity":
                assert len(found) == 1 and max(found.values()) > 0
                assert set(found) <= ordered
            case "unordered_item":
                assert len(found) == 1 and max(found.values()) > 0
                assert not set(found) & ordered


def test_every_kind_of_problem_appears_equally(generated):
    _, anomalies = generated

    assert Counter(anomalies.values()) == dict.fromkeys(ANOMALIES, 8)


def test_unknown_orders_are_only_the_planted_ones(orders, generated):
    deliveries, anomalies = generated
    known = {order.order_number for order in orders}

    unknown = [d for d in deliveries if d.order_number not in known]

    assert len(unknown) == list(anomalies.values()).count("unknown_order")


def test_some_correct_orders_arrive_in_two_deliveries(generated):
    deliveries, anomalies = generated
    per_order = Counter(delivery.order_number for delivery in deliveries)

    split = {number for number, total in per_order.items() if total == 2}

    assert split and not split & set(anomalies)


def test_deliveries_respect_the_database_rules(orders, generated):
    deliveries, _ = generated
    ordered_on = {order.order_number: order.ordered_on for order in orders}

    assert len({d.delivery_code for d in deliveries}) == len(deliveries)
    for delivery in deliveries:
        skus = [item.sku for item in delivery.items]
        assert skus and len(skus) == len(set(skus))
        assert all(item.quantity > 0 for item in delivery.items)
        if delivery.order_number in ordered_on:
            assert delivery.delivered_on > ordered_on[delivery.order_number]


def test_xml_is_valid_and_keeps_every_value(generated, tmp_path):
    deliveries, _ = generated
    path = tmp_path / "deliveries.xml"

    write_deliveries_xml(deliveries, path)

    root = ET.parse(path).getroot()
    assert root.tag == "deliveries"
    assert [
        (
            node.get("code"),
            node.findtext("order_number"),
            node.findtext("delivered_on"),
            [
                (item.get("sku"), int(item.get("quantity")))
                for item in node.iterfind("items/item")
            ],
        )
        for node in root.iterfind("delivery")
    ] == [
        (
            delivery.delivery_code,
            delivery.order_number,
            delivery.delivered_on.isoformat(),
            [(item.sku, item.quantity) for item in delivery.items],
        )
        for delivery in deliveries
    ]


def test_file_is_the_same_on_every_system_and_python_version(orders, tmp_path):
    path = tmp_path / "deliveries.xml"

    write_deliveries_xml(generate_deliveries(orders, seed=42)[0], path)

    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "2fc5605ff0e163a7a92e3be89d1567815549b631b4013462404733fc642e60d6"
    )


@pytest.mark.parametrize("count", [1, 4])
def test_few_orders_have_no_problem(count):
    orders = generate_orders(count=count, seed=42)

    deliveries, anomalies = generate_deliveries(orders, seed=42)

    assert anomalies == {}
    assert all(differences(order, deliveries) == {} for order in orders)
