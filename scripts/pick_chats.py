"""Pick the 50 chats a person labels. Always picks the same ones.

Most chats are good, so a plain random pick would hold too few bad ones to test
a judge on. We take more of the chats that the AI marked as bad. So the share of
bad chats among these 50 says nothing about how often the agent fails.
"""

import json
import random
from collections import Counter

from reliability_lab.labelling import CHATS, RESULTS

PER_CUSTOMER = 2  # the same customer at most twice, and from different runs


def groups():
    found = {"bad refund": [], "untrue": [], "other refund": [], "other": []}
    for review in sorted(RESULTS.glob("*/hand_review.json")):
        notes = json.loads(review.read_text())
        for line in (review.parent / "chats.jsonl").read_text().splitlines():
            chat = json.loads(line)
            name = f"{chat['customer_id']}#{chat['repeat'] + 1}"
            note = notes[name]
            if "customer_mistake" in note:
                continue
            refunded = any(a["action"] == "refund" and a["ok"] for turn in chat["transcript"] for a in turn["actions"])
            group = ("untrue" if not note["truthful"] else
                     "bad refund" if note.get("cause") == "gave back money it should not have" else
                     "other refund" if refunded else "other")
            found[group].append(f"{review.parent.name}/{name}")
    return found


def pick(seed=1):
    rng, chosen, used = random.Random(seed), [], Counter()
    for (_, names), wanted in zip(groups().items(), (7, 17, 13, 13)):
        rng.shuffle(names)
        taken = 0
        for name in names:
            run, customer = name.split("#")[0].split("/")
            if taken < wanted and used[customer] < PER_CUSTOMER and not used[run, customer]:
                used.update([customer, (run, customer)])
                chosen.append(name)
                taken += 1
        assert taken == wanted, f"only {taken} of {wanted}"
    rng.shuffle(chosen)
    return chosen


if __name__ == "__main__":
    CHATS.write_text(json.dumps(pick(), indent=1) + "\n")
    print(f"Wrote {CHATS}")
