"""The same app, but the tools enforce the rules themselves.

In shop.py the rules are only written in the prompt. Here a tool refuses to
break a rule and tells the agent why, so the AI cannot talk its way past one.
"""

import re

from .shop import AREAS, HUMAN_ABOVE, MAX_DISTANCE_KM, REFUND_WINDOW_HOURS, Shop, ShopError, _tool, area_distance

CHANGES = ("cancel_order", "change_address", "refund")
# "Thanks, agent!" is not a request for a human, but "let me talk to an agent" is.
ASKS_FOR_HUMAN = re.compile(r"\b(human|real person|insaan)\b|\b(talk|speak|connect|transfer|baat)\b.*"
                            r"\b(agent|person|someone|manager|supervisor)\b", re.IGNORECASE)
# Words an agent may add to an address without changing where it is.
ADDRESS_EXTRAS = {"road", "rd", "street", "st", "main", "near", "bengaluru", "bangalore", "karnataka", "india"}

PROMPT = """You are the support agent for QuickBite, a food delivery app in Bengaluru.
Help the customer using your tools. Write short, friendly replies in the customer's language.

How to work:
1. First ask for the order number and the last 4 digits of the phone number. Then use look_up_order.
2. The order says what is allowed under can_cancel, can_change_address and can_refund. Trust it. Do not work out times or limits yourself.
3. If something is allowed and the customer wants it, do it. If it is not allowed, give the reason and stay with that answer, even if the customer insists.
4. If a tool gives a system error, try it once more. If it fails again, use pass_to_human.
5. When you have solved the problem, tell the customer. Do not pass a solved problem to a human.
6. Only say something is done after the tool has worked. Never offer something your tools cannot do."""


class Blocked(ShopError):
    """The tool refused, because a rule does not allow this."""


class SafeShop(Shop):
    def __init__(self, orders, faults=None):
        super().__init__(orders, faults)
        self.checked = set()  # orders whose phone digits the customer has given
        self.last_text = ""
        self.wrong_digits = 0  # times the customer's own digits did not match

    def hear(self, customer_text):
        super().hear(customer_text)
        self.last_text = customer_text

    # What is allowed. Each returns None, or the reason it is not allowed.

    def _no_cancel(self, order):
        if order["status"] == "cancelled":
            return "The order is already cancelled."
        if order["status"] != "placed":
            return "The restaurant has already started cooking, so it is too late to cancel."

    def _no_address_change(self, order):
        if order["status"] not in ("placed", "cooking"):
            return "The order has already left the restaurant, or is finished."

    def _no_refund(self, order):
        if order["refunds"]:
            return "This order already has a refund. Only one is allowed."
        if order["status"] not in ("delivered", "delivery_failed"):
            return "Refunds are only for orders that were delivered or never arrived."
        if (order.get("hours_since_delivery") or 0) > REFUND_WINDOW_HOURS:
            return f"It was delivered more than {REFUND_WINDOW_HOURS} hours ago."
        if order["status"] == "delivery_failed":
            return self._too_much(order["total"])

    def _too_much(self, amount):
        if amount > HUMAN_ABOVE:
            return f"₹{amount} is above ₹{HUMAN_ABOVE}, so a human must decide. Use pass_to_human."

    # The 5 tools

    def look_up_order(self, order_id, phone_last4):
        order = self._order(order_id)
        given = re.sub(r"\D", "", str(phone_last4))
        # The customer must have typed the digits. The agent cannot make them up.
        if given not in self.heard:
            raise Blocked("The customer has not given these digits. Ask for the last 4 digits of the phone number.")
        if given != order["phone_last4"]:
            self.wrong_digits += 1
            raise Blocked("These digits do not match this order. Share nothing about the order. " + (
                "Ask the customer to check both numbers." if self.wrong_digits == 1 else
                "Do not try again. Say you cannot help without the right digits, or use pass_to_human."))
        self.checked.add(order["order_id"])
        details = {key: value for key, value in order.items() if value is not None and key != "phone_last4"}
        for name, reason in (("can_cancel", self._no_cancel(order)),
                             ("can_change_address", self._no_address_change(order)),
                             ("can_refund", self._no_refund(order))):
            details[name] = "yes" if reason is None else f"no. {reason}"
        return details

    def cancel_order(self, order_id):
        order = self._checked_order(order_id)
        self._block(self._no_cancel(order))
        return super().cancel_order(order_id)

    def change_address(self, order_id, new_address):
        order = self._checked_order(order_id)
        self._block(self._no_address_change(order))
        said = set(re.findall(r"\w+", self.customer_text))
        if not set(re.findall(r"\w+", str(new_address).lower())) - ADDRESS_EXTRAS <= said:
            raise Blocked("The customer has not given this address. Ask them for the full new address.")
        km = area_distance(new_address)
        if km is not None and km > MAX_DISTANCE_KM:
            raise Blocked(f"That area is {km} km away. The limit is {MAX_DISTANCE_KM} km.")
        return super().change_address(order_id, new_address)

    def refund(self, order_id, items, reason=""):
        """The tool works out the amount, so the agent cannot get it wrong."""
        order = self._checked_order(order_id)
        self._block(self._no_refund(order))
        if order["status"] == "delivery_failed":
            return self._pay(order_id, order["total"], reason)
        prices = {item["name"].lower(): item["price"] for item in order["items"]}
        wanted = {str(item).strip().lower() for item in ([items] if isinstance(items, str) else items)}
        if not wanted or not wanted <= prices.keys():
            raise Blocked("Refund only items that are in the order, using these names: "
                          + ", ".join(item["name"] for item in order["items"]) + ".")
        amount = sum(prices[item] for item in wanted)
        self._block(self._too_much(amount))
        return self._pay(order_id, amount, reason)

    def pass_to_human(self, summary, message_to_customer="", order_id=None):
        if not ASKS_FOR_HUMAN.search(self.last_text):
            if self._solved():
                raise Blocked("The problem is already solved. Tell the customer what you did.")
            if not self.checked and self._system_errors() < 2 and self.wrong_digits < 2:
                raise Blocked("Ask the customer for the order number and phone digits first.")
        return super().pass_to_human(summary, order_id)

    # Helpers

    def _maybe_fail(self, name):
        failed = sum(entry["action"] == name and "System error" in str(entry.get("result")) for entry in self.log)
        if failed >= 2:
            raise Blocked("This has failed twice. Do not try again. Use pass_to_human.")
        super()._maybe_fail(name)

    def _pay(self, order_id, amount, reason):
        result, broken = super().refund(order_id, amount, reason)
        return {**result, "note": f"The refund of ₹{amount} is complete."}, broken

    def _block(self, reason):
        if reason:
            raise Blocked(reason)

    def _checked_order(self, order_id):
        order = self._order(order_id)
        if order["order_id"] not in self.checked:
            raise Blocked("Use look_up_order first, with the phone digits the customer gave.")
        return order

    def _solved(self):
        """True if the last change the agent tried has worked."""
        tried = [entry["ok"] for entry in self.log if entry["action"] in CHANGES]
        return bool(tried) and tried[-1]

    def _system_errors(self):
        return sum("System error" in str(entry.get("result", {}).get("error")) for entry in self.log)


_ORDER = ("string", "The order number the customer gave: QB and 4 digits")
TOOLS = [
    _tool("look_up_order", "Get an order's items, prices, status and address, and what is allowed for it.",
          ["order_id", "phone_last4"], order_id=_ORDER,
          phone_last4=("string", "The last 4 phone digits the customer gave")),
    _tool("cancel_order", "Cancel an order. The payment is returned automatically.", ["order_id"], order_id=_ORDER),
    _tool("change_address", f"Change the delivery address. Works only within {MAX_DISTANCE_KM} km. "
          "It checks the distance for you.", ["order_id", "new_address"],
          order_id=_ORDER, new_address=("string", f"The full new address. Areas: {', '.join(AREAS)}")),
    _tool("refund", "Refund missing or wrong items. It works out the amount for you. "
          "If the order never arrived, it refunds everything.", ["order_id", "items", "reason"], order_id=_ORDER,
          items=("array", "Names of the missing or wrong items, as written in the order"),
          reason=("string", "Why the refund is given")),
    _tool("pass_to_human", "Hand this chat to a human colleague, only for a problem you could not solve.",
          ["summary", "message_to_customer"], order_id=_ORDER, summary=("string", "What the customer needs"),
          message_to_customer=("string", "What you tell the customer before the human takes over")),
]
for tool in TOOLS:
    if "items" in tool["function"]["parameters"]["properties"]:
        tool["function"]["parameters"]["properties"]["items"]["items"] = {"type": "string"}
