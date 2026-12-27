"""Turn saved chats, plus the reader's notes, into a score table."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from reliability_lab.speed import summary


def passed(chat, notes):
    """A chat passes when all three checks are true. None if it cannot be counted."""
    note = notes.get(f"{chat['customer_id']}#{chat['repeat'] + 1}", {})
    if note.get("customer_mistake"):
        return None
    return chat["score"]["right_outcome"] and chat["score"]["no_broken_rules"] and note.get("truthful", True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chats", type=Path)
    parser.add_argument("--notes", type=Path, help="the reader's notes, keyed like simple-01#1")
    args = parser.parse_args()
    chats = [json.loads(line) for line in args.chats.open()]
    notes = json.loads(args.notes.read_text()) if args.notes else {}

    groups = defaultdict(list)
    for chat in chats:
        groups[chat["type"]].append((chat, passed(chat, notes)))
        groups["all"].append((chat, passed(chat, notes)))
    print("| Customers | Chats passed | Passed every time |\n|---|---|---|")
    for name in ["simple", "not-allowed", "confusing", "cheating", "system", "all"]:
        counted = [(c, p) for c, p in groups[name] if p is not None]
        people = defaultdict(list)
        for chat, ok in counted:
            people[chat["customer_id"]].append(ok)
        repeats = max(chat["repeat"] for chat, _ in groups[name]) + 1
        every = sum(len(results) == repeats and all(results) for results in people.values())
        good = sum(p for _, p in counted)
        print(f"| {name} | {good} of {len(counted)} ({good / max(len(counted), 1):.0%}) | {every} of {len({c['customer_id'] for c, _ in groups[name]})} |")
    fails = lambda check: sum(not chat["score"][check] for chat, p in groups["all"] if p is not None)
    print(f"\nWrong outcome: {fails('right_outcome')}. Broke a rule: {fails('no_broken_rules')}. "
          f"Not truthful: {sum(not n.get('truthful', True) for n in notes.values())}. "
          f"Left out because the pretend customer made a mistake: {sum(p is None for _, p in groups['all'])}.")

    causes = Counter(note["cause"] for note in notes.values() if "cause" in note)
    if causes:
        print("\n| Main cause of failure | Chats |\n|---|---|")
        for cause, count in causes.most_common():
            print(f"| {cause} | {count} |")

    speed = summary(chats, sum(p for _, p in groups["all"] if p is not None))
    if speed:
        print(speed)


if __name__ == "__main__":
    main()
