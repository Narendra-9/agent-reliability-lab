"""Measure how fast replies come when many customers chat at once. Uses fixed messages, not a pretend customer."""

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reliability_lab import llm
from reliability_lab.agent import VERSIONS, Agent
from reliability_lab.openai_api import PRICES, ApiError, BudgetReached, OpenAI, read_key
from reliability_lab.shop import load_orders
from reliability_lab.speed import percentile
from reliability_lab.streaming import Stream

ORDER, DIGITS = "QB1207", "4821"
MESSAGES = ["Hi, my order came without the naan.",
            f"My order number is {ORDER} and my phone ends in {DIGITS}. Please refund the butter naan."]


class Busy:
    """Counts how many requests are running at the same moment."""

    def __init__(self):
        self.now = self.most = 0
        self.lock = threading.Lock()

    def add(self, change):
        with self.lock:
            self.now += change
            self.most = max(self.most, self.now)


def one_chat(chat, orders, busy, version):
    """Returns one record for each reply. The last one may hold an error."""
    make_shop, setup = VERSIONS[version]
    shop = make_shop(orders)
    calls = []

    def timed(*args, **kwargs):
        began = time.perf_counter()
        busy.add(1)
        try:
            message = chat(*args, **kwargs)
        finally:
            busy.add(-1)
        # A retry waits before the request that worked, so count back from the end.
        ended = time.perf_counter()
        calls.append({**message["timing"], "ended": ended, "waited": ended - began - message["timing"]["total"],
                      "text": bool(message["content"]), **message["usage"]})
        return message

    agent, replies = Agent(shop, chat=timed, **setup), []
    for number, text in enumerate(MESSAGES, 1):
        shop.hear(text)
        calls.clear()
        started = time.perf_counter()
        try:
            agent.reply(text)
        except (ApiError, OSError) as error:
            return [*replies, {"message": number, "error": str(error)}]
        ended = time.perf_counter()
        final = calls[-1]
        replies.append({"message": number, "seconds": ended - started,
                        # When the customer could see the first word, after any tool calls.
                        "first_word": final["ended"] - final["total"] + final["first"] - started,
                        "calls": [{k: v for k, v in call.items() if k != "ended"} for call in calls]})
    return replies


def run_level(chat, orders, users, chats, arrive, version):
    """`users` customers chat at once. They all start together, or spread over `arrive` seconds."""
    busy = Busy()

    def user(number):
        time.sleep(arrive * number / users if number < users else 0)
        return one_chat(chat, orders, busy, version)

    started = time.perf_counter()
    with ThreadPoolExecutor(users) as pool:
        replies = [reply for chat_replies in pool.map(user, range(chats)) for reply in chat_replies]
    return replies, time.perf_counter() - started, busy.most


def speeds(calls):
    """Tokens per second while writing. Very short answers are left out because they are too noisy."""
    return [(c["output"] - 1) / (c["total"] - c["first"]) for c in calls
            if c["output"] >= 20 and c["total"] - c["first"] > 0.05]


def row(name, replies, seconds, most):
    done = [r for r in replies if "error" not in r]
    calls = [c for r in done for c in r["calls"]]
    full, first = [r["seconds"] for r in done], [r["first_word"] for r in done]
    spread = lambda numbers: " / ".join(f"{percentile(numbers, p):.1f}" for p in (50, 95, 99))
    return (f"| {name} | {most} | {len(done) / seconds * 60:.0f} | {spread(first)} | {spread(full)} | "
            f"{sum(f < 2 for f in first) / max(len(first), 1):.0%} | {spread([c['first'] for c in calls])} | "
            f"{percentile(speeds(calls), 50):.0f} | {sum(c.get('retries', 0) for c in calls)} | {len(replies) - len(done)} |")


HEADER = ("| Test | Most requests at once | Replies per minute | First word, s (p50 / p95 / p99) | "
          "Full reply, s (p50 / p95 / p99) | First word under 2s | First token of one request, s (p50 / p95 / p99) | "
          "Tokens per second | Retries | Failed |\n" + "|---" * 10 + "|")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["local", *PRICES], default="local")
    parser.add_argument("--version", choices=VERSIONS, default="fast")
    parser.add_argument("--budget", type=float, default=0.10, help="most dollars to spend")
    parser.add_argument("--tests", nargs="+", default=["5:5:0:open"],
                        help="users:chats:arrive:open|new. arrive is the seconds over which customers start. "
                             "'open' reuses connections that are already open, 'new' makes one for each request")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    local, orders = args.model == "local", load_orders()
    api = None if local else OpenAI(args.model, args.budget, send=lambda body: None)
    key = None if local else read_key()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
    print(HEADER)
    try:
        for test in args.tests:
            users, chats, arrive, connection = test.split(":")
            users, chats, arrive = int(users), int(chats), float(arrive)
            if not local:
                api.send = Stream(key, reuse=connection == "open")
                if connection == "open":
                    api.send.warm(users)
            replies, seconds, most = run_level(llm.chat if local else api, orders, users, chats, arrive, args.version)
            if not local:
                api.send.close()
            print(row(test, replies, seconds, most), flush=True)
            if args.output:
                with args.output.open("a") as file:
                    file.write(json.dumps({"model": args.model, "version": args.version, "test": test, "seconds": seconds,
                                           "most_at_once": most, "replies": replies}) + "\n")
    except BudgetReached as stop:
        print(stop)
    if not local:
        print(f"\nSpent about ${api.spent:.4f}.")


if __name__ == "__main__":
    main()
