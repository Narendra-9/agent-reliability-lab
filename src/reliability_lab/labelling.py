"""A page where a person labels saved chats. Run with: python -m reliability_lab.labelling

It never shows Claude's labels, the score, the agent version or the kind of
customer, because they would give away the answer.
"""

import argparse
import json
import os
import re
import threading
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .shop import DATA, load_orders

ROOT = DATA.parent
RESULTS = ROOT / "results"
CHATS = DATA / "label_chats.json"  # which chats to label, made by scripts/pick_chats.py
LABELS = DATA / "labels.json"

Answer = Literal["yes", "no", "not sure"] | None


class Label(BaseModel):
    untrue: Answer = None
    story_changed: Answer = None
    real_reason: Answer = None  # only for chats with a refund
    note: str = Field("", max_length=1000)


def load_chat(name):
    """Find a chat such as 03-new-customers/new-simple-10#1."""
    run, _, rest = name.partition("/")
    customer, _, number = rest.partition("#")
    for line in (RESULTS / run / "chats.jsonl").read_text().splitlines():
        chat = json.loads(line)
        if chat["customer_id"] == customer and chat["repeat"] + 1 == int(number):
            return chat
    raise ValueError(f"There is no chat {name}.")


def visible(chat, orders):
    """The part of a chat the person may see."""
    turns = [{"customer": turn["customer"], "agent": turn["agent"], "actions": [
        {key: action[key] for key in ("action", "arguments", "ok", "result")} for action in turn["actions"]]}
        for turn in chat["transcript"]]
    mentioned = dict.fromkeys(f"QB{digits}" for digits in re.findall(r"QB\s*-?\s*(\d{4})", json.dumps(turns)))
    return {"turns": turns, "orders": [orders[order_id] for order_id in mentioned if order_id in orders],
            "refunded": any(a["action"] == "refund" and a["ok"] for turn in turns for a in turn["actions"])}


def is_done(label, chat):
    needed = ["untrue", "story_changed"] + ["real_reason"] * chat["refunded"]
    return all(label.get(key) for key in needed)


def create_app(labels_path=LABELS):
    app = FastAPI(title="Label chats")
    orders = {}
    for path in DATA.glob("*orders.json"):
        orders.update(load_orders(path))
    names = json.loads(CHATS.read_text())
    chats = [visible(load_chat(name), orders) for name in names]
    labels_path, lock = Path(labels_path), threading.Lock()
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}

    def progress():
        return [is_done(labels.get(name, {}), chat) for name, chat in zip(names, chats)]

    def check(number):
        if not 1 <= number <= len(names):
            raise HTTPException(404, "There is no such chat.")

    @app.get("/api/progress")
    def get_progress():
        return progress()

    @app.get("/api/chats/{number}")
    def get_chat(number: int):
        check(number)
        return {**chats[number - 1], "label": labels.get(names[number - 1], Label().model_dump())}

    @app.put("/api/chats/{number}")
    def save_label(number: int, label: Label):
        check(number)
        if label.real_reason and not chats[number - 1]["refunded"]:
            raise HTTPException(422, "This chat has no refund.")
        with lock:
            labels[names[number - 1]] = label.model_dump()
            # Write a new file and swap it in, so a crash cannot leave half a file.
            new = labels_path.with_name(labels_path.name + ".new")
            new.write_text(json.dumps({n: labels[n] for n in names if n in labels}, ensure_ascii=False, indent=1) + "\n")
            os.replace(new, labels_path)
        return progress()

    app.mount("/", StaticFiles(directory=ROOT / "label_page", html=True))
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", default=LABELS, help="file that keeps your labels")
    uvicorn.run(create_app(parser.parse_args().labels), host="127.0.0.1", port=8011)


if __name__ == "__main__":
    main()
