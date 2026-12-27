"""None of these tests uses the internet or a real key."""

import io
import json
import re
import urllib.error

import pytest

from reliability_lab.conversation import run_chat
from reliability_lab.openai_api import ApiError, BudgetReached, OpenAI, open_stream, to_openai
from reliability_lab.shop import DATA, load_orders
from reliability_lab.speed import percentile, summary

HELLO = [{"role": "user", "content": "hi"}]


def answer(content=None, calls=(), new=1000, cached=0, output=100):
    return {"choices": [{"message": {"content": content, "tool_calls": [
        {"id": "x", "function": {"name": n, "arguments": json.dumps(a)}} for n, a in calls]}}],
        "usage": {"prompt_tokens": new + cached, "completion_tokens": output,
                  "prompt_tokens_details": {"cached_tokens": cached}}}


def http_error(code, reason=""):
    return urllib.error.HTTPError("url", code, "", {}, io.BytesIO(json.dumps({"error": {"code": reason, "message": reason}}).encode()))


def test_cost_counts_new_cached_and_output_tokens():
    api = OpenAI("gpt-6-luna", 1, send=lambda body: answer("hi", new=1_000_000, cached=1_000_000, output=1_000_000))
    assert api(HELLO)["usage"]["cost"] == pytest.approx(0.125 + 0.01 + 0.50)
    assert api.spent == pytest.approx(0.635) and api.held == pytest.approx(0)


def test_stops_before_going_over_the_budget():
    sent = []
    api = OpenAI("gpt-5.4-mini", 0.005, send=lambda body: sent.append(body) or answer("hi", new=50, output=400))
    with pytest.raises(BudgetReached):
        for _ in range(100):
            api(HELLO)
    assert sent and api.spent <= 0.005 and api.held == pytest.approx(0)


def test_waits_when_busy_but_not_when_out_of_credit():
    replies, waits = [http_error(429, "rate_limit_exceeded"), http_error(500), answer("ok")], []

    def send(body):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert OpenAI("gpt-6-luna", 1, send=send, sleep=waits.append)(HELLO)["usage"]["retries"] == 2
    assert waits == [1, 2]
    for error in (http_error(429, "insufficient_quota"), http_error(401)):
        replies[:] = [error]
        with pytest.raises(ApiError):
            OpenAI("gpt-6-luna", 1, send=send, sleep=waits.append)(HELLO)
    assert waits == [1, 2]


def test_a_lost_answer_counts_as_spent():
    def lost(body):
        raise TimeoutError

    api = OpenAI("gpt-6-luna", 1, send=lost)
    with pytest.raises(ApiError):
        api(HELLO)
    assert api.spent > 0 and api.held == pytest.approx(0)


def test_each_tool_result_is_linked_to_its_call():
    call = lambda name: {"function": {"name": name, "arguments": {"a": "₹"}}}
    ready = to_openai([{"role": "assistant", "content": "", "tool_calls": [call("one"), call("two")]},
                       {"role": "tool", "tool_name": "one", "content": "1"},
                       {"role": "tool", "tool_name": "two", "content": "2"}])
    assert [c["id"] for c in ready[0]["tool_calls"]] == [ready[1]["tool_call_id"], ready[2]["tool_call_id"]]
    assert json.loads(ready[0]["tool_calls"][0]["function"]["arguments"]) == {"a": "₹"}


def test_whole_chat_with_a_paid_agent_and_a_local_customer():
    card = json.loads((DATA / "practice_customers.json").read_text())[0]
    replies = iter([answer("Order number and digits?"),
                    answer(calls=[("look_up_order", {"order_id": "QB1207", "phone_last4": "4821"})]),
                    answer(calls=[("refund", {"order_id": "QB1207", "items": ["Butter Naan"], "reason": "missing"})]),
                    answer("Refunded ₹60.")])
    bodies = []
    api = OpenAI("gpt-6-luna", 1, send=lambda body: bodies.append(body) or next(replies))
    customer = iter([{"content": "QB1207, 4821"}, {"content": "DONE"}])
    chat = run_chat(card, load_orders(), 0, chat=lambda *a, **k: next(customer), agent_chat=api, model="gpt-6-luna")
    assert chat["score"]["right_outcome"] and chat["model"] == "gpt-6-luna"
    assert [turn["used"]["calls"] for turn in chat["transcript"]] == [1, 3]
    assert sum(turn["used"]["cost"] for turn in chat["transcript"]) == pytest.approx(api.spent)
    assert all(body["reasoning_effort"] == "none" for body in bodies)
    assert re.search(r"Cost of all chats \| \$0\.0", summary([chat], 1))


def test_percentile():
    assert percentile(range(1, 101), 50) == 50 and percentile(range(1, 101), 95) == 95
    assert percentile([7], 95) == 7 and percentile([], 95) == 0


def test_openrouter_uses_its_own_settings_and_the_cost_it_reports():
    bodies = []

    def send(body):
        bodies.append(body)
        reply = answer("hi")
        reply["usage"]["cost"] = 0.0042
        return reply

    api = OpenAI("openai/gpt-6-luna", 1, send=send)
    assert api(HELLO, max_tokens=300)["usage"]["cost"] == api.spent == 0.0042
    assert bodies[0]["provider"] == {"only": ["openai"]} and bodies[0]["max_tokens"] == 300
    assert bodies[0]["reasoning"] == {"effort": "none"} and "reasoning_effort" not in bodies[0]


def test_each_company_gets_its_own_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "one")
    monkeypatch.setenv("OPENROUTER_API_KEY", "two")
    direct, routed = open_stream("gpt-6-luna"), open_stream("openai/gpt-6-luna")
    assert (direct.key, direct.url.netloc) == ("one", "api.openai.com")
    assert (routed.key, routed.url.netloc) == ("two", "openrouter.ai")


def test_waits_when_openrouter_holds_the_credit_for_other_calls():
    held = urllib.error.HTTPError("url", 402, "", {}, io.BytesIO(json.dumps(
        {"error": {"code": 402, "metadata": {"limit_source": "openrouter_in_flight_budget"}}}).encode()))
    replies = [held, answer("ok")]

    def send(body):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert OpenAI("openai/gpt-6-luna", 1, send=send, sleep=lambda _: None)(HELLO)["content"] == "ok"
    replies[:] = [http_error(402, "no credit")]
    with pytest.raises(ApiError):
        OpenAI("openai/gpt-6-luna", 1, send=send)(HELLO)


def test_a_daily_budget_counts_earlier_spending_and_starts_again_the_next_day():
    day, saved = ["monday"], []
    api = OpenAI("gpt-6-luna", 0.01, send=lambda body: answer("hi"), daily=True, spent=0.01,
                 on_spend=saved.append, today=lambda: day[0])
    with pytest.raises(BudgetReached):
        api(HELLO)
    day[0] = "tuesday"
    api(HELLO)
    assert saved == [api.spent] and 0 < api.spent < 0.01
