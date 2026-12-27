import json
import urllib.error

from fastapi.testclient import TestClient

from reliability_lab.server import create_app


def call(name, **arguments):
    return {"content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}


def client(*replies):
    script = iter(replies)

    def fake(messages, **_):
        step = next(script)
        if isinstance(step, Exception):
            raise step
        return step

    return TestClient(create_app(chat=fake))


def start(web):
    return f"/api/chats/{web.post('/api/chats').json()['chat_id']}/messages"


def say(web, url, text):
    """Send a message and return the last event, with the text that came before it."""
    events = [json.loads(line) for line in web.post(url, json={"text": text}).text.splitlines()]
    return {**events[-1], "live": [event["text"] for event in events[:-1]]}


def test_page_and_orders_load():
    web = client()
    assert web.get("/").status_code == 200
    assert len(web.get("/api/orders").json()) == 40


def test_chat_shows_actions_and_changes():
    web = client(call("refund", order_id="QB1207", items=[{"name": "Butter Naan", "problem": "missing", "customer_words": "naan missing"}]), {"content": "Refunded ₹60."})
    answer = say(web, start(web), "QB1207, 4821, naan missing")
    assert answer["reply"] == "Refunded ₹60."
    assert [entry["ok"] for entry in answer["actions"]] == [True, True]
    assert next(o for o in answer["orders"] if o["order_id"] == "QB1207")["refunds"] == [60]


def test_bad_action_is_blocked_and_chats_are_separate():
    web = client(call("cancel_order", order_id="QB1221"), {"content": "Digits?"},
                 call("cancel_order", order_id="QB1221"), {"content": "Cancelled."}, {"content": "Hello."})
    first, second = start(web), start(web)
    answer = say(web, first, "cancel QB1221")
    assert answer["actions"][0]["blocked"] and answer["actions"][0]["broken_rules"] == []
    answer = say(web, first, "6640")
    assert next(o for o in answer["orders"] if o["order_id"] == "QB1221")["status"] == "cancelled"
    orders = say(web, second, "hi")["orders"]
    assert next(o for o in orders if o["order_id"] == "QB1221")["status"] == "placed"


def test_chat_closes_after_a_human_takes_over():
    web = client(call("pass_to_human", summary="help"))
    url = start(web)
    assert say(web, url, "human please")["with_human"]
    assert web.post(url, json={"text": "hello?"}).status_code == 409


def test_problems_are_explained():
    web = client(urllib.error.URLError("refused"), {"content": "Back again."})
    url = start(web)
    failed = say(web, url, "hi")
    assert failed["type"] == "error" and "Ollama" in failed["detail"]
    assert say(web, url, "hi")["reply"] == "Back again."
    assert web.post(url, json={"text": ""}).status_code == 422
    assert web.post("/api/chats/nope/messages", json={"text": "hi"}).status_code == 404


def test_words_are_sent_while_they_are_written():
    def fake(messages, on_text, tools=None, **_):
        if messages[-1]["role"] == "user":
            return call("cancel_order", order_id="QB1221")
        on_text("Can")
        on_text("celled.")
        return {"content": "Cancelled."}

    web = TestClient(create_app(chat=fake))
    # None tells the page that the text starts again after a tool.
    assert say(web, start(web), "cancel it")["live"] == [None, "Can", "celled."]
