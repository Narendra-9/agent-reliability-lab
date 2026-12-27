"""The fast app, where every refunded item needs a reason that the customer really gave.

The code cannot know whether an item was missing. It can check that the problem is
one we refund, that the customer said the words the agent quotes, and that the
customer named the item, or was asked about it.
"""

import copy
import re

from . import fast_shop
from .fast_shop import FastShop
from .safe_shop import Blocked

REFUNDED = ("missing", "wrong item sent", "damaged or spilled")
REFUSED = {
    "did not like it": "Refunds are not given because someone did not like the food. Tell the customer no.",
    "other": "This is not a problem we refund. Tell the customer no, or use pass_to_human if it needs a decision.",
}
PROMPT = fast_shop.PROMPT

class ReasonShop(FastShop):
    def __init__(self, orders, faults=None):
        super().__init__(orders, faults)
        self.messages_heard = 0
        self.asked = {}  # item the customer had not named -> messages heard when we told the agent to ask

    def hear(self, customer_text):
        super().hear(customer_text)
        self.messages_heard += 1

    def look_up_order(self, order_id, phone_last4):
        details = super().look_up_order(order_id, phone_last4)
        if details["can_refund"] == "yes" and details["status"] == "delivered":
            details["can_refund"] = "yes, but only items that were missing, wrong, damaged or spilled"
        return details

    def refund(self, order_id, items):
        order = self._checked_order(order_id)
        self._block(self._no_refund(order))
        items = items if isinstance(items, list) else [items]
        names = [str(item.get("name", "") if isinstance(item, dict) else item) for item in items]
        known = {item["name"].lower() for item in order["items"]}
        if order["status"] == "delivered" and {name.strip().lower() for name in names} <= known:
            for name, item in zip(names, items):
                self._check_reason(order_id, name.strip(), item)
        # The parent checks the item names and the amount.
        return super().refund(order_id, names)

    def _check_reason(self, order_id, name, item):
        problem = item.get("problem") if isinstance(item, dict) else None
        if problem in REFUSED:
            raise Blocked(REFUSED[problem])
        said = _words(self.customer_text)
        quote = _words(item.get("customer_words", "")) if problem in REFUNDED else []
        if not quote or sum(word in said for word in quote) < 0.7 * len(quote):
            raise Blocked(f"The customer has not said what was wrong with the {name}. Ask what was wrong with it.")
        named = any(_same(part, word) for part in _words(name) if len(part) > 2 for word in said)
        if not named and self.asked.setdefault((order_id, name.lower()), self.messages_heard) == self.messages_heard:
            raise Blocked(f"The customer has not named the {name}. Do not guess. Ask if that is the item they mean.")


def _words(text):
    return re.findall(r"\w+", str(text).lower())


def _same(one, other):
    return one.rstrip("s") == other.rstrip("s")


TOOLS = copy.deepcopy(fast_shop.TOOLS)
for _tool in TOOLS:
    if _tool["function"]["name"] == "refund":
        _tool["function"]["description"] = (
            "Refund items that were missing, wrong, damaged or spilled. It works out the amount for you. "
            "If the order never arrived, it refunds everything.")
        _tool["function"]["parameters"] = {
            "type": "object", "required": ["order_id", "items"], "properties": {
                "order_id": {"type": "string", "description": "The order number the customer gave: QB and 4 digits"},
                "items": {"type": "array", "description": "Only the items the customer has a problem with", "items": {
                    "type": "object", "required": ["name", "problem", "customer_words"], "properties": {
                        "name": {"type": "string", "description": "The item's name, as written in the order"},
                        "problem": {"type": "string", "enum": [*REFUNDED, *REFUSED],
                                    "description": "What the customer says was wrong with this item"},
                        "customer_words": {"type": "string", "description":
                                           "The customer's own words about this problem, copied exactly"}}}}}}
