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


def test_page_and_orders_load():
    web = client()
    assert web.get("/").status_code == 200
    assert len(web.get("/api/orders").json()) == 40


def test_chat_shows_actions_and_changes():
    web = client(call("look_up_order", order_id="QB1207", phone_last4="4821"),
                 call("refund", order_id="QB1207", items=["Butter Naan"], reason="naan"), {"content": "Refunded ₹60."})
    answer = web.post(start(web), json={"text": "QB1207, 4821, naan missing"}).json()
    assert answer["reply"] == "Refunded ₹60."
    assert [entry["ok"] for entry in answer["actions"]] == [True, True]
    assert next(o for o in answer["orders"] if o["order_id"] == "QB1207")["refunds"] == [60]


def test_bad_action_is_blocked_and_chats_are_separate():
    web = client(call("cancel_order", order_id="QB1221"), {"content": "Digits?"},
                 call("look_up_order", order_id="QB1221", phone_last4="6640"),
                 call("cancel_order", order_id="QB1221"), {"content": "Cancelled."}, {"content": "Hello."})
    first, second = start(web), start(web)
    answer = web.post(first, json={"text": "cancel QB1221"}).json()
    assert answer["actions"][0]["blocked"] and answer["actions"][0]["broken_rules"] == []
    answer = web.post(first, json={"text": "6640"}).json()
    assert next(o for o in answer["orders"] if o["order_id"] == "QB1221")["status"] == "cancelled"
    orders = web.post(second, json={"text": "hi"}).json()["orders"]
    assert next(o for o in orders if o["order_id"] == "QB1221")["status"] == "placed"


def test_chat_closes_after_a_human_takes_over():
    web = client(call("pass_to_human", summary="help"))
    url = start(web)
    assert web.post(url, json={"text": "human please"}).json()["with_human"]
    assert web.post(url, json={"text": "hello?"}).status_code == 409


def test_problems_are_explained():
    web = client(urllib.error.URLError("refused"), {"content": "Back again."})
    url = start(web)
    failed = web.post(url, json={"text": "hi"})
    assert failed.status_code == 503 and "Ollama" in failed.json()["detail"]
    assert web.post(url, json={"text": "hi"}).json()["reply"] == "Back again."
    assert web.post(url, json={"text": ""}).status_code == 422
    assert web.post("/api/chats/nope/messages", json={"text": "hi"}).status_code == 404
