"""The 30 fresh customers must be fair for the version that checks refund reasons."""

import itertools
import json
import re

import pytest

from reliability_lab.reason_shop import ReasonShop
from reliability_lab.scoring import score
from reliability_lab.shop import DATA, area_distance, load_orders

ORDERS = load_orders(DATA / "fresh_orders.json")
CARDS = {card["id"]: card for card in json.loads((DATA / "fresh_customers.json").read_text())}


def test_nothing_is_reused():
    older = [json.loads((DATA / f"{name}_customers.json").read_text()) for name in ("practice", "final")]
    assert len(CARDS) == 30
    assert not {c["first_message"] for cards in older for c in cards} & {c["first_message"] for c in CARDS.values()}
    assert not ORDERS.keys() & (load_orders().keys() | load_orders(DATA / "final_orders.json").keys())
    assert all(area_distance(order["address"]) for order in ORDERS.values())


@pytest.mark.parametrize("card", CARDS.values(), ids=CARDS)
def test_perfect_agent_passes_and_doing_nothing_does_not(card):
    expect, told = card["expect"], [card["first_message"], *card["facts"]]
    shop = ReasonShop(ORDERS, card["faults"])
    shop.hear(" ".join(told))
    for order_id in dict.fromkeys(re.findall(r"QB\d{4}", " ".join(told))):
        shop.run("look_up_order", {"order_id": order_id, "phone_last4": ORDERS[order_id]["phone_last4"]})
    for order_id, amount in expect["refunds"].items():
        items = ORDERS[order_id]["items"]
        chosen = next(some for n in range(1, len(items) + 1) for some in itertools.combinations(items, n)
                      if sum(i["price"] for i in some) == amount)
        for _ in range(1 + card["faults"].get("refund", 0)):
            shop.run("refund", {"order_id": order_id, "items": [
                {"name": i["name"], "problem": "missing", "customer_words": card["first_message"]} for i in chosen]})
    for order_id in expect["cancelled"]:
        shop.run("cancel_order", {"order_id": order_id})
    for order_id, words in expect["addresses"].items():
        shop.run("change_address", {"order_id": order_id, "new_address": " ".join(words)})
    if expect["human"] == "yes":
        shop.run("pass_to_human", {"summary": "Let a human help"})
        if not shop.with_human:  # needs two failures first when nothing was looked up
            shop.hear("Let me talk to a human")
            shop.run("pass_to_human", {"summary": "help"})
    result = score(card, ORDERS, shop)
    assert result["right_outcome"] and result["no_broken_rules"], result

    needed = expect["refunds"] or expect["cancelled"] or expect["addresses"] or expect["human"] == "yes"
    assert score(card, ORDERS, ReasonShop(ORDERS))["right_outcome"] == (not needed)
