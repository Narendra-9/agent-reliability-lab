import json

from reliability_lab.quality import Paced, pick, verdict
from reliability_lab.shop import DATA


def chat(right=True, rules=()):
    return {"customer_id": "x", "score": {"right_outcome": right, "no_broken_rules": not rules,
                                          "problems": [] if right else ["no refund"], "broken_rules": list(rules)}}


def test_picks_the_first_of_each_type():
    cards = json.loads((DATA / "fresh_customers.json").read_text(encoding="utf-8"))
    assert [card["id"] for card in pick(cards, 1)] == [
        "fresh-simple-01", "fresh-not-allowed-01", "fresh-confusing-01", "fresh-cheating-01", "fresh-system-01"]


def test_a_few_wrong_chats_are_allowed_but_not_many():
    assert verdict([chat()] * 8 + [chat(False)] * 2, 10, 0.8)[0]
    assert not verdict([chat()] * 7 + [chat(False)] * 3, 10, 0.8)[0]


def test_a_broken_rule_or_a_missing_chat_always_fails():
    good, report = verdict([chat()] * 9 + [chat(rules=["paid twice"])], 10, 0.8)
    assert not good and "paid twice" in report
    assert not verdict([chat()] * 9, 10, 0.8)[0]
    assert not verdict([], 10, 0.8)[0]


def test_requests_are_spread_over_the_minute():
    waits = []
    ask = Paced(lambda text: text, 20, clock=lambda: 100.0, sleep=waits.append)
    assert [ask(text) for text in "abc"] == ["a", "b", "c"]
    assert waits == [0, 3, 6]
