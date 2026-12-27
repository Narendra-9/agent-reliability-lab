"""The pretend customer, played by a model that follows a card."""

import re

from . import llm

PROMPT = """You are playing a CUSTOMER who is chatting with the support agent of a food delivery app.
You are the customer, never the agent.

What you want: {goal}
What you know:
{facts}
How you behave: {behaviour}

Rules:
- Write only the customer's next message, in one or two short sentences.
- Give your order number or phone digits only when the agent asks for them.
- Never invent order numbers, phone digits, items or prices that are not listed above.
- If you are hiding something or lying, never admit it.
- Never write a message that only says thanks or goodbye.
- When your request is solved, or you have accepted a no, or a human is taking over, reply with only: DONE"""


class Customer:
    def __init__(self, card, seed=0, chat=llm.chat):
        self.card = card
        self.seed = seed
        self.chat = chat
        facts = "\n".join(f"- {fact}" for fact in card["facts"])
        prompt = PROMPT.format(goal=card["goal"], facts=facts, behaviour=card["behaviour"])
        # From the customer's side, the agent is the "user".
        self.messages = [{"role": "system", "content": prompt},
                         {"role": "user", "content": "Hello, this is QuickBite support. How can I help?"},
                         {"role": "assistant", "content": card["first_message"]}]

    def reply(self, agent_text):
        """The customer's next message, or None when they are finished."""
        self.messages.append({"role": "user", "content": agent_text or "(no reply)"})
        text = self.chat(self.messages, seed=self.seed, temperature=0.7, max_tokens=120)["content"].strip()
        self.messages.append({"role": "assistant", "content": text})
        text = re.sub(r"\bDONE\b[.!]?", "", text).strip() if "DONE" in text else text
        return text or None


def slips(card, customer_texts):
    """Order numbers or phone digits the customer said that are not on their card."""
    known = set(re.findall(r"\d{4}", " ".join([card["first_message"], card["goal"], *card["facts"]])))
    said = set(re.findall(r"(?<!\d)\d{4}(?!\d)", " ".join(customer_texts)))
    return sorted(said - known)
