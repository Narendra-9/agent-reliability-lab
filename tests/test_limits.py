from fastapi.testclient import TestClient

from reliability_lab.database import Database
from reliability_lab.limits import Limits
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
