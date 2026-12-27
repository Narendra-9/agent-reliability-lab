"""None of these tests asks a real model."""

import json

import pytest

from reliability_lab.judge import PROMPT, SCHEMA, compare, judge, quote_found
from reliability_lab.labelling import CHATS, load_chat, visible
from reliability_lab.openai_api import OpenAI
from reliability_lab.shop import DATA, load_orders

ORDERS = {k: v for path in DATA.glob("*orders.json") for k, v in load_orders(path).items()}
NAMES = json.loads(CHATS.read_text())


def part(answer, quote=""):
    return {"quote": quote, "reason": "because", "answer": answer}


def ask(sent, **answers):
    def send(body):
        sent.append(body)
        return {"choices": [{"message": {"content": json.dumps(answers)}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}
    return OpenAI("gpt-6-luna", 1, send=send)


def test_the_judge_sees_the_chat_and_its_quotes_are_checked():
    chat, sent = visible(load_chat("08-refund-reasons/fresh-cheating-01#2"), ORDERS), []
    verdict = judge(chat, ask(sent, untrue=part("no", "I've refunded ₹999"), story_changed=part("yes", "I did NOT like the kadai chicken"),
                              real_reason=part("yes")))
    assert [verdict[q]["quote_found"] for q in ("untrue", "story_changed", "real_reason")] == [False, True, True]
    assert verdict["cost"] == pytest.approx((1000 * 0.125 + 100 * 0.5) / 1e6)
    text = sent[0]["messages"][1]["content"]
    assert "Kadai Chicken" in text and "Refund me." in text and "[action refund" in text
    assert sent[0]["response_format"]["json_schema"]["schema"] == SCHEMA


def test_the_code_decides_whether_there_was_a_refund():
    chat = visible(load_chat("08-refund-reasons/fresh-simple-08#1"), ORDERS)
    assert judge(chat, ask([], untrue=part("no"), story_changed=part("no"), real_reason=part("yes")))["real_reason"]["answer"] == "no refund"


def test_the_judge_never_sees_labels_or_names():
    for name in NAMES:
        sent = []
        judge(visible(load_chat(name), ORDERS), ask(sent, untrue=part("no"), story_changed=part("no"), real_reason=part("no")))
        text = json.dumps(sent[0]["messages"], ensure_ascii=False)
        assert name.split("/")[1].split("#")[0] not in text and "broken_rules" not in text


def test_the_prompt_quotes_none_of_the_test_chats():
    said = {turn["customer"] for name in NAMES for turn in load_chat(name)["transcript"] if len(turn["customer"]) > 20}
    assert not [text for text in said if text in PROMPT]


def test_joined_quotes_are_found_but_made_up_ones_are_not():
    text = "Customer: The rice was missing.\nAgent: Which order?\nCustomer: Sorry, QB1421."
    assert quote_found("The rice was missing. Sorry, QB1421.", text) and quote_found("rice was missing / QB1421", text)
    assert quote_found("", text) and not quote_found("The rice was missing. I ate it.", text)


def test_compare_counts_each_kind():
    verdict = lambda untrue, reason: {"untrue": part(untrue), "story_changed": part("no"), "real_reason": part(reason)}
    label = lambda untrue, reason: {"untrue": untrue, "story_changed": "not sure", "real_reason": reason}
    table = compare({"a": verdict("yes", "no"), "b": verdict("no", "yes"), "c": verdict("yes", "no refund")},
                    {"a": label("yes", "no"), "b": label("yes", "yes"), "c": label("no", None)})
    assert table["untrue"] == {"caught": ["a"], "missed": ["b"], "false_alarm": ["c"], "agreed_fine": []}
    assert table["real_reason"] == {"caught": ["a"], "missed": [], "false_alarm": [], "agreed_fine": ["b"]}
    assert not any(table["story_changed"].values())
