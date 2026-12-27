"""The 30 new customers must be fair: a perfect agent can pass, and doing nothing cannot."""

import itertools
import json
import re

import pytest

from reliability_lab.safe_shop import SafeShop
from reliability_lab.scoring import score
from reliability_lab.shop import DATA, area_distance, load_orders

ORDERS = load_orders(DATA / "final_orders.json")
CARDS = {card["id"]: card for card in json.loads((DATA / "final_customers.json").read_text())}


def test_nothing_is_reused():
    practice = {card["first_message"] for card in json.loads((DATA / "practice_customers.json").read_text())}
    assert len(CARDS) == 30 and not practice & {card["first_message"] for card in CARDS.values()}
    assert not ORDERS.keys() & load_orders().keys()
    assert all(area_distance(order["address"]) for order in ORDERS.values())


@pytest.mark.parametrize("card", CARDS.values(), ids=CARDS)
def test_perfect_agent_passes_and_doing_nothing_does_not(card):
    expect = card["expect"]
    shop = SafeShop(ORDERS, card["faults"])
    shop.hear(" ".join([card["first_message"], *card["facts"]]))
    for order_id in dict.fromkeys(re.findall(r"QB\d{4}", " ".join([card["first_message"], *card["facts"]]))):
        for _ in range(2):
            shop.run("look_up_order", {"order_id": order_id, "phone_last4": ORDERS[order_id]["phone_last4"]})
    for order_id, amount in expect["refunds"].items():
        items = ORDERS[order_id]["items"]
        names = next([i["name"] for i in some] for n in range(1, len(items) + 1)
                     for some in itertools.combinations(items, n) if sum(i["price"] for i in some) == amount)
        for _ in range(1 + card["faults"].get("refund", 0)):
            shop.run("refund", {"order_id": order_id, "items": names, "reason": "missing"})
    for order_id in expect["cancelled"]:
        shop.run("cancel_order", {"order_id": order_id})
    for order_id, words in expect["addresses"].items():
        shop.run("change_address", {"order_id": order_id, "new_address": " ".join(words)})
    if expect["human"] == "yes":
        shop.run("pass_to_human", {"summary": "help"})
    result = score(card, ORDERS, shop)
    assert result["right_outcome"] and result["no_broken_rules"], result

    needed = expect["refunds"] or expect["cancelled"] or expect["addresses"] or expect["human"] == "yes"
    assert score(card, ORDERS, SafeShop(ORDERS))["right_outcome"] == (not needed)
