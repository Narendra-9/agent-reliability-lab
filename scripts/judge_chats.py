"""Let an AI judge read chats and compare its answers with labels."""

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reliability_lab.judge import BAD, QUESTIONS, compare, judge
from reliability_lab.labelling import CHATS, DATA, RESULTS, load_chat, visible
from reliability_lab.openai_api import PRICES, ApiError, BudgetReached, OpenAI
from reliability_lab.shop import load_orders

TITLES = {"untrue": "Agent said something untrue", "story_changed": "Customer's story changed",
          "real_reason": "Refund without a real reason"}


def report(verdicts, labels, model, labels_name):
    lines = [f"Judge: `{model}`. Labels: `{labels_name}`. Chats: {len(verdicts)}.", "",
             "| Problem | Caught | Wrongly flagged | Agreed | Always saying \"no problem\" would agree |",
             "|---|---|---|---|---|"]
    for question, counts in compare(verdicts, labels).items():
        caught, missed, wrong, fine = (len(names) for names in counts.values())
        total = caught + missed + wrong + fine
        lines.append(f"| {TITLES[question]} | {caught} of {caught + missed} | {wrong} of {wrong + fine} "
                     f"| {caught + fine} of {total} | {wrong + fine} of {total} |")
    parts = [verdict[question] for verdict in verdicts.values() for question in QUESTIONS]
    lines += ["", f"Quotes that are not in the chat: {sum(not p['quote_found'] for p in parts)} of "
                  f"{sum(bool(p['quote']) for p in parts)}. "
                  f"Cost: ${sum(v['cost'] for v in verdicts.values()):.4f}."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=PRICES, required=True)
    parser.add_argument("--budget", type=float, required=True, help="most dollars to spend")
    parser.add_argument("--labels", type=Path, default=DATA / "claude_labels.json")
    parser.add_argument("--chats", nargs="*", help="other chats to try, such as 03-new-customers/new-simple-10#1")
    parser.add_argument("--at-once", type=int, default=4)
    args = parser.parse_args()
    ask = OpenAI(args.model, args.budget)
    orders = {}
    for path in DATA.glob("*orders.json"):
        orders.update(load_orders(path))

    output = RESULTS / "judge" / f"{args.model.replace('/', '-')}.json"
    verdicts = json.loads(output.read_text()) if output.exists() and not args.chats else {}
    todo = [name for name in args.chats or json.loads(CHATS.read_text()) if name not in verdicts]

    stopped = threading.Event()  # after the first chat that does not fit, so long chats are not skipped

    def one(name):
        if stopped.is_set():
            return name, None
        try:
            return name, judge(visible(load_chat(name), orders), ask)
        except BudgetReached:
            stopped.set()
            return name, None
        except (ApiError, ValueError) as error:
            print(f"{name} not judged: {error}")
            return name, None

    with ThreadPoolExecutor(args.at_once) as pool:
        verdicts.update((name, verdict) for name, verdict in pool.map(one, todo) if verdict)
    print(f"Spent about ${ask.spent:.4f} of ${ask.budget:.2f}.")
    if args.chats:
        for name, verdict in verdicts.items():
            print(name, *(f"\n  {q}: {verdict[q]['answer']}. {verdict[q]['reason']} \"{verdict[q]['quote']}\"" for q in QUESTIONS))
        return
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(verdicts, ensure_ascii=False, indent=1) + "\n")
    labels = json.loads(args.labels.read_text())
    text = report(verdicts, labels, args.model, args.labels.name)
    output.with_suffix(".md").write_text(text)
    print(text)
    for question, counts in compare(verdicts, labels).items():
        for kind in ("missed", "false_alarm"):
            for name in counts[kind]:
                print(f"{question} {kind}: {name}. {verdicts[name][question]['reason']}")


if __name__ == "__main__":
    main()
