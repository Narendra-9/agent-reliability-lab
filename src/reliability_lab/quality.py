"""A small, quick test with a real model: did a change make the agent clearly worse?

Run with: python -m reliability_lab.quality --output quality.jsonl

It takes the first customers of each type, and a paid model plays them, so it can run on GitHub.
Do not compare its score with the scores in results/, where a local model plays the customers."""

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .agent import VERSIONS
from .conversation import run_chat
from .openai_api import PRICES, ApiError, BudgetReached, OpenAI
from .server import VERSION
from .shop import DATA, load_orders


class Paced:
    """Calls the model at an even pace. OpenRouter lets new accounts ask only 20 times a minute."""

    def __init__(self, chat, per_minute, clock=time.monotonic, sleep=time.sleep):
        self.chat = chat
        self.gap = 60 / per_minute
        self.clock = clock
        self.sleep = sleep
        self.next = 0.0
        self.lock = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self.lock:
            now = self.clock()
            turn = max(self.next, now)
            self.next = turn + self.gap
        self.sleep(turn - now)
        return self.chat(*args, **kwargs)


def pick(cards, per_type):
    """The first customers of each type, so nobody can choose the easy ones."""
    seen, picked = {}, []
    for card in cards:
        seen[card["type"]] = seen.get(card["type"], 0) + 1
        if seen[card["type"]] <= per_type:
            picked.append(card)
    return picked


def verdict(chats, planned, pass_mark):
    """(good enough, report). A broken rule or a missing chat always fails the check."""
    right = [chat for chat in chats if chat["score"]["right_outcome"] and chat["score"]["no_broken_rules"]]
    broken = sum(not chat["score"]["no_broken_rules"] for chat in chats)
    good = len(chats) == planned and not broken and len(right) >= pass_mark * planned
    lines = [f"## {'Passed' if good else 'Failed'}: {len(right)} of {planned} chats went right", "",
             (f"To pass, {pass_mark:.0%} must go right, no rule may be broken and every chat must finish. "
              f"Chats that broke a rule: {broken}. Not finished: {planned - len(chats)}. "
              "This check does not test if the agent told the truth."), "",
             "| Customer | Result | Problem |", "|---|---|---|"]
    for chat in chats:
        problems = "; ".join(chat["score"]["problems"] + chat["score"]["broken_rules"])
        lines.append(f"| {chat['customer_id']} | {'right' if chat in right else 'WRONG'} | {problems} |")
    return good, "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=PRICES, default="openai/gpt-6-luna")
    parser.add_argument("--version", choices=VERSIONS, default=VERSION)
    parser.add_argument("--per-type", type=int, default=2, help="customers of each of the 5 types")
    parser.add_argument("--pass-mark", type=float, default=0.8)
    parser.add_argument("--budget", type=float, default=0.03, help="most dollars to spend")
    parser.add_argument("--per-minute", type=int, default=18, help="most requests in one minute")
    parser.add_argument("--output", type=Path, required=True, help="where to save the chats")
    args = parser.parse_args()

    cards = pick(json.loads((DATA / "fresh_customers.json").read_text(encoding="utf-8")), args.per_type)
    orders, paid = load_orders(DATA / "fresh_orders.json"), OpenAI(args.model, args.budget)

    chat = Paced(paid, args.per_minute)

    def play(card):
        try:
            return run_chat(card, orders, 0, chat=chat, version=args.version, model=args.model)
        except (ApiError, BudgetReached) as error:
            print(f"{card['id']} did not finish: {error}", file=sys.stderr)

    with ThreadPoolExecutor(5) as pool:
        chats = [chat for chat in pool.map(play, cards) if chat]
    args.output.write_text("".join(json.dumps(chat, ensure_ascii=False) + "\n" for chat in chats), encoding="utf-8")
    good, report = verdict(chats, len(cards), args.pass_mark)
    print(f"{report}\n\nAgent: {args.version}. Model: {args.model}. Cost: ${paid.spent:.4f}.")
    sys.exit(not good)


if __name__ == "__main__":
    main()
