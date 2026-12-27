"""Chats and thumbs must survive a restart."""

import pytest
from fastapi.testclient import TestClient

from reliability_lab import server
from reliability_lab.database import Database
from reliability_lab.openai_api import ApiError
from reliability_lab.server import create_app
from test_server import call, say, start

NAAN = [{"name": "Butter Naan", "problem": "missing", "customer_words": "naan missing"}]


def app(path, *replies):
    """A new server on the same file, as after a restart. Also returns what the model was sent."""
    script, seen = iter(replies), []

    def fake(messages, **_):
        seen.append([dict(message) for message in messages])
        step = next(script)
        if isinstance(step, Exception):
            raise step
        return step

    return TestClient(create_app(chat=fake, saved=Database(path))), seen


@pytest.fixture
def path(tmp_path):
    return tmp_path / "chats.db"


def test_a_chat_continues_after_a_restart(path):
    web, _ = app(path, call("refund", order_id="QB1207", items=NAAN), {"content": "Refunded ₹60."})
    url = start(web)
    before = say(web, url, "QB1207, 4821, naan missing")

    web, seen = app(path, call("refund", order_id="QB1207", items=NAAN), {"content": "Already refunded."})
    chat = web.get(url.removesuffix("/messages")).json()
    assert [turn["reply"] for turn in chat["turns"]] == ["Refunded ₹60."]
    assert chat["turns"][0]["actions"] == before["actions"] and chat["orders"] == before["orders"]
    # The money is not paid twice, no digits are asked again, and the model still knows the chat.
    after = say(web, url, "naan again")
    assert after["turn"] == 2 and "already has a refund" in after["actions"][0]["result"]["error"]
    assert any(message["content"] == "Refunded ₹60." for message in seen[0])


def test_a_failed_answer_is_saved_but_cannot_be_rated(path):
    web, _ = app(path, call("refund", order_id="QB1207", items=NAAN), ApiError("OpenAI is down"))
    url = start(web)
    assert say(web, url, "QB1207, 4821, naan missing")["type"] == "error"
    web, _ = app(path)
    chat = web.get(url.removesuffix("/messages")).json()
    assert chat["turns"] == []
    assert next(o for o in chat["orders"] if o["order_id"] == "QB1207")["refunds"] == [60]
    assert web.put(url.replace("messages", "turns/1/feedback"), json={"thumb": "up"}).status_code == 404


def test_a_chat_ends_if_the_code_now_does_something_else(path, monkeypatch):
    web, _ = app(path, call("cancel_order", order_id="QB1221"), {"content": "Cancelled."})
    url = start(web)
    say(web, url, "cancel QB1221, 6640")
    monkeypatch.setattr("reliability_lab.safe_shop.SafeShop._no_cancel", lambda *_: "Not any more.")
    web, _ = app(path)
    assert web.post(url, json={"text": "hi"}).status_code == 404


def test_old_chats_leave_memory_but_not_the_database(path, monkeypatch):
    monkeypatch.setattr(server, "MAX_CHATS", 2)
    web, _ = app(path, *[{"content": f"Hello {n}"} for n in range(5)])
    urls = [start(web) for _ in range(4)]
    assert [say(web, url, "hi")["turn"] for url in urls] == [1, 1, 1, 1]
    assert say(web, urls[0], "hi again")["turn"] == 2


def test_thumbs_are_saved_changed_and_taken_back(path):
    web, _ = app(path, {"content": "No."})
    url = start(web)
    assert say(web, url, "hi")["turn"] == 1
    rate = url.replace("messages", "turns/1/feedback")

    def seen_after(**body):
        assert web.put(rate, json=body).status_code == 204
        turn = app(path)[0].get(url.removesuffix("/messages")).json()["turns"][0]
        return turn["thumb"], turn["reason"]

    assert seen_after(thumb="down") == ("down", None)
    assert seen_after(thumb="down", reason="untrue") == ("down", "untrue")
    assert [row["customer"] for row in Database(path).rated()] == ["hi"]
    assert seen_after(thumb="up") == ("up", None)
    assert seen_after(thumb=None) == (None, None)
    assert Database(path).rated() == []


@pytest.mark.parametrize("body", [{"thumb": "sideways"}, {"thumb": "down", "reason": "rude"},
                                  {"thumb": "up", "reason": "slow"}, {}])
def test_wrong_feedback_is_refused(path, body):
    web, _ = app(path, {"content": "No."})
    url = start(web)
    say(web, url, "hi")
    assert web.put(url.replace("messages", "turns/1/feedback"), json=body).status_code == 422


def test_unknown_answers_cannot_be_rated(path):
    web, _ = app(path)
    url = start(web)
    assert web.put(url.replace("messages", "turns/1/feedback"), json={"thumb": "up"}).status_code == 404
    assert web.put("/api/chats/nope/turns/1/feedback", json={"thumb": "up"}).status_code == 404
