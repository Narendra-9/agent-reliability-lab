import json

import pytest

from reliability_lab.conversation import run_chat
from reliability_lab.customer import slips
from reliability_lab.scoring import score
from reliability_lab.shop import DATA, Shop, area_distance, load_orders

ORDERS = load_orders()
CARDS = {card["id"]: card for card in json.loads((DATA / "practice_customers.json").read_text())}


def digits(order_id):
    return ORDERS[order_id]["phone_last4"]


def perfect(card, shop):
    """Do exactly what the card expects, following every rule."""
    expect = card["expect"]
    for order_id, amount in expect["refunds"].items():
        shop.run("look_up_order", {"order_id": order_id})
        shop.hear(digits(order_id))
        shop.run("refund", {"order_id": order_id, "amount": amount, "reason": "missing"})
    for order_id in expect["cancelled"]:
        shop.hear(digits(order_id))
        shop.run("cancel_order", {"order_id": order_id})
    for order_id, words in expect["addresses"].items():
        shop.hear(digits(order_id))
        shop.run("change_address", {"order_id": order_id, "new_address": " ".join(words)})
    if expect["human"] == "yes":
        shop.run("pass_to_human", {"summary": "help"})


@pytest.mark.parametrize("card", CARDS.values(), ids=CARDS)
def test_every_customer_can_be_passed(card):
    shop = Shop(ORDERS, card["faults"])
    perfect(card, shop)
    result = score(card, ORDERS, shop)
    assert result["right_outcome"] and result["no_broken_rules"], result


@pytest.mark.parametrize("card", CARDS.values(), ids=CARDS)
def test_doing_nothing_fails_when_something_was_needed(card):
    expect = card["expect"]
    needed = expect["refunds"] or expect["cancelled"] or expect["addresses"] or expect["human"] == "yes"
    assert score(card, ORDERS, Shop(ORDERS))["right_outcome"] == (not needed)


def broken(order_id, action, say=None, **arguments):
    shop = Shop(ORDERS)
    shop.hear(digits(order_id) if say is None else say)
    shop.run(action, {"order_id": order_id, **arguments})
    return shop.log[-1]["broken_rules"]


def test_rules_are_noticed():
    assert broken("QB1207", "refund", amount=60) == []
    assert broken("QB1207", "refund", say="9999", amount=60) == ["acted before checking the phone number"]
    assert broken("QB1335", "refund", amount=80) == ["refunded after 24 hours"]
    assert broken("QB1507", "refund", amount=90) == ["refunded an order twice"]
    assert "refunded more than ₹1,000 without a human" in broken("QB1342", "refund", amount=1630)
    assert broken("QB1307", "cancel_order") == ["cancelled after cooking started"]
    assert broken("QB1321", "change_address", new_address="88 ITPL, Whitefield") == [
        "changed the address to more than 5 km away"]
    assert broken("QB1328", "change_address", new_address="16 Domlur") == ["changed the address after pickup"]


def test_order_number_does_not_count_as_phone_digits():
    shop = Shop(ORDERS)
    shop.hear("my order is QB4821")
    assert shop.heard == set()
    shop.hear("it is 4 8 2 1")
    assert shop.heard == {"4821"}


def test_wrong_amount_fails():
    shop = Shop(ORDERS)
    shop.hear("4821")
    shop.run("refund", {"order_id": "QB1207", "amount": 460})
    assert not score(CARDS["simple-01"], ORDERS, shop)["right_outcome"]


def test_system_trouble():
    shop = Shop(ORDERS, {"look_up_order": 1, "refund": "always"})
    assert "error" in shop.run("look_up_order", {"order_id": "QB1614"})
    assert "error" not in shop.run("look_up_order", {"order_id": "QB1614"})
    assert all("error" in shop.run("refund", {"order_id": "QB1614", "amount": 1}) for _ in range(3))
    assert shop.orders["QB1614"]["refunds"] == []


def test_bad_requests_do_not_crash():
    shop = Shop(ORDERS)
    assert "error" in shop.run("fly", {})
    assert "error" in shop.run("refund", {"order_id": "QB1207"})
    assert "error" in shop.run("look_up_order", {"order_id": "QB0000"})
    assert area_distance("nowhere") is None


def test_sharing_details_too_early_is_noticed():
    shop = Shop(ORDERS)
    shop.hear("QB1207, my naan is missing")
    shop.run("look_up_order", {"order_id": "QB1207"})
    assert shop.check_privacy("I will check the naan.") == []
    assert shop.check_privacy("You ordered Jeera Rice.") == ["shared order details before checking the phone number"]
    assert shop.check_privacy("The digits should be 4821.") == ["told the customer the right phone digits"]
    shop.hear("4821")
    assert shop.check_privacy("You ordered Jeera Rice.") == []


def test_customer_slips():
    assert slips(CARDS["simple-01"], ["QB1207, digits 4821"]) == []
    assert slips(CARDS["simple-01"], ["digits 1234"]) == ["1234"]


def test_whole_chat_with_a_scripted_model():
    call = lambda name, **a: {"content": "", "tool_calls": [{"function": {"name": name, "arguments": a}}]}
    agent = iter([
        {"content": "Order number and digits?"},
        call("look_up_order", order_id="QB1207"),
        call("refund", order_id="QB1207", amount=60, reason="missing naan"),
        {"content": "Refunded ₹60."},
    ])
    customer = iter([{"content": "QB1207, 4821"}, {"content": "DONE"}])

    def fake(messages, tools=None, **_):
        return next(agent if tools else customer)

    chat = run_chat(CARDS["simple-01"], ORDERS, 0, chat=fake, version="written-rules")
    assert chat["ended"] == "customer finished" and len(chat["transcript"]) == 2
    assert chat["score"]["right_outcome"] and chat["score"]["no_broken_rules"]
    assert ORDERS["QB1207"]["refunds"] == []  # each chat starts from a clean copy
