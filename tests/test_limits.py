import json

import pytest
from fastapi.testclient import TestClient

from reliability_lab.database import Database
from reliability_lab.limits import BUSY, Limits, TakeTurns, TooBusy
from reliability_lab.openai_api import ApiError, BudgetReached
from reliability_lab.server import create_app

HI = {"text": "hi"}


def page(chat=lambda messages, **_: {"content": "Hello."}, **limits):
    return TestClient(create_app(chat=chat, limits=Limits(**limits)))


def start(web):
    return f"/api/chats/{web.post('/api/chats').json()['chat_id']}/messages"


def test_a_chat_has_a_message_limit_but_a_new_one_works():
    web = page(messages_per_chat=2)
    url = start(web)
    assert [web.post(url, json=HI).status_code for _ in range(4)] == [200, 200, 429, 429]
    assert web.post(start(web), json=HI).status_code == 200


def test_a_visitor_has_a_message_limit_across_chats():
    web = page(messages_per_visitor=2)
    assert [web.post(start(web), json=HI).status_code for _ in range(3)] == [200, 200, 429]


def test_chats_per_day_stop_new_chats_but_not_open_ones():
    web = page(chats_per_day=1)
    first, second = start(web), start(web)
    assert [web.post(url, json=HI).status_code for url in (first, second, first)] == [200, 429, 200]


def test_a_visitor_cannot_start_chats_without_end():
    web = page(chats_per_visitor=2)
    assert [web.post("/api/chats").status_code for _ in range(3)] == [201, 201, 429]


def test_visitors_are_counted_apart_and_again_each_day():
    day = ["monday"]
    limits = Limits(messages_per_visitor=1, today=lambda: day[0])
    assert [limits.take(who, "messages") for who in "aab"] == [True, False, True]
    day[0] = "tuesday"
    assert limits.take("a", "messages")


def test_results_stay_open_when_messages_are_used_up():
    web = page(messages_per_visitor=0)
    assert web.post(start(web), json=HI).status_code == 429
    assert web.get("/api/results").status_code == 200


def test_visitors_do_not_see_error_details():
    for error, words in ((ApiError("secret account details"), "could not answer"), (BudgetReached("$1"), "budget")):
        def fail(messages, error=error, **_):
            raise error

        web = page(fail)
        text = web.post(start(web), json=HI).text
        assert words in text and "secret" not in text


def test_spending_is_saved_for_the_day(tmp_path):
    saved = Database(tmp_path / "chats.db")
    assert saved.spent_today() == 0
    saved.add_spending(0.01)
    saved.add_spending(0.02)
    assert round(Database(tmp_path / "chats.db").spent_today(), 6) == 0.03


def test_requests_wait_for_a_turn_and_the_customer_is_told():
    now, heard = [100.0], []
    ask = TakeTurns(lambda text, on_text: text, 2, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    times = []
    for _ in range(5):
        ask("hi", on_text=heard.append)
        times.append(now[0])
        now[0] += 20
    assert times == [100, 120, 160, 180, 220]  # never more than 2 in 60 seconds
    assert heard == [BUSY, BUSY]


def test_a_wait_that_is_too_long_is_refused_and_takes_no_turn():
    ask = TakeTurns(lambda: "ok", 1, longest_wait=45, clock=lambda: 0.0, sleep=lambda _: None)
    ask()
    for _ in range(2):
        with pytest.raises(TooBusy):
            ask()
    assert list(ask.turns) == [0.0]


def test_the_page_hears_that_the_agent_is_busy():
    def busy(messages, on_text, **_):
        on_text(BUSY)
        on_text("Hello.")
        return {"content": "Hello."}

    web = page(busy)
    lines = web.post(start(web), json=HI).text.splitlines()
    assert [json.loads(line)["type"] for line in lines] == ["busy", "text", "done"]

    def full(messages, **_):
        raise TooBusy

    web = page(full)
    assert "Many people" in web.post(start(web), json=HI).text


def test_the_visitor_header_counts_only_when_we_ask_for_it():
    def codes(header):
        web = TestClient(create_app(lambda m, **_: {"content": "Hi."}, limits=Limits(chats_per_visitor=1), visitor_header=header))
        return [web.post("/api/chats", headers={"X-Real-IP": who}).status_code for who in ("1.1.1.1", "2.2.2.2", "1.1.1.1")]

    assert codes("X-Real-IP") == [201, 201, 429]
    assert codes(None) == [201, 429, 429]


def test_health():
    assert page().get("/api/health").json() == {"ok": True}
