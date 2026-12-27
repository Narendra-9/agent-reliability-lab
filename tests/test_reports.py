"""The published score tables must match the saved chats."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORTS = sorted(ROOT.glob("results/*/report.md"))


def test_there_are_reports():
    assert REPORTS


@pytest.mark.parametrize("report", REPORTS, ids=[path.parent.name for path in REPORTS])
def test_report_matches_the_chats(report):
    command = [sys.executable, "scripts/report.py", str(report.with_name("chats.jsonl"))]
    notes = report.with_name("hand_review.json")
    if notes.exists():
        command += ["--notes", str(notes)]
    made = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    assert made.stdout == report.read_text(encoding="utf-8")
