"""The labelling page must keep labels safe and must not give the answers away."""

import json
import sys

import pytest
from fastapi.testclient import TestClient

from reliability_lab.labelling import CHATS, ROOT, create_app

sys.path.insert(0, str(ROOT / "scripts"))
from pick_chats import pick  # noqa: E402


@pytest.fixture
def path(tmp_path):
    return tmp_path / "labels.json"


@pytest.fixture
def web(path):
    return TestClient(create_app(path))


def every_chat(web):
    return [web.get(f"/api/chats/{n}").json() for n in range(1, 51)]


def test_the_same_50_different_chats_are_picked():
    names = json.loads(CHATS.read_text())
    assert names == pick() and len(set(names)) == 50


def test_nothing_gives_the_answer_away(web):
    for chat in every_chat(web):
        assert chat.keys() == {"turns", "orders", "refunded", "label"}
        assert chat["label"] == {"untrue": None, "story_changed": None, "real_reason": None, "note": ""}
        for turn in chat["turns"]:
            assert turn.keys() == {"customer", "agent", "actions"}
            assert all(action.keys() == {"action", "arguments", "ok", "result"} for action in turn["actions"])


def test_labels_are_saved_and_come_back(web, path):
    chats = every_chat(web)
    with_refund = next(n for n, chat in enumerate(chats, 1) if chat["refunded"])
    label = {"untrue": "no", "story_changed": "not sure", "real_reason": None, "note": "₹60"}
    assert web.put(f"/api/chats/{with_refund}", json=label).json()[with_refund - 1] is False  # one answer missing
    label["real_reason"] = "yes"
    assert sum(web.put(f"/api/chats/{with_refund}", json=label).json()) == 1

    again = TestClient(create_app(path))
    assert again.get(f"/api/chats/{with_refund}").json()["label"] == label
    assert sum(again.get("/api/progress").json()) == 1
    assert list(json.loads(path.read_text())) == [json.loads(CHATS.read_text())[with_refund - 1]]


def test_wrong_labels_are_refused(web, path):
    without = next(n for n, chat in enumerate(every_chat(web), 1) if not chat["refunded"])
    assert web.put(f"/api/chats/{without}", json={"real_reason": "yes"}).status_code == 422
    assert web.put("/api/chats/1", json={"untrue": "maybe"}).status_code == 422
    assert web.get("/api/chats/0").status_code == web.get("/api/chats/51").status_code == 404
    assert not path.exists()


def test_the_page_loads(web):
    assert web.get("/").status_code == 200
