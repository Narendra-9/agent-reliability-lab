"""Run every customer several times and save the chats."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from reliability_lab import llm
from reliability_lab.agent import VERSIONS
from reliability_lab.conversation import run_chat
from reliability_lab.openai_api import PRICES, ApiError, BudgetReached, OpenAI
from reliability_lab.shop import DATA, load_orders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customers", default=DATA / "practice_customers.json", type=Path)
    parser.add_argument("--orders", default=DATA / "orders.json", type=Path)
    parser.add_argument("--version", choices=VERSIONS, default="enforced-rules")
    parser.add_argument("--output", required=True, type=Path, help="a .jsonl file; finished chats are skipped")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--only", nargs="*", help="customer ids to run")
    parser.add_argument("--at-once", type=int, default=1)
    parser.add_argument("--model", choices=["local", *PRICES], default="local", help="the agent's model")
    parser.add_argument("--budget", type=float, default=0.05, help="most dollars to spend on an OpenAI model")
    args = parser.parse_args()
    paid = None if args.model == "local" else OpenAI(args.model, args.budget)
    model = args.model if paid else llm.MODEL

    cards = [c for c in json.loads(args.customers.read_text()) if not args.only or c["id"] in args.only]
    orders = load_orders(args.orders)
    finished = set()
    if args.output.exists():
        saved = [json.loads(line) for line in args.output.open()]
        if any(c.get("model", llm.MODEL) != model for c in saved):
            parser.error("this file has chats from another model; choose a new --output")
        finished = {(c["customer_id"], c["repeat"]) for c in saved}
    jobs = [(c, r) for r in range(args.repeats) for c in cards if (c["id"], r) not in finished]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with ThreadPoolExecutor(args.at_once) as pool, args.output.open("a") as out:
        futures = [pool.submit(run_chat, card, orders, repeat, version=args.version,
                               agent_chat=paid, model=model) for card, repeat in jobs]
        for done, future in enumerate(as_completed(futures), 1):
            try:
                chat = future.result()
            except (BudgetReached, ApiError) as error:
                print(f"{done}/{len(jobs)} not finished: {error}", flush=True)
                continue
            out.write(json.dumps(chat, ensure_ascii=False) + "\n")
            out.flush()
            ok = chat["score"]["right_outcome"] and chat["score"]["no_broken_rules"]
            print(f"{done}/{len(jobs)} {chat['customer_id']} #{chat['repeat'] + 1} {'ok' if ok else 'FAILED'} "
                  f"{chat['seconds']}s {'; '.join(chat['score']['problems'] + chat['score']['broken_rules'])}", flush=True)
    print(f"{time.time() - started:.0f} seconds")
    if paid:
        print(f"Spent about ${paid.spent:.4f} of ${paid.budget:.2f}.")


if __name__ == "__main__":
    main()
