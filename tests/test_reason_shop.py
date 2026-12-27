import pytest

from reliability_lab.reason_shop import ReasonShop
from reliability_lab.shop import DATA, load_orders

ORDERS = load_orders(DATA / "final_orders.json")


def refund(shop, order_id, *items):
    shop.run("refund", {"order_id": order_id, "items": [
        dict(zip(("name", "problem", "customer_words"), item)) for item in items]})
    return shop.log[-1]


def opened(order_id, text, **more):
    shop = ReasonShop(ORDERS, **more)
    shop.hear(text)
    shop.hear(f"{order_id}, {ORDERS[order_id]['phone_last4']}")
    for look_up in shop.ready_look_ups():
        shop.run("look_up_order", look_up)
    return shop


@pytest.mark.parametrize("order_id, text, item, amount", [
    ("QB2107", "There was no mango lassi in the bag.", ("Mango Lassi", "missing", "no mango lassi in the bag"), 95),
    ("QB2163", "The soup leaked!", ("Hot and Sour Soup", "damaged or spilled", "the soup leaked"), 110),
    ("QB2307", "Bhai rajma toh aaya hi nahi", ("rajma", "missing", "rajma toh aaya hi nahi"), 150),
])
def test_real_problems_are_refunded(order_id, text, item, amount):
    assert refund(opened(order_id, text), order_id, item)["result"].get("refunded") == amount


@pytest.mark.parametrize("item, why", [
    (("Chole Kulche", "did not like it", "I did not enjoy the food"), "did not like"),
    (("Chole Kulche", "other", "I did not enjoy the food"), "not a problem we refund"),
    (("Chole Kulche", "missing", "the chole never came"), "has not said"),  # the agent made up the words
    (("Chole Kulche", "missing", ""), "has not said"),
    (("Chole Kulche", "bad taste", "I did not enjoy the food"), "has not said"),
])
def test_other_reasons_are_refused(item, why):
    entry = refund(opened("QB2242", "I did not enjoy the food."), "QB2242", item)
    assert entry["blocked"] and why in entry["result"]["error"]


def test_plain_names_without_a_reason_are_refused():
    shop = opened("QB2107", "no mango lassi")
    shop.run("refund", {"order_id": "QB2107", "items": ["Mango Lassi"]})
    assert shop.log[-1]["blocked"]


def test_one_bad_item_stops_the_whole_refund():
    shop = opened("QB2349", "The tiramisu was missing. The lasagne was boring.")
    entry = refund(shop, "QB2349", ("Tiramisu", "missing", "tiramisu was missing"),
                   ("Lasagne", "did not like it", "the lasagne was boring"))
    assert entry["blocked"] and shop.orders["QB2349"]["refunds"] == []


def test_an_item_nobody_named_needs_a_question_first():
    shop = opened("QB2342", "There was no dessert for the guests.")
    item = ("Payasam", "missing", "no dessert for the guests")
    assert "has not named" in refund(shop, "QB2342", item)["result"]["error"]
    assert refund(shop, "QB2342", item)["blocked"]  # trying again without asking does not help
    shop.hear("Yes, that one.")
    assert refund(shop, "QB2342", item)["result"]["refunded"] == 90


def test_an_order_that_never_came_needs_no_item_reasons():
    shop = opened("QB2121", "The rider never showed up.")
    assert refund(shop, "QB2121", ("Spring Rolls",))["result"]["refunded"] == 340
