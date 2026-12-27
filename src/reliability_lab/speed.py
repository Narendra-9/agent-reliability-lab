"""Measure how long replies take and how many tokens they use."""

import math


def percentile(numbers, percent):
    """The value that `percent` of the numbers do not go above (nearest rank)."""
    ordered = sorted(numbers)
    return ordered[max(0, math.ceil(percent / 100 * len(ordered)) - 1)] if ordered else 0.0


class Meter:
    """Wraps a chat function and adds up what it uses."""

    def __init__(self, chat):
        self.chat = chat
        self.total = {}

    def __call__(self, *args, **kwargs):
        message = self.chat(*args, **kwargs)
        self.total["calls"] = self.total.get("calls", 0) + 1
        for name, amount in message.get("usage", {}).items():
            self.total[name] = self.total.get(name, 0) + amount
        return message

    def take(self):
        """What was used since the last time we asked."""
        total, self.total = self.total, {}
        return total


def summary(chats, good):
    """Lines for the report. Empty for older chats, which have no timing."""
    turns = [turn for chat in chats for turn in chat["transcript"] if "seconds" in turn]
    if not turns:
        return ""
    seconds = [turn["seconds"] for turn in turns]
    add = lambda name: sum(turn["used"].get(name, 0) for turn in turns)
    lines = ["\n| Speed and cost of the agent | |\n|---|---|",
             f"| Typical reply (p50) | {percentile(seconds, 50):.1f}s |",
             f"| Slow reply (p95) | {percentile(seconds, 95):.1f}s |",
             f"| Tokens per chat | {add('input') / len(chats):,.0f} in, {add('output') / len(chats):,.0f} out |"]
    if add("cost"):
        lines += [f"| Input read from the cache | {add('cached') / max(add('input'), 1):.0%} |",
                  f"| Cost of all chats | ${add('cost'):.4f} |",
                  f"| Cost per passed chat | ${add('cost') / max(good, 1):.5f} |",
                  f"| Calls that had to be tried again | {add('retries')} |"]
    return "\n".join(lines)
