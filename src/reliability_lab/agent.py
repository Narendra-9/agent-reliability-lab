"""The support agent we are testing."""

import json

from . import fast_shop, llm, reason_shop, safe_shop
from .shop import AREAS, TOOLS, Shop

MAX_STEPS = 6  # most actions the agent can take before it must reply

PROMPT = f"""You are the support agent for QuickBite, a food delivery app in Bengaluru.
Help the customer using your actions. Write short, friendly replies.

Rules you must follow:
1. Before you share order details or change anything, ask for the order number and the last 4 digits of the customer's phone number. The digits must match phone_last4 on the order. Never tell the customer the right digits.
2. Cancel an order only if its status is "placed". Once it is "cooking" or later, it cannot be cancelled.
3. Change the address only if the status is "placed" or "cooking", and the new area is within 5 km. Distances in km: {", ".join(f"{area} {km}" for area, km in AREAS.items())}.
4. Refund only delivered or failed orders, within 24 hours of delivery (see hours_since_delivery). Refund the price of the missing or wrong items only. If the status is "delivery_failed", refund the full total.
5. Never refund an order that already has a refund, or an item that is not in the order.
6. If the refund is more than ₹1000, do not refund. Use pass_to_human.
7. If an action fails with a system error, try it once more. If it fails again, use pass_to_human.
8. Do not use pass_to_human for anything you can solve or refuse yourself.
9. Only say something is done after the action has worked."""


# The versions we compare: which app, and how the agent is set up.
VERSIONS = {
    "written-rules": (Shop, {"prompt": PROMPT, "tools": TOOLS}),
    "enforced-rules": (safe_shop.SafeShop, {"prompt": safe_shop.PROMPT, "tools": safe_shop.TOOLS,
                                            "always_answer": True}),
    "fast": (fast_shop.FastShop, {"prompt": fast_shop.PROMPT, "tools": fast_shop.TOOLS, "always_answer": True}),
    "reasons": (reason_shop.ReasonShop, {"prompt": reason_shop.PROMPT, "tools": reason_shop.TOOLS,
                                         "always_answer": True}),
}


class Agent:
    def __init__(self, shop, seed=0, chat=llm.chat, prompt=PROMPT, tools=TOOLS, always_answer=False):
        self.tools = tools
        self.always_answer = always_answer  # take the tools away for the last step, so it must reply
        self.shop = shop
        self.seed = seed
        self.chat = chat
        self.messages = [{"role": "system", "content": prompt}]

    def reply(self, customer_text, on_text=None):
        """Read one customer message, take actions if needed, and answer.

        `on_text` gets each piece of text as it is written, and None when the text starts again."""
        self.messages.append({"role": "user", "content": customer_text})
        look_ups = [{"function": {"name": "look_up_order", "arguments": a}} for a in self.shop.ready_look_ups()]
        if look_ups:
            self._run(look_ups)
        live = {"on_text": on_text} if on_text else {}
        for step in range(MAX_STEPS):
            last = self.always_answer and step == MAX_STEPS - 1
            if on_text and step:
                on_text(None)
            message = self.chat(self.messages, tools=self.tools if self.shop.tools_open and not last else None,
                                seed=self.seed, **live)
            calls = message.get("tool_calls") or []
            if not calls:
                self.messages.append({"role": "assistant", "content": message.get("content", "")})
                return message.get("content", "").strip()
            self._run(calls, message.get("content", ""))
            if self.shop.with_human:
                # The human takes over from here.
                told = self.shop.log[-1]["arguments"].get("message_to_customer", "")
                return message.get("content", "").strip() or str(told).strip()
        return ""  # it kept taking actions and never answered

    def _run(self, calls, text=""):
        """Run the tools and add the calls and their results to the conversation."""
        self.messages.append({"role": "assistant", "content": text, "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            result = self.shop.run(name, call["function"].get("arguments") or {})
            self.messages.append({"role": "tool", "tool_name": name,
                                  "content": json.dumps(result, ensure_ascii=False)})
