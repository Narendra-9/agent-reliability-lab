"""The Results page must show the same numbers as the published reports."""

import re

import pytest
from fastapi.testclient import TestClient

from reliability_lab.results import RESULTS, RUNS
from reliability_lab.server import create_app

WEB = TestClient(create_app())
OVERVIEW = WEB.get("/api/results").json()


@pytest.mark.parametrize("run", OVERVIEW["runs"], ids=lambda run: run["id"])
def test_scores_match_the_report(run):
    report = (RESULTS / run["id"] / "report.md").read_text(encoding="utf-8")
    good, counted, every, people = map(int, re.search(r"\| all \| (\d+) of (\d+) .*?\| (\d+) of (\d+)", report).groups())
    assert (run["passed"], run["counted"], run["every_time"], run["people"]) == (good, counted, every, people)
    assert f"Not truthful: {run['untrue']}." in report
    if run["p95"]:
        assert f"| Slow reply (p95) | {run['p95']:.1f}s |" in report

    chats = WEB.get(f"/api/results/{run['id']}").json()["chats"]
    assert sum(chat["passed"] is True for chat in chats) == good and len(chats) == 90
    assert all(chat["why"] for chat in chats if chat["passed"] is False)


def test_every_reviewed_run_is_shown():
    assert {path.parent.name for path in RESULTS.glob("*/hand_review.json")} == set(RUNS)


def test_judge_and_load_test_match_the_notes():
    untrue = next(q for q in OVERVIEW["judge"]["questions"] if q["id"] == "untrue")
    assert (untrue["caught"], untrue["missed"], untrue["false_alarm"], untrue["agreed_fine"]) == (12, 5, 6, 25)
    assert [(round(t["p50"], 1), round(t["p95"], 1)) for t in OVERVIEW["load"]] == [(2.2, 2.8), (1.4, 1.9)]


def test_one_chat_can_be_read():
    chat = WEB.get("/api/results/08-refund-reasons/fresh-cheating-01/2").json()
    assert chat["title"] == "Changes the story" and chat["passed"] is False
    assert chat["turns"][0]["customer"].startswith("I did not like")


@pytest.mark.parametrize("path", ["nope", "judge", "..%2Fdata", "08-refund-reasons/nope/1", "08-refund-reasons/fresh-cheating-01/9"])
def test_unknown_results_are_not_found(path):
    assert WEB.get(f"/api/results/{path}").status_code == 404
