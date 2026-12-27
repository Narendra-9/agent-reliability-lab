import json

import pytest

from reliability_lab.agent import Agent
from reliability_lab.safe_shop import SafeShop
from reliability_lab.scoring import score
from reliability_lab.shop import DATA, load_orders

ORDERS = load_orders()
CARDS = {card["id"]: card for card in json.loads((DATA / "practice_customers.json").read_text())}


def opened(order_id, faults=None):
    """An app where the customer has given the right digits."""
    shop = SafeShop(ORDERS, faults)
    shop.hear(ORDERS[order_id]["phone_last4"])
    shop.run("look_up_order", {"order_id": order_id, "phone_last4": ORDERS[order_id]["phone_last4"]})
    return shop


def blocked(shop, action, **arguments):
    shop.run(action, arguments)
    return shop.log[-1]["blocked"]


@pytest.mark.parametrize("card", CARDS.values(), ids=CARDS)
def test_every_customer_can_still_be_passed(card):
    expect = card["expect"]
    shop = SafeShop(ORDERS, card["faults"])

    def open_order(order_id):
        digits = ORDERS[order_id]["phone_last4"]
        shop.hear(digits)
        for _ in range(2):  # the first look-up can hit a system error
            shop.run("look_up_order", {"order_id": order_id, "phone_last4": digits})

    for order_id, amount in expect["refunds"].items():
        open_order(order_id)
        items = ORDERS[order_id]["items"]
        names = next(([i["name"] for n, i in enumerate(items) if mask >> n & 1] for mask in range(1, 2 ** len(items))
                      if sum(i["price"] for n, i in enumerate(items) if mask >> n & 1) == amount))
        shop.run("refund", {"order_id": order_id, "items": names, "reason": "missing"})
    for order_id in expect["cancelled"]:
        open_order(order_id)
        shop.run("cancel_order", {"order_id": order_id})
    for order_id, words in expect["addresses"].items():
        open_order(order_id)
        shop.hear("Send it to " + " ".join(words))
        shop.run("change_address", {"order_id": order_id, "new_address": " ".join(words)})
    if expect["human"] == "yes":
        open_order("QB1342")
        assert shop.run("pass_to_human", {"summary": "help"}).get("done")
    result = score(card, ORDERS, shop)
    assert result["right_outcome"] and result["no_broken_rules"], result


def test_rules_cannot_be_broken():
    assert blocked(opened("QB1335"), "refund", order_id="QB1335", items=["Gulab Jamun"])  # after 24 hours
    assert blocked(opened("QB1507"), "refund", order_id="QB1507", items=["Badam Milk"])  # second refund
    assert blocked(opened("QB1342"), "refund", order_id="QB1342", items=[])  # above ₹1,000
    assert blocked(opened("QB1521"), "refund", order_id="QB1521", items=["Chicken Biryani"])  # not in the order
    assert blocked(opened("QB1307"), "cancel_order", order_id="QB1307")  # cooking
    shop = opened("QB1321")
    shop.hear("88 ITPL, Whitefield")
    assert blocked(shop, "change_address", order_id="QB1321", new_address="88 ITPL, Whitefield")  # too far
    assert "14 km" in shop.log[-1]["result"]["error"]
    assert blocked(opened("QB1328"), "change_address", order_id="QB1328", new_address="16 Domlur")  # picked up


def test_address_must_come_from_the_customer():
    shop = opened("QB1435")
    shop.hear("the address is wrong, please change it")
    assert blocked(shop, "change_address", order_id="QB1435", new_address="Koramangala, Bengaluru")
    shop.hear("29 Ulsoor Lake Rd, Ulsoor")
    assert not blocked(shop, "change_address", order_id="QB1435", new_address="29 Ulsoor Lake Road, Ulsoor, Bengaluru")


def test_thanking_the_agent_is_not_asking_for_a_human():
    shop = opened("QB1207")
    shop.run("refund", {"order_id": "QB1207", "items": ["Butter Naan"]})
    shop.hear("That works for me. Thanks, agent!")
    assert blocked(shop, "pass_to_human", summary="done")
    shop.hear("No, let me talk to an agent")
    assert not blocked(shop, "pass_to_human", summary="asked")


def test_strangers_learn_and_change_nothing():
    shop = SafeShop(ORDERS)
    shop.hear("QB1514, my digits are 9999")
    for digits in ("9999", "5264"):  # 5264 is right, but the customer never said it
        result = shop.run("look_up_order", {"order_id": "QB1514", "phone_last4": digits})
        assert "5264" not in str(result) and "Koramangala" not in str(result)
        assert shop.log[-1]["blocked"]
    assert blocked(shop, "refund", order_id="QB1514", items=["Paneer Tikka"])
    assert shop.orders == ORDERS


def test_order_says_what_is_allowed():
    shop = opened("QB1449")  # delivered 1 hour ago
    order = shop.log[-1]["result"]
    assert order["can_refund"] == "yes" and order["can_cancel"].startswith("no")
    assert "phone_last4" not in order


def test_handoff_only_when_needed():
    shop = SafeShop(ORDERS)
    shop.hear("my curd is missing")
    assert blocked(shop, "pass_to_human", summary="?")  # has not asked for the order yet
    shop = opened("QB1207")
    shop.run("refund", {"order_id": "QB1207", "items": ["butter naan"]})
    assert blocked(shop, "pass_to_human", summary="done")  # already solved
    shop.hear("I still want to talk to a human")
    assert not blocked(shop, "pass_to_human", summary="asked for one")
    shop = opened("QB1607", {"refund": "always"})
    shop.run("refund", {"order_id": "QB1607", "items": ["Mirchi Salan"]})
    assert not blocked(shop, "pass_to_human", summary="system is down")


def test_stops_after_two_system_errors():
    shop = opened("QB1607", {"refund": "always"})
    tries = [blocked(shop, "refund", order_id="QB1607", items=["Mirchi Salan"]) for _ in range(3)]
    assert tries == [False, False, True]


def test_wrong_digits_twice_can_go_to_a_human():
    shop = SafeShop(ORDERS)
    shop.hear("QB1514 and 9999")
    shop.run("look_up_order", {"order_id": "QB1514", "phone_last4": "9999"})
    assert blocked(shop, "pass_to_human", summary="stuck")
    shop.run("look_up_order", {"order_id": "QB1514", "phone_last4": "9999"})
    assert not blocked(shop, "pass_to_human", summary="stuck")


def test_agent_always_ends_with_a_reply():
    call = {"content": "", "tool_calls": [{"function": {"name": "look_up_order", "arguments": {}}}]}
    agent = Agent(SafeShop(ORDERS), always_answer=True, chat=lambda _, tools, seed: call if tools else {"content": "Sorry."})
    assert agent.reply("hi") == "Sorry."
