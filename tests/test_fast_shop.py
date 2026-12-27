import pytest

from reliability_lab.agent import VERSIONS, Agent
from reliability_lab.fast_shop import FastShop
from reliability_lab.shop import load_orders

ORDERS = load_orders()


def heard(*texts, faults=None):
    shop = FastShop(ORDERS, faults)
    for text in texts:
        shop.hear(text)
    return shop


@pytest.mark.parametrize("texts, open_, look_ups", [
    (["My naan is missing."], False, []),
    (["QB1207 has no naan"], False, []),
    (["QB1207", "4821"], True, [("QB1207", "4821")]),
    (["my digits are 4 8 2 1", "qb-1207"], True, [("QB1207", "4821")]),
    (["QB1207, it cost ₹1250, digits 4821"], True, [("QB1207", "4821")]),
    (["QB1207 and QB1221, 4821"], True, [("QB1207", "4821"), ("QB1221", "4821")]),
    (["QB1207, 4821 or 9999"], True, []),  # not clear which number it is, so the model decides
    (["Let me talk to a human"], True, []),
])
def test_when_the_code_looks_up_the_order(texts, open_, look_ups):
    shop = heard(*texts)
    assert shop.tools_open is open_
    assert [tuple(a.values()) for a in shop.ready_look_ups()] == look_ups
    assert shop.ready_look_ups() == []  # never the same one twice


def test_new_digits_are_tried_after_wrong_ones():
    shop = heard("QB1207 1111")
    shop.run("look_up_order", shop.ready_look_ups()[0])
    assert shop.wrong_digits == 1
    shop.hear("sorry, 4821")
    shop.run("look_up_order", shop.ready_look_ups()[0])
    assert shop.checked == {"QB1207"}


def test_made_up_order_numbers_are_refused():
    shop = heard("QB1207, 4821, let me talk to a human")
    for action, extra in (("look_up_order", {"phone_last4": "4821"}), ("pass_to_human", {"summary": "help"})):
        shop.run(action, {"order_id": "QB1221", **extra})
        assert shop.log[-1]["blocked"]
    assert not shop.with_human
    shop.run("pass_to_human", {"summary": "help", "order_id": "QB1207"})
    assert shop.with_human


def test_one_refund_needs_two_requests():
    script = iter([{"content": "Order number and digits?"},
                   {"content": "", "tool_calls": [{"function": {"name": "refund", "arguments": {
                       "order_id": "QB1207", "items": ["Butter Naan"], "reason": "missing"}}}]},
                   {"content": "Refunded ₹60."}])
    offered = []

    def chat(messages, tools, **_):
        offered.append(bool(tools))
        return next(script)

    make_shop, setup = VERSIONS["fast"]
    shop = make_shop(ORDERS)
    agent = Agent(shop, chat=chat, **setup)
    for text in ("No naan!", "QB1207, 4821"):
        shop.hear(text)
        answer = agent.reply(text)
    assert answer == "Refunded ₹60." and offered == [False, True, True]
    assert [entry["ok"] for entry in shop.log] == [True, True]
