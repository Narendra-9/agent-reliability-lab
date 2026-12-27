"""The safe app, with fewer trips to the model.

Every request to the model adds about 0.7 seconds. So the code does what does not
need a model: it looks up the order as soon as the customer gives the details,
and it offers no tools before that, so the model cannot try made-up numbers.
"""

import re

from . import safe_shop
from .safe_shop import ASKS_FOR_HUMAN, Blocked, SafeShop

TOOLS = safe_shop.TOOLS
PROMPT = safe_shop.PROMPT.replace(
    "Then use look_up_order.",
    "The order is then looked up for you. Use look_up_order yourself only after a system error, "
    "or if an order the customer gave has not been looked up.")
assert PROMPT != safe_shop.PROMPT

ORDER_NUMBER = re.compile(r"QB\s*-?\s*(\d{4})(?!\d)", re.IGNORECASE)
MONEY = re.compile(r"(?:₹|\brs\.?|\binr)\s*[\d,]+|\b\d[\d,]*\s*(?:rupees|rs)\b", re.IGNORECASE)


class FastShop(SafeShop):
    def __init__(self, orders, faults=None):
        super().__init__(orders, faults)
        self.given_orders = []  # order numbers the customer gave, in order
        self.digits = None  # the phone digits the customer gave last
        self.tried = set()  # look-ups the code has already done
        self.tools_open = False

    def hear(self, customer_text):
        super().hear(customer_text)
        for number in ORDER_NUMBER.findall(customer_text):
            if f"QB{number}" not in self.given_orders:
                self.given_orders.append(f"QB{number}")
        text = re.sub(r"(?<=\b\d)[ -](?=\d\b)", "", MONEY.sub(" ", ORDER_NUMBER.sub(" ", customer_text)))
        numbers = set(re.findall(r"(?<!\d)\d{4}(?!\d)", text))
        if numbers:
            # With two different numbers we cannot know which is which, so the model decides.
            self.digits = numbers.pop() if len(numbers) == 1 else None
        self.tools_open = (self.tools_open or bool(ASKS_FOR_HUMAN.search(customer_text))
                           or bool(self.given_orders and self.heard) or len(self.heard) > 1)

    def ready_look_ups(self):
        """Look-ups the code can do now, without asking the model."""
        ready = [(order_id, self.digits) for order_id in self.given_orders
                 if self.digits and order_id not in self.checked and (order_id, self.digits) not in self.tried][:3]
        self.tried.update(ready)
        return [{"order_id": order_id, "phone_last4": digits} for order_id, digits in ready]

    def forget_look_ups(self):
        """After a failed answer the results are gone from the conversation, so allow them again."""
        self.tried.clear()
        self.checked.clear()

    def look_up_order(self, order_id, phone_last4):
        self._must_be_given(order_id)
        return super().look_up_order(order_id, phone_last4)

    def pass_to_human(self, summary, message_to_customer="", order_id=None):
        if order_id:
            self._must_be_given(order_id)
        return super().pass_to_human(summary, message_to_customer, order_id)

    def _must_be_given(self, order_id):
        number = re.sub(r"\D", "", str(order_id))
        if number not in re.findall(r"\d+", self.customer_text):
            raise Blocked("The customer has not given this order number. Never make one up. Ask for it.")
