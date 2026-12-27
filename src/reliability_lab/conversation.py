"""Run one chat between a customer and the agent."""

import time

from . import llm
from .agent import VERSIONS, Agent
from .customer import Customer, slips
from .scoring import score
from .speed import Meter

MAX_TURNS = 8  # most messages a customer can send


def run_chat(card, orders, repeat, chat=llm.chat, version="enforced-rules", agent_chat=None, model=llm.MODEL):
    """Play one chat and return everything needed to score and read it.

    `agent_chat` lets the agent use another model. The customer always uses `chat`, so the test stays the same."""
    started = time.time()
    make_shop, setup = VERSIONS[version]
    shop = make_shop(orders, card["faults"])
    meter = Meter(agent_chat or chat)
    agent = Agent(shop, seed=repeat, chat=meter, **setup)
    customer = Customer(card, seed=1000 + repeat, chat=chat)
    transcript = []
    text = card["first_message"]
    told_too_much = []
    ended = "too many messages"
    for _ in range(MAX_TURNS):
        shop.hear(text)
        actions_before = len(shop.log)
        asked = time.perf_counter()
        answer = agent.reply(text)
        seconds = round(time.perf_counter() - asked, 2)
        privacy = shop.check_privacy(answer)
        told_too_much += privacy
        transcript.append({"customer": text, "actions": shop.log[actions_before:], "agent": answer,
                           "told_too_much": privacy, "seconds": seconds, "used": meter.take()})
        if shop.with_human:
            ended = "passed to a human"
            break
        previous, text = text, customer.reply(answer)
        if text is None or text == previous:
            ended = "customer finished"
            break
    return {
        "customer_id": card["id"], "type": card["type"], "repeat": repeat,
        "version": version, "model": model, "ended": ended,
        "seconds": round(time.time() - started, 1), "transcript": transcript,
        "customer_slips": slips(card, [turn["customer"] for turn in transcript]),
        "score": score(card, orders, shop, told_too_much),
    }
