"""Use an OpenAI model, directly or through OpenRouter, with a hard spending limit."""

import json
import os
import threading
import time
import urllib.error
from pathlib import Path

from .limits import utc_day
from .streaming import URL, Stream

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Dollars for 1 million tokens, from the price pages of OpenAI and OpenRouter on 28 December 2026.
# "new" is input that is not cached. For gpt-6-luna it includes the charge for saving it to the cache.
# Names with "openai/" go through OpenRouter.
PRICES = {
    "gpt-6-luna": {"new": 0.125, "cached": 0.01, "output": 0.50},
    "gpt-5.4-mini": {"new": 0.75, "cached": 0.075, "output": 4.50},
    "openai/gpt-6-luna": {"new": 0.125, "cached": 0.01, "output": 0.50},
}
TRIES = 4


class BudgetReached(Exception):
    """The next call could cost more than we allowed."""


class ApiError(Exception):
    """The model's company refused the request."""


def uses_openrouter(model):
    return "/" in model


def open_stream(model, reuse=True):
    """A connection to the company that serves this model, with its key."""
    if uses_openrouter(model):
        return Stream(read_key("OPENROUTER_API_KEY"), reuse, OPENROUTER_URL)
    return Stream(read_key("OPENAI_API_KEY"), reuse, URL)


def read_key(wanted):
    """The key comes from the environment or the .env file, which Git ignores."""
    key = os.environ.get(wanted, "")
    if not key and ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == wanted:
                key = value.strip().strip("'\"")
    if not key:
        raise SystemExit(f"No key found. Put {wanted}=... in the .env file.")
    return key


def to_openai(messages):
    """Our messages name the tool. OpenAI wants an id that links each result to its call."""
    ready, waiting, count = [], [], 0
    for message in messages:
        if message["role"] == "tool":
            ready.append({"role": "tool", "tool_call_id": waiting.pop(0), "content": message["content"]})
        elif message.get("tool_calls"):
            calls = []
            for call in message["tool_calls"]:
                count += 1
                waiting.append(f"call_{count}")
                calls.append({"id": waiting[-1], "type": "function", "function": {
                    "name": call["function"]["name"],
                    "arguments": json.dumps(call["function"].get("arguments") or {}, ensure_ascii=False)}})
            ready.append({"role": "assistant", "content": message.get("content") or None, "tool_calls": calls})
        else:
            ready.append({"role": message["role"], "content": message["content"]})
    return ready


def from_openai(message):
    """Back to our format. Arguments that are not valid JSON become empty, so the tool reports the problem."""
    calls = []
    for call in message.get("tool_calls") or []:
        try:
            arguments = json.loads(call["function"]["arguments"])
        except ValueError:
            arguments = {}
        calls.append({"function": {"name": call["function"]["name"],
                                   "arguments": arguments if isinstance(arguments, dict) else {}}})
    return {"content": message.get("content") or "", **({"tool_calls": calls} if calls else {})}


class OpenAI:
    """Works like llm.chat, and stops before it spends more than `budget` dollars.

    With daily=True the budget is for one day. `spent` is what was used earlier today,
    and `on_spend` gets the dollars of each call, so they can be saved."""

    def __init__(self, model, budget, send=None, sleep=time.sleep, daily=False, spent=0.0, on_spend=None, today=utc_day):
        self.model = model
        self.price = PRICES[model]
        self.budget = budget
        self.spent = spent
        self.daily = daily
        self.on_spend = on_spend
        self.today = today
        self.day = today()
        self.held = 0.0  # the most that calls still running could cost
        self.lock = threading.Lock()
        self.company = "OpenRouter" if uses_openrouter(model) else "OpenAI"
        self.send = send or open_stream(model)  # keeps connections open between requests
        self.sleep = sleep

    def cost(self, new, cached, output):
        return (new * self.price["new"] + cached * self.price["cached"] + output * self.price["output"]) / 1e6

    def __call__(self, messages, tools=None, max_tokens=400, on_text=None, schema=None, **_):
        body = {"model": self.model, "messages": to_openai(messages)}
        if uses_openrouter(self.model):
            # Only OpenAI's own servers, because those are what we tested.
            body |= {"reasoning": {"effort": "none"}, "max_tokens": max_tokens, "provider": {"only": ["openai"]}}
        else:
            body |= {"reasoning_effort": "none", "max_completion_tokens": max_tokens}
        if tools:
            body["tools"] = tools
        if schema:  # the answer must be JSON of this shape
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "answer", "strict": True, "schema": schema}}
        # A token is at least one byte, so this is always more than the real cost.
        most = self.cost(len(json.dumps(body, ensure_ascii=False).encode()), 0, max_tokens)
        with self.lock:
            if self.daily and self.day != self.today():
                self.day, self.spent = self.today(), 0.0
            if self.spent + self.held + most > self.budget:
                raise BudgetReached(f"Stopped at ${self.spent:.4f}, before going over ${self.budget:.2f}.")
            self.held += most
        used, retries = 0.0, 0
        try:
            while True:
                try:
                    data = self.send(body, on_text) if on_text else self.send(body)
                    break
                except urllib.error.HTTPError as error:
                    self._stop_or_wait(error, retries)
                except OSError as error:
                    # It may have been answered and billed, so count it as fully used.
                    used = most
                    raise ApiError(f"{self.company} did not answer in time.") from error
                retries += 1
            usage = data["usage"]
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            new, output = usage["prompt_tokens"] - cached, usage["completion_tokens"]
            # OpenRouter says what it charged. OpenAI does not, so we work it out.
            used = usage["cost"] if usage.get("cost") is not None else self.cost(new, cached, output)
        finally:
            with self.lock:
                self.held -= most
                self.spent += used
            if used and self.on_spend:
                self.on_spend(used)
        return {**from_openai(data["choices"][0]["message"]),
                "usage": {"input": new + cached, "cached": cached, "output": output, "cost": used, "retries": retries},
                **({"timing": data["timing"]} if "timing" in data else {})}

    def _stop_or_wait(self, error, retries):
        try:
            details = json.load(error).get("error") or {}
        except (ValueError, AttributeError):
            details = {}
        if error.code == 401:
            raise ApiError(f"{self.company} did not accept the key.") from None
        # OpenRouter also says 402 while other calls hold the credit. That passes, so wait.
        held = (details.get("metadata") or {}).get("limit_source") == "openrouter_in_flight_budget"
        busy = error.code >= 500 or held or (error.code == 429 and details.get("code") != "insufficient_quota")
        if not busy or retries + 1 >= TRIES:
            raise ApiError(f"{self.company} error {error.code}: {details.get('message', 'no details')}") from None
        self.sleep(2 ** retries)
