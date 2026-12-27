"""What the Results page shows, worked out from the saved chats in results/."""

import json
from collections import defaultdict
from functools import lru_cache

from .judge import compare
from .scoring import passed
from .shop import DATA
from .speed import percentile

RESULTS = DATA.parent / "results"
LOCAL = "qwen3.5:4b"
CUSTOMERS = {
    "practice": "30 practice customers, who also helped us find the fixes",
    "final": "30 new customers",
    "fresh": "30 more new customers",
}
# folder: what was tested, model, customers
RUNS = {
    "01-baseline": ("Rules only written in the prompt", LOCAL, "practice"),
    "02-enforced-rules": ("Rules enforced by the tools", LOCAL, "practice"),
    "03-new-customers": ("The same, after two small fixes", LOCAL, "final"),
    "05-gpt-5.4-mini": ("A bigger model", "gpt-5.4-mini", "final"),
    "04-gpt-6-luna": ("Another bigger model", "gpt-6-luna", "final"),
    "07-gpt-6-luna-fast": ("A faster agent", "gpt-6-luna", "final"),
    "08-refund-reasons": ("Refunds need a reason", "gpt-6-luna", "fresh"),
}
LOAD_TESTS = (("gpt-6-luna-detailed", "gpt-6-luna, before the faster agent"), ("gpt-6-luna-fast", "gpt-6-luna, faster agent"))


@lru_cache
def _load(run):
    """The chats of a run by (customer, number), the reader's notes and the customers' cards."""
    lines = (RESULTS / run / "chats.jsonl").read_text(encoding="utf-8").splitlines()
    chats = {(chat["customer_id"], chat["repeat"] + 1): chat for chat in map(json.loads, lines)}
    notes = json.loads((RESULTS / run / "hand_review.json").read_text(encoding="utf-8"))
    cards = json.loads((DATA / f"{RUNS[run][2]}_customers.json").read_text(encoding="utf-8"))
    return chats, notes, {card["id"]: card for card in cards}


def _about(run):
    title, model, customers = RUNS[run]
    return {"id": run, "title": title, "model": model, "customers": customers}


@lru_cache
def overview():
    runs = []
    for run in RUNS:
        chats, notes, cards = _load(run)
        people = defaultdict(list)
        for chat in chats.values():
            people[chat["customer_id"]].append(passed(chat, notes))
        counted = [ok for results in people.values() for ok in results if ok is not None]
        turns = [turn for chat in chats.values() for turn in chat["transcript"] if "seconds" in turn]
        cost = sum(turn["used"].get("cost", 0) for turn in turns)
        runs.append({**_about(run), "passed": sum(counted), "counted": len(counted),
                     "every_time": sum(all(results) for results in people.values()), "people": len(cards),
                     "untrue": sum(not note.get("truthful", True) for note in notes.values()),
                     "p50": percentile([t["seconds"] for t in turns], 50) if turns else None,
                     "p95": percentile([t["seconds"] for t in turns], 95) if turns else None,
                     "cost_per_pass": cost / sum(counted) if cost else None})
    return {"customer_sets": CUSTOMERS, "runs": runs, "load": _load_tests(), "judge": _judge()}


def _load_tests():
    rows = []
    for name, title in LOAD_TESTS:
        for line in (RESULTS / "load-test" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
            test = json.loads(line)
            if test["test"].startswith("40:"):
                waits = [reply["first_word"] for reply in test["replies"]]
                rows.append({"title": title, "people": 40, "replies": len(waits),
                             "p50": percentile(waits, 50), "p95": percentile(waits, 95)})
    return rows


def _judge(model="gpt-6-luna"):
    verdicts = json.loads((RESULTS / "judge" / f"{model}.json").read_text(encoding="utf-8"))
    labels = json.loads((DATA / "claude_labels.json").read_text(encoding="utf-8"))
    return {"model": model, "chats": len(verdicts), "questions": [
        {"id": question, **{kind: len(names) for kind, names in counts.items()}}
        for question, counts in compare(verdicts, labels).items()]}


def _row(chat, notes, cards):
    number = chat["repeat"] + 1
    note = notes.get(f"{chat['customer_id']}#{number}", {})
    ok, score = passed(chat, notes), chat["score"]
    why = [] if ok else [note["note"]] if note.get("note") else score["problems"] + score["broken_rules"]
    return {"customer": chat["customer_id"], "number": number, "title": cards[chat["customer_id"]]["title"],
            "type": chat["type"], "passed": ok, "why": why}


def run_details(run):
    """Every chat of a run in short, or None."""
    if run not in RUNS:
        return None
    chats, notes, cards = _load(run)
    order = list(cards)
    rows = [_row(chat, notes, cards) for chat in chats.values()]
    return {**_about(run), "chats": sorted(rows, key=lambda row: (order.index(row["customer"]), row["number"]))}


def chat_details(run, customer, number):
    """One chat with what the customer wanted, or None."""
    if run not in RUNS:
        return None
    chats, notes, cards = _load(run)
    chat = chats.get((customer, number))
    if chat is None:
        return None
    card = cards[customer]
    return {**_row(chat, notes, cards), "run": _about(run), "goal": card["goal"], "facts": card["facts"],
            "turns": [{key: turn[key] for key in ("customer", "actions", "agent")} for turn in chat["transcript"]]}
